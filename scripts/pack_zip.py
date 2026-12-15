#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 Python zipfile 重新打包，显式设置 UTF-8 文件名标记（0x800）。

用法：
  python3 scripts/pack_zip.py --src . --root zhisaitong --out dist/zhisaitong-1.1.3-clean.zip
不指定 encoding；中文条目由 zipfile 以 UTF-8 编码并带 0x800 标记。
"""
import argparse, zipfile
from pathlib import Path

SKIP_DIRS = {"__pycache__", ".git", ".idea", ".vscode", "dist", "zip-extract", ".venv", "venv", ".pytest_cache", "private", "local-data"}
SKIP_SUFFIX = {".pyc", ".pyo"}
SKIP_NAMES = {".DS_Store", "Thumbs.db"}
GENERATED_ROOT_DIRS = {"runs", "repro", "run-output"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=".")
    ap.add_argument("--root", default="zhisaitong")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    src = Path(a.src).resolve()
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    count = 0
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(src.rglob("*")):
            if p.is_dir() or p == out:
                continue
            rel = p.relative_to(src)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            if rel.parts[:2] == ("samples", "hbust-aiagent-2026"):
                continue
            if p.is_symlink() or p.name.startswith(".env") or p.suffix.lower() in {".pem", ".key", ".p12", ".log"} or p.name in {"credentials.json", "secrets.json"}:
                continue
            if rel.parts[0] in GENERATED_ROOT_DIRS:
                continue
            if len(rel.parts) == 1 and (p.name == "verification.json" or p.match("RESULTS*.md")):
                continue
            if p.suffix.lower() in SKIP_SUFFIX or p.name in SKIP_NAMES:
                continue
            arc = str(Path(a.root) / rel)
            info = zipfile.ZipInfo.from_file(p, arc)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.flag_bits |= 0x800          # UTF-8 文件名标记
            with open(p, "rb") as f:
                z.writestr(info, f.read())
            count += 1
    print(f"packed {count} files -> {out}")
    # 自检：所有非 ASCII 条目必须带 0x800
    with zipfile.ZipFile(out) as z:
        bad = [i.filename for i in z.infolist()
               if any(ord(c) > 127 for c in i.filename) and not (i.flag_bits & 0x800)]
    print(f"utf8_flag_missing={bad}")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
