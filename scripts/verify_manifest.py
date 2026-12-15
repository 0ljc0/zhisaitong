#!/usr/bin/env python3
"""Verify the published SHA-256 file manifest."""
import json
from make_manifest import PKG, release_paths, sha

expected = json.loads((PKG / "MANIFEST-sha256.json").read_text(encoding="utf-8"))
actual = {p.relative_to(PKG).as_posix(): sha(p) for p in release_paths()}
missing = sorted(expected.keys() - actual.keys())
extra = sorted(actual.keys() - expected.keys())
changed = sorted(k for k in expected.keys() & actual.keys() if actual[k] != expected[k])
print(json.dumps({"files": len(expected), "missing": missing, "extra": extra, "changed": changed}, ensure_ascii=False))
raise SystemExit(1 if missing or extra or changed else 0)
