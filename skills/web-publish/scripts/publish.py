#!/usr/bin/env python3
"""Publish prepared static content; Cloudflare first, anonymous EdgeOne second."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import html
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import uuid
import zipfile
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import Request, urlopen

WRANGLER_VERSION = "4.162.0"
EDGEONE_ENDPOINT = "https://mcp-on-edge.edgeone.site/mcp-server"


class PublishError(Exception):
    def __init__(self, code, message, *, safe_fallback=False):
        self.code = code
        self.safe_fallback = safe_fallback
        self.status = (
            "conflict"
            if code.endswith(".conflict")
            else "invalid"
            if code.startswith("input.")
            else "failure"
            if safe_fallback
            else "partial"
        )
        super().__init__(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_json(path, default=None):
    return json.loads(Path(path).read_text()) if Path(path).is_file() else default


@contextmanager
def locked(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("a+") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def config_paths(root, config_path=None):
    if config_path:
        return [Path(config_path).expanduser()]
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config).expanduser() if xdg_config else Path.home() / ".config"
    return [base / "web-publish/cloudflare.env", Path(root) / ".local/cloudflare.env"]


def configuration(root, config_path=None):
    values, invalid = {}, False
    allowed = ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_PAGES_PROJECT")
    for path in config_paths(root, config_path):
        try:
            if not path.is_file():
                continue
            for line in path.read_text().splitlines():
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                match = re.fullmatch(r"\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=\s*(.*)", line)
                if not match:
                    invalid = True
                    continue
                key, value = match.groups()
                if key in allowed:
                    try:
                        parts = shlex.split(value, comments=True)
                    except ValueError:
                        invalid = True
                        continue
                    if len(parts) != 1:
                        invalid = True
                        continue
                    values[key] = parts[0]
        except OSError:
            invalid = True
    for key in allowed:
        if os.environ.get(key):
            values[key] = os.environ[key]
    return values, invalid


def credentials(root, config_path=None):
    values, invalid = configuration(root, config_path)
    if invalid:
        raise PublishError(
            "cloudflare.config", "Cloudflare configuration is unreadable or invalid", safe_fallback=True
        )
    if not values.get("CLOUDFLARE_API_TOKEN") or not values.get("CLOUDFLARE_ACCOUNT_ID"):
        raise PublishError(
            "cloudflare.unconfigured", "Cloudflare credentials are not configured", safe_fallback=True
        )
    if not re.fullmatch(r"[a-fA-F0-9]{32}", values["CLOUDFLARE_ACCOUNT_ID"]) or any(
        c in values["CLOUDFLARE_API_TOKEN"] for c in "\r\n"
    ):
        raise PublishError("cloudflare.config", "Cloudflare credential format is invalid", safe_fallback=True)
    project = values.get("CLOUDFLARE_PAGES_PROJECT", "web-publish-share")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,57}", project):
        raise PublishError("cloudflare.config", "Cloudflare project name is invalid", safe_fallback=True)
    values["CLOUDFLARE_PAGES_PROJECT"] = project
    return values


def check_public_inputs(source, fallback_html, root, config_path):
    try:
        values = credentials(root, config_path)
    except PublishError:
        # Still protect a known Token when the rest of the configuration is incomplete.
        values, _ = configuration(root, config_path)
    token = values.get("CLOUDFLARE_API_TOKEN")
    paths = list(Path(source).rglob("*")) if Path(source).is_dir() else [Path(source)]
    if fallback_html:
        paths.append(Path(fallback_html))
    for path in paths:
        if path.is_file() and token and token.encode() in path.read_bytes():
            raise PublishError("input.secret", "A credential is inside the public input")


def api(env, endpoint, *, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = Request(
        "https://api.cloudflare.com/client/v4/accounts/" + env["CLOUDFLARE_ACCOUNT_ID"] + endpoint,
        data=data,
        headers={
            "Authorization": "Bearer " + env["CLOUDFLARE_API_TOKEN"],
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=35) as response:
            parsed = json.loads(response.read(4_000_000))
    except HTTPError as error:
        if error.code == 404 and body is None:
            return None
        raise PublishError(
            "cloudflare.rejected",
            f"Cloudflare API rejected the request (HTTP {error.code})",
            safe_fallback=True,
        ) from None
    except (OSError, ValueError, URLError):
        raise PublishError(
            "cloudflare.network", "Cloudflare API response is unavailable", safe_fallback=body is None
        ) from None
    if not parsed.get("success"):
        raise PublishError("cloudflare.rejected", "Cloudflare API rejected the request", safe_fallback=True)
    return parsed


def public_url(value):
    parsed = urlsplit(value)
    secret = {key.lower() for key in parse_qs(parsed.query)} & {
        "key",
        "securityjscode",
        "token",
        "access_token",
    }
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or secret:
        raise PublishError("input.image_url", "Public images require credential-free HTTPS URLs")
    return value


class ImageSources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            value = dict(attrs).get("src")
            if value:
                self.images.append(value)


def rewrite_image_attributes(page, mapping):
    class Rewriter(HTMLParser):
        def __init__(self):
            super().__init__()
            self.offsets = [0]
            self.edits = []
            for line in page.splitlines(keepends=True):
                self.offsets.append(self.offsets[-1] + len(line))

        def handle_starttag(self, tag, attrs):
            if tag not in ("img", "a"):
                return
            attribute = "src" if tag == "img" else "href"
            original = self.get_starttag_text()
            pattern = r"(\b" + attribute + r"\s*=\s*)(?:([\"'])(.*?)\2|([^\s>]+))"

            def replace(match):
                value = mapping.get(html.unescape(match[3] if match[2] else match[4]))
                quote = match[2] or '"'
                return match[1] + quote + value + quote if value else match[0]

            updated = re.sub(pattern, replace, original, flags=re.IGNORECASE | re.DOTALL)
            if updated != original:
                line, column = self.getpos()
                start = self.offsets[line - 1] + column
                self.edits.append((start, start + len(original), updated))

        handle_startendtag = handle_starttag

    parser = Rewriter()
    parser.feed(page)
    for start, end, replacement in reversed(parser.edits):
        page = page[:start] + replacement + page[end:]
    return page


def input_hash(source):
    source = Path(source)
    if source.is_file():
        if source.name.endswith(".env"):
            raise PublishError("input.secret", "An environment file is not a public HTML input")
        return digest(source.read_bytes())
    entries = []
    for path in sorted(source.rglob("*")):
        if path.is_symlink():
            raise PublishError("input.symlink", "Static packages cannot contain symlinks")
        if path.is_file():
            if path.name == ".env" or path.name.endswith(".env"):
                raise PublishError("input.secret", "An environment file is inside the public package")
            entries.append([str(path.relative_to(source)), digest(path.read_bytes())])
    return digest(json.dumps(entries).encode())


def freeze_input(source, destination, expected):
    source, destination = Path(source), Path(destination)
    if destination.exists():
        if input_hash(destination) != expected:
            raise PublishError("hosting.conflict", "The retained publishing input has changed")
        return destination
    if source.is_file():
        raw = source.read_bytes()
        if digest(raw) != expected:
            raise PublishError("hosting.conflict", "The publishing input changed during preparation")
        fd, temporary = tempfile.mkstemp(dir=destination.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(raw)
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    else:
        temporary = Path(tempfile.mkdtemp(dir=destination.parent))
        try:
            shutil.copytree(source, temporary / "tree", symlinks=True)
            if input_hash(temporary / "tree") != expected:
                raise PublishError("hosting.conflict", "The static directory changed during preparation")
            os.rename(temporary / "tree", destination)
        finally:
            shutil.rmtree(temporary)
    return destination


def prepare_site(source, directory, env):
    source, directory = Path(source), Path(directory)
    site = directory / "site"
    if source.is_dir():
        if directory.resolve().is_relative_to(source.resolve()):
            raise PublishError("input.state_dir", "Keep publication state outside the public package")
        shutil.copytree(source, site, dirs_exist_ok=True)
    else:
        site.mkdir(parents=True, exist_ok=True)
        original = source.read_text()
        page = original
        parser = ImageSources()
        parser.feed(page)
        pattern = r"(?m)^const travelMapDays = (\[[^\n]*\]);$"
        match = re.search(pattern, page)
        days = json.loads(match[1]) if match else []
        urls = set(parser.images + [day["image"] for day in days])
        mapping = {}
        for url in sorted(urls):
            public_url(url)
            try:
                with urlopen(Request(url, headers={"User-Agent": "web-publish/1"}), timeout=35) as response:
                    public_url(response.url if hasattr(response, "url") else url)
                    data = response.read(25 * 1024 * 1024 + 1)
                    mime = response.headers.get("Content-Type", "").split(";")[0]
            except (OSError, URLError):
                raise PublishError(
                    "cloudflare.assets", "A public image could not be downloaded", safe_fallback=True
                ) from None
            if not mime.startswith("image/") or len(data) > 25 * 1024 * 1024:
                raise PublishError(
                    "cloudflare.assets",
                    "A static image exceeds Pages limits or has an invalid type",
                    safe_fallback=True,
                )
            extension = {
                "image/jpeg": ".jpg",
                "image/png": ".png",
                "image/svg+xml": ".svg",
                "image/webp": ".webp",
                "image/gif": ".gif",
            }.get(mime, ".image")
            relative = "assets/" + digest(data) + extension
            (site / "assets").mkdir(exist_ok=True)
            (site / relative).write_bytes(data)
            mapping[url] = relative
        page = rewrite_image_attributes(page, mapping)
        if match:
            for day in days:
                day["image"] = mapping[day["image"]]
            replacement = "const travelMapDays = " + json.dumps(days, ensure_ascii=False) + ";\n"
            replacement += (
                "travelMapDays.forEach(function(day){day.image=new URL(day.image,document.baseURI).href;});"
            )
            page = re.sub(pattern, lambda _: replacement, page, count=1)
        (site / "index.html").write_text(page)
    if not (site / "index.html").is_file():
        raise PublishError("input.index", "The static package needs index.html")
    files = []
    for path in sorted(site.rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            if env["CLOUDFLARE_API_TOKEN"].encode() in data:
                raise PublishError("input.secret", "A credential is inside the public package")
            files.append({"path": str(path.relative_to(site)), "sha256": digest(data), "bytes": len(data)})
    bundle = directory / "site.zip"
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
        for item in files:
            archive.write(site / item["path"], item["path"])
    manifest = {
        "files": files,
        "html_sha256": digest((site / "index.html").read_bytes()),
        "bundle_sha256": digest(bundle.read_bytes()),
    }
    write_json(directory / "package-manifest.json", manifest)
    return site, manifest


def cloudflare_url(url, subdomain):
    parsed = urlsplit(url)
    if not re.fullmatch(r"[a-z0-9-]+\.pages\.dev", subdomain) or (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or not (parsed.hostname == subdomain or (parsed.hostname or "").endswith("." + subdomain))
    ):
        raise PublishError(
            "cloudflare.url", "The deployment URL does not belong to the selected Pages project"
        )
    return url


def cloudflare_deploy(source, directory, root, config_path=None):
    directory = Path(directory)
    env = credentials(root, config_path)
    project = env["CLOUDFLARE_PAGES_PROJECT"]
    state = load_json(directory / "attempt.json", {})
    subdomain = state.get("subdomain", project + ".pages.dev")
    if state.get("status") == "publishing":
        # A previous process may have died after POST. Resolve by its unique tag.
        try:
            response = api(env, "/pages/projects/" + project + "/deployments")
        except PublishError:
            raise PublishError(
                "cloudflare.unknown", "The pending deployment could not be resolved; do not switch providers"
            ) from None
        found = [
            x
            for x in (response or {}).get("result", [])
            if x.get("deployment_trigger", {}).get("metadata", {}).get("commit_message") == state["tag"]
        ]
        if not found:
            raise PublishError(
                "cloudflare.unknown", "No durable deployment response; do not submit another deployment"
            )
        deployed = found[0]
        if deployed.get("latest_stage", {}).get("status") == "failure":
            raise PublishError(
                "cloudflare.rejected", "The previous Pages deployment failed", safe_fallback=True
            )
        if deployed.get("latest_stage", {}).get("status") != "success":
            raise PublishError("cloudflare.unknown", "The previous Pages deployment is not finished")
        write_json(directory / "provider-response.json", {"success": True, "result": deployed})
    else:
        command = shutil.which("npx")
        if not command:
            raise PublishError("cloudflare.tool", "npx is unavailable", safe_fallback=True)
        site, _ = prepare_site(source, directory, env)
        existing = api(env, "/pages/projects/" + project)
        if existing is None:
            # Creating the Pages project explicitly keeps Wrangler on Pages rather than Workers.
            created = api(env, "/pages/projects", body={"name": project, "production_branch": "main"})
            write_json(directory / "project-response.json", created)
            existing = created
        subdomain = existing["result"].get("subdomain") or subdomain
        tag = "web-publish-" + uuid.uuid4().hex
        write_json(
            directory / "attempt.json",
            {"status": "publishing", "tag": tag, "started_at": now(), "subdomain": subdomain},
        )
        child_env = dict(os.environ, **env)
        child_env.update(
            WRANGLER_SEND_METRICS="false",
            WRANGLER_LOG_SANITIZE="true",
            WRANGLER_LOG_PATH=str(directory / "logs"),
            WRANGLER_OUTPUT_FILE_PATH=str(directory / "wrangler-output.jsonl"),
            CI="true",
            NO_COLOR="1",
        )
        command = [
            command,
            "--yes",
            "--cache",
            str(Path(root) / ".local/hosting/npm-cache"),
            "wrangler@" + WRANGLER_VERSION,
            "pages",
            "deploy",
            str(site),
            "--project-name",
            project,
            "--branch",
            "main",
            "--commit-message",
            tag,
        ]
        try:
            result = subprocess.run(
                command,
                cwd=directory,
                env=child_env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=240,
                check=False,
            )
        except OSError:
            raise PublishError(
                "cloudflare.tool", "Wrangler could not be started", safe_fallback=True
            ) from None
        except subprocess.TimeoutExpired:
            raise PublishError(
                "cloudflare.unknown",
                "Wrangler outcome is unknown; resolve the recorded attempt before retrying",
            ) from None
        safe_log = result.stdout.replace(env["CLOUDFLARE_API_TOKEN"], "[REDACTED]").replace(
            env["CLOUDFLARE_ACCOUNT_ID"], "[ACCOUNT_ID]"
        )
        (directory / "wrangler-output.txt").write_text(safe_log)
        output = directory / "wrangler-output.jsonl"
        if result.returncode and not output.exists() and re.search(r"(?m)^npm (?:error|ERR!)", safe_log):
            raise PublishError(
                "cloudflare.tool", "npm could not prepare the publishing tool", safe_fallback=True
            )
        if result.returncode or not output.is_file():
            raise PublishError(
                "cloudflare.unknown",
                "Wrangler did not return a durable deployment result; resolve the recorded attempt",
            )
        try:
            rows = [json.loads(line) for line in output.read_text().splitlines() if line.strip()]
        except ValueError:
            raise PublishError(
                "cloudflare.unknown", "Wrangler returned an unreadable deployment result"
            ) from None
        record = next((x for x in rows if x.get("type") == "pages-deploy"), None)
        if not record:
            raise PublishError("cloudflare.unknown", "Wrangler returned no Pages deployment ID")
        write_json(directory / "provider-response.json", {"source": "wrangler", "result": record})
        deployed = {"id": record["deployment_id"], "url": record["url"], "created_on": now()}
    outcome = {
        "provider": "cloudflare",
        "url": cloudflare_url(deployed["url"], subdomain),
        "deployed_at": deployed.get("created_on", now()),
        "deployment_id": deployed["id"],
        "project_name": project,
        "injected_content": [],
        "package_dir": str(directory),
    }
    write_json(directory / "outcome.json", outcome)
    return outcome


def verify_cloudflare(outcome, markdown_sha256=None, original_html=b""):
    directory = Path(outcome["package_dir"])
    manifest = load_json(directory / "package-manifest.json")
    checks = []
    for item in manifest["files"]:
        url = urljoin(outcome["url"] + "/", "" if item["path"] == "index.html" else item["path"])
        try:
            with urlopen(Request(url, headers={"User-Agent": "web-publish/1"}), timeout=35) as response:
                raw = response.read(item["bytes"] + 1)
                valid = response.status == 200 and digest(raw) == item["sha256"]
        except (OSError, URLError):
            valid = False
        checks.append({"path": item["path"], "matched": valid, "sha256": item["sha256"]})
    if not all(item["matched"] for item in checks):
        raise PublishError(
            "cloudflare.verify",
            "A confirmed Pages deployment failed HTTP content verification",
            safe_fallback=True,
        )
    return {
        "http_status": 200,
        "verified_at": now(),
        "markdown_sha256": markdown_sha256,
        "resources": checks,
        "html_sha256": manifest["html_sha256"],
        "provider_additions": [],
    }


def edgeone_url(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    return (
        parsed.scheme == "https"
        and not parsed.username
        and not parsed.password
        and (host == "mcp.edgeone.site" or host.endswith(".edgeone.site"))
        and parsed.path.startswith("/share/")
    )


def edgeone_deploy(page, *, opener=None):
    payload = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "deploy-html", "arguments": {"value": page}},
        },
        ensure_ascii=False,
    ).encode()
    if len(payload) > 400_000:
        raise PublishError(
            "edgeone.size",
            "The anonymous HTML request exceeds the publisher's 400 KB limit",
            safe_fallback=True,
        )
    request = Request(
        EDGEONE_ENDPOINT,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
    )
    try:
        with (opener or urlopen)(request, timeout=35) as response:
            text = response.read(1_000_000).decode()
    except (HTTPError, URLError, OSError):
        raise PublishError(
            "edgeone.unknown", "Anonymous EdgeOne outcome is unknown; do not repeat the POST"
        ) from None
    if text.lstrip().startswith("{"):
        value = json.loads(text)
    else:
        messages = [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]
        value = next((m for m in reversed(messages) if "result" in m or "error" in m), {})
    result = value.get("result", {})
    if value.get("error") or result.get("isError"):
        raise PublishError("edgeone.rejected", "Anonymous EdgeOne rejected this page", safe_fallback=True)
    content = "\n".join(row.get("text", "") for row in result.get("content", []) if row.get("type") == "text")
    urls = re.findall(r"https://[^\s<>\"')]+", content)
    url = next((u.rstrip(".,，。") for u in urls if edgeone_url(u.rstrip(".,，。"))), None)
    if not url:
        raise PublishError("edgeone.unknown", "No recognized share URL was returned")
    return {
        "provider": "edgeone",
        "url": url,
        "deployed_at": now(),
        "response": value,
        "injected_content": [],
    }


def verify_edgeone(outcome, markdown_sha256=None, original_html=b"", *, opener=None):
    if not edgeone_url(outcome["url"]):
        raise PublishError("edgeone.url", "Unrecognized anonymous EdgeOne URL")
    try:
        with (opener or urlopen)(
            Request(outcome["url"], headers={"User-Agent": "web-publish/1"}), timeout=35
        ) as response:
            raw = response.read(2_000_000)
            status = response.status
    except (OSError, URLError):
        raise PublishError("edgeone.verify", "The confirmed share URL could not be verified") from None
    # Callers may supply an external content hash; standalone HTML gets an injected hash marker.
    marker = (markdown_sha256 or digest(original_html)).encode()
    if status != 200 or marker not in raw:
        raise PublishError("edgeone.verify", "The share URL does not serve the selected content")
    additions = (
        ["Google Analytics"]
        if re.search(rb"googletagmanager\.com|google-analytics\.com", raw, re.IGNORECASE)
        and not re.search(rb"googletagmanager\.com|google-analytics\.com", original_html, re.IGNORECASE)
        else []
    )
    return {
        "http_status": 200,
        "verified_at": now(),
        "markdown_sha256": markdown_sha256,
        "provider_additions": additions,
    }


def publish(
    source,
    state_dir,
    *,
    root=None,
    provider="auto",
    config_path=None,
    fallback_html=None,
    markdown_sha256=None,
    edgeone_sender=None,
    edgeone_verifier=None,
    expected_sha256=None,
):
    source, state_dir = Path(source).resolve(), Path(state_dir).resolve()
    root = Path(root or Path.cwd()).resolve()
    if provider not in ("auto", "cloudflare", "edgeone"):
        raise PublishError("hosting.provider", "Unsupported publishing provider")
    if not source.exists():
        raise PublishError("input.missing", "The prepared publishing input does not exist")
    if source.is_dir() and state_dir.is_relative_to(source):
        raise PublishError("input.state_dir", "Keep publication state outside the public directory")
    check_public_inputs(source, fallback_html, root, config_path)
    fingerprint = input_hash(source)
    if expected_sha256 is not None and fingerprint != expected_sha256:
        raise PublishError("hosting.conflict", "The selected publishing input no longer matches its baseline")
    fallback_hash = digest(Path(fallback_html).read_bytes()) if fallback_html else None
    state_dir.mkdir(parents=True, exist_ok=True)
    with locked(state_dir / "publisher.lock"):
        state = load_json(
            state_dir / "publisher-state.json",
            {
                "input_sha256": fingerprint,
                "fallback_sha256": fallback_hash,
                "requested_provider": provider,
                "attempts": [],
            },
        )
        if (
            state["input_sha256"] != fingerprint
            or state["requested_provider"] != provider
            or state.get("fallback_sha256") != fallback_hash
        ):
            raise PublishError("hosting.conflict", "Publication state belongs to another input or provider")
        completed = load_json(state_dir / "hosting-response.json")
        if completed and completed.get("verification"):
            return completed
        source = freeze_input(source, state_dir / "input", fingerprint)
        if fallback_html:
            fallback_html = freeze_input(fallback_html, state_dir / "fallback.html", fallback_hash)
        check_public_inputs(source, fallback_html, root, config_path)
        choices = ["cloudflare", "edgeone"] if provider == "auto" else [provider]
        for chosen in choices:
            previous = next((x for x in state["attempts"] if x["provider"] == chosen), None)
            if previous and previous["status"] == "rejected":
                continue
            directory = state_dir / chosen
            directory.mkdir(exist_ok=True)
            attempt = previous or {"provider": chosen, "status": "preparing", "started_at": now()}
            if not previous:
                state["attempts"].append(attempt)
            write_json(state_dir / "publisher-state.json", state)
            try:
                outcome = load_json(directory / "outcome.json")
                if not outcome:
                    if chosen == "cloudflare":
                        outcome = cloudflare_deploy(source, directory, root, config_path)
                    else:
                        if attempt["status"] in ("publishing", "unknown"):
                            raise PublishError(
                                "edgeone.unknown", "A prior anonymous request has no durable response"
                            )
                        candidate = Path(fallback_html) if fallback_html else source
                        if not candidate.is_file():
                            raise PublishError(
                                "edgeone.input",
                                "A static directory needs a prepared single HTML fallback with public HTTPS assets",
                                safe_fallback=True,
                            )
                        page = candidate.read_text()
                        parser = ImageSources()
                        parser.feed(page)
                        for url in parser.images:
                            public_url(url)
                        original = page.encode()
                        if not markdown_sha256:
                            page = "<!-- web-publish-sha256:" + digest(original) + " -->\n" + page
                        attempt["status"] = "publishing"
                        write_json(state_dir / "publisher-state.json", state)
                        outcome = (edgeone_sender or edgeone_deploy)(page)
                        write_json(directory / "outcome.json", outcome)
                attempt.update(status="deployed", url=outcome["url"])
                write_json(state_dir / "publisher-state.json", state)
                if chosen == "cloudflare":
                    verification = verify_cloudflare(outcome, markdown_sha256)
                elif edgeone_verifier:
                    verification = edgeone_verifier(
                        outcome["url"],
                        markdown_sha256,
                        original_html=Path(fallback_html or source).read_bytes(),
                    )
                else:
                    verification = verify_edgeone(
                        outcome, markdown_sha256, Path(fallback_html or source).read_bytes()
                    )
                attempt["status"] = "http_verified"
                outcome.update(
                    verification=verification, attempts=state["attempts"], input_sha256=fingerprint
                )
                outcome["injected_content"] = verification.get(
                    "provider_additions", outcome.get("injected_content", [])
                )
                write_json(state_dir / "publisher-state.json", state)
                write_json(state_dir / "hosting-response.json", outcome)
                return outcome
            except PublishError as error:
                attempt.update(
                    status="unknown" if error.status == "partial" else "rejected", error=error.code
                )
                write_json(state_dir / "publisher-state.json", state)
                if provider == "auto" and chosen == "cloudflare" and error.safe_fallback:
                    continue
                raise
        raise PublishError(
            "hosting.unavailable",
            "All selected providers were unavailable; inspect the recorded attempts",
            safe_fallback=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input")
    parser.add_argument(
        "--state-dir", help="Reuse this directory to resume; do not create a new one for retries"
    )
    parser.add_argument("--root", default=str(Path.cwd()))
    parser.add_argument("--provider", choices=("auto", "cloudflare", "edgeone"), default="auto")
    parser.add_argument("--config", help="Cloudflare env file; values are never printed")
    parser.add_argument("--fallback-html")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Only check Cloudflare credentials and Pages access; do not publish",
    )
    args = parser.parse_args()
    if not args.check and (not args.input or not args.state_dir):
        parser.error("publishing requires --input and --state-dir")
    try:
        if args.check:
            env = credentials(args.root, args.config)
            response = api(env, "/pages/projects")
            result = {
                "configured": True,
                "pages_access": bool(response),
                "project_name": env["CLOUDFLARE_PAGES_PROJECT"],
                "wrangler_version": WRANGLER_VERSION,
            }
        else:
            result = publish(
                args.input,
                args.state_dir,
                root=args.root,
                provider=args.provider,
                config_path=args.config,
                fallback_html=args.fallback_html,
            )
        print(json.dumps({"status": "ok", "data": result}, ensure_ascii=False))
    except PublishError as error:
        print(
            json.dumps(
                {
                    "status": error.status,
                    "code": error.code,
                    "message": str(error),
                },
                ensure_ascii=False,
            )
        )
        raise SystemExit({"invalid": 2, "conflict": 3, "partial": 4, "failure": 1}[error.status])


if __name__ == "__main__":
    main()
