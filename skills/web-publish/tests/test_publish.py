"""Offline unit tests for web-publish; no credentials or real network requests."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import publish  # noqa: E402


SYNTHETIC_ACCOUNT = "0123456789abcdef0123456789abcdef"
SYNTHETIC_TOKEN = "cf-synthetic-test-token-value"


class WebPublishTests(unittest.TestCase):
    def test_config_precedence_and_default_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "workspace"
            xdg = Path(tmp) / "xdg"
            user_cfg = xdg / "web-publish" / "cloudflare.env"
            ws_cfg = root / ".local" / "cloudflare.env"
            explicit_cfg = Path(tmp) / "custom.env"
            user_cfg.parent.mkdir(parents=True)
            ws_cfg.parent.mkdir(parents=True)
            user_cfg.write_text(
                f"CLOUDFLARE_API_TOKEN=user-tok\n"
                f"CLOUDFLARE_ACCOUNT_ID={SYNTHETIC_ACCOUNT}\n"
            )
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(xdg)}, clear=True):
                vals = publish.credentials(root)
                self.assertEqual(vals["CLOUDFLARE_API_TOKEN"], "user-tok")
                self.assertEqual(vals["CLOUDFLARE_PAGES_PROJECT"], "web-publish-share")

                ws_cfg.write_text(
                    "CLOUDFLARE_API_TOKEN=ws-tok\n"
                    "CLOUDFLARE_PAGES_PROJECT=custom-site\n"
                )
                vals = publish.credentials(root)
                self.assertEqual(vals["CLOUDFLARE_API_TOKEN"], "ws-tok")
                self.assertEqual(vals["CLOUDFLARE_PAGES_PROJECT"], "custom-site")

            with patch.dict(
                os.environ,
                {"XDG_CONFIG_HOME": str(xdg), "CLOUDFLARE_API_TOKEN": "env-tok"},
                clear=True,
            ):
                vals = publish.credentials(root)
                self.assertEqual(vals["CLOUDFLARE_API_TOKEN"], "env-tok")

            explicit_cfg.write_text(
                f"CLOUDFLARE_API_TOKEN=file-tok\n"
                f"CLOUDFLARE_ACCOUNT_ID={SYNTHETIC_ACCOUNT}\n"
                f"CLOUDFLARE_PAGES_PROJECT=explicit-proj\n"
            )
            with patch.dict(os.environ, {}, clear=True):
                vals = publish.credentials(root, config_path=str(explicit_cfg))
                self.assertEqual(vals["CLOUDFLARE_API_TOKEN"], "file-tok")
                self.assertEqual(vals["CLOUDFLARE_PAGES_PROJECT"], "explicit-proj")

    def test_check_public_inputs_rejects_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "index.html"
            page.write_text(f"<p>{SYNTHETIC_TOKEN}</p>")
            with patch.dict(
                os.environ,
                {
                    "CLOUDFLARE_API_TOKEN": SYNTHETIC_TOKEN,
                    "CLOUDFLARE_ACCOUNT_ID": SYNTHETIC_ACCOUNT,
                },
                clear=True,
            ):
                with self.assertRaises(publish.PublishError) as ctx:
                    publish.check_public_inputs(page, None, root, None)
                self.assertEqual(ctx.exception.code, "input.secret")

    def test_input_hash_rejects_env_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_file = root / "secret.env"
            env_file.write_text("KEY=val\n")
            with self.assertRaises(publish.PublishError) as ctx:
                publish.input_hash(env_file)
            self.assertEqual(ctx.exception.code, "input.secret")

            site = root / "site"
            site.mkdir()
            (site / "index.html").write_text("<h1>ok</h1>")
            (site / ".env").write_text("KEY=val\n")
            with self.assertRaises(publish.PublishError) as ctx:
                publish.input_hash(site)
            self.assertEqual(ctx.exception.code, "input.secret")

            (site / ".env").unlink()
            (site / "link.html").symlink_to(site / "index.html")
            with self.assertRaises(publish.PublishError) as ctx:
                publish.input_hash(site)
            self.assertEqual(ctx.exception.code, "input.symlink")

    def test_public_url_validation(self):
        self.assertEqual(
            publish.public_url("https://example.com/photo.png"),
            "https://example.com/photo.png",
        )
        bad_urls = [
            "http://example.com/photo.png",
            "https://user:pass@example.com/photo.png",
            "https://example.com/map?key=SECRET",
            "https://example.com/map?token=SECRET",
            "https://example.com/map?access_token=SECRET",
            "https://example.com/map?securityjscode=SECRET",
            "file:///etc/passwd",
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaises(publish.PublishError) as ctx:
                    publish.public_url(url)
                self.assertEqual(ctx.exception.code, "input.image_url")

    def test_publish_edgeone_idempotent_and_conflict_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "page.html"
            page.write_text("<!doctype html><title>Test</title><p>Hello</p>")
            state_dir = root / "attempt"
            sent = []

            def fake_sender(html_text):
                sent.append(html_text)
                return {
                    "provider": "edgeone",
                    "url": "https://mcp.edgeone.site/share/synthetic-id",
                    "deployed_at": "2026-12-23T00:00:00Z",
                    "injected_content": [],
                }

            def fake_verifier(url, md_hash, original_html=b""):
                return {
                    "http_status": 200,
                    "verified_at": "2026-12-23T00:00:01Z",
                    "markdown_sha256": md_hash,
                    "provider_additions": [],
                }

            first = publish.publish(
                page,
                state_dir,
                root=root,
                provider="edgeone",
                edgeone_sender=fake_sender,
                edgeone_verifier=fake_verifier,
            )
            self.assertEqual(len(sent), 1)
            self.assertIn("web-publish-sha256:", sent[0])
            self.assertTrue((state_dir / "publisher-state.json").is_file())
            self.assertTrue((state_dir / "hosting-response.json").is_file())
            self.assertEqual(first["url"], "https://mcp.edgeone.site/share/synthetic-id")

            # Replaying with the same input and state_dir must not re-send.
            second = publish.publish(
                page,
                state_dir,
                root=root,
                provider="edgeone",
                edgeone_sender=fake_sender,
                edgeone_verifier=fake_verifier,
            )
            self.assertEqual(len(sent), 1)
            self.assertEqual(second["url"], first["url"])

            # Mutating input for the same state_dir must raise hosting.conflict.
            page.write_text("<!doctype html><title>Test</title><p>Changed</p>")
            with self.assertRaises(publish.PublishError) as ctx:
                publish.publish(
                    page,
                    state_dir,
                    root=root,
                    provider="edgeone",
                    edgeone_sender=fake_sender,
                    edgeone_verifier=fake_verifier,
                )
            self.assertEqual(ctx.exception.code, "hosting.conflict")

            saved = json.loads((state_dir / "publisher-state.json").read_text())
            self.assertEqual(saved["attempts"][0]["status"], "http_verified")


if __name__ == "__main__":
    unittest.main()
