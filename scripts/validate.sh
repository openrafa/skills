#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "==> Checking for symlinks and Python cache artifacts under skills/"
bad_artifacts="$(find skills -type l -o -name '__pycache__' -o -name '*.pyc' -o -name '.DS_Store')"
if [[ -n "$bad_artifacts" ]]; then
  echo "ERROR: Unexpected symlinks or cache artifacts:" >&2
  echo "$bad_artifacts" >&2
  exit 1
fi

echo "==> Checking for root SKILL.md (must be absent in multi-skill repo)"
if [[ -e SKILL.md ]]; then
  echo "ERROR: Root SKILL.md would shadow nested skills in discovery." >&2
  exit 1
fi

echo "==> Validating SKILL.md frontmatter"
python3 - <<'PY'
import re
from pathlib import Path

skills_dir = Path("skills")
entries = sorted(p for p in skills_dir.iterdir() if p.is_dir())
if not entries:
    raise SystemExit("ERROR: No skills found under skills/")

for entry in entries:
    skill_md = entry / "SKILL.md"
    if not skill_md.is_file():
        raise SystemExit(f"ERROR: Missing {skill_md}")
    text = skill_md.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        raise SystemExit(f"ERROR: Missing YAML frontmatter in {skill_md}")
    fm = {}
    for line in match.group(1).splitlines():
        if not line.strip() or line.startswith((" ", "\t", "#")):
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip().strip("'\"")
    if fm.get("name") != entry.name:
        raise SystemExit(f"ERROR: {skill_md}: frontmatter name {fm.get('name')!r} != dir {entry.name!r}")
    if not fm.get("description"):
        raise SystemExit(f"ERROR: {skill_md}: empty description")
    if not fm.get("license"):
        raise SystemExit(f"ERROR: {skill_md}: missing license")
    print(f"  ok {entry.name} (license={fm['license']})")
PY

echo "==> Scanning for private or legacy references"
if grep -rnE --exclude-dir=.git --exclude='validate.sh' \
  'oh-my-memory|xuwenrui|茶目|memory-deliver|memory-share|\.omp/profiles/memory|/Users/' .; then
  echo "ERROR: Found forbidden private or legacy reference." >&2
  exit 1
fi

echo "==> Running unit tests"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s skills/map-image/tests -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s skills/web-publish/tests -v

echo "==> All checks passed"
