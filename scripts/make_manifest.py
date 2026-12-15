#!/usr/bin/env python3
"""Generate hashes for published source, docs, metadata and samples only."""
import hashlib
import json
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
ROOT_FILES = {"LICENSE", "README.md", "README.en.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "THIRD_PARTY_NOTICES.md", "CITATION.cff", "requirements.txt", ".gitignore", ".gitattributes", ".editorconfig"}
DIRS = {".github", ".qwenwork-plugin", "adapters", "reference-copies", "scripts", "skills", "skills-snapshot", "samples", "docs"}


def release_paths():
    for p in sorted(PKG.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(PKG)
        if any(x in {"__pycache__", ".git", ".pytest_cache"} for x in rel.parts) or p.suffix in {".pyc", ".pyo"}:
            continue
        if rel.parts[:2] == ("samples", "hbust-aiagent-2026"):
            continue
        if (len(rel.parts) == 1 and (p.name in ROOT_FILES or p.match("CHANGELOG-*.md"))) or rel.parts[0] in DIRS:
            yield p


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    files = {p.relative_to(PKG).as_posix(): sha(p) for p in release_paths()}
    (PKG / "MANIFEST-sha256.json").write_text(json.dumps(files, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Hashed {len(files)} release files")


if __name__ == "__main__":
    main()
