#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S3-04 数据资产恢复（类 DVC fetch）：大文件不进 git，按 manifest 校验后恢复。

用法：
  python3 scripts/hydrate_data.py --check                 # 只校验本地现有文件
  python3 scripts/hydrate_data.py --source /backup/data   # 从完整 data 备份目录复制
  python3 scripts/hydrate_data.py --tarball assets.tar.gz # 从离线 tar.gz 解包
  python3 scripts/hydrate_data.py --url https://.../assets.tar.gz
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data_assets_manifest.json"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(p: Path = MANIFEST) -> dict:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def verify(manifest: dict, root: Path = ROOT) -> tuple[int, int, list[str]]:
    ok = 0
    missing: list[str] = []
    bad: list[str] = []
    for a in manifest["assets"]:
        dst = root / a["path"]
        if "symlink_to" in a:
            if dst.is_symlink() and os.readlink(dst) == a["symlink_to"]:
                ok += 1
            else:
                bad.append(a["path"] + " (symlink)")
            continue
        if not dst.exists():
            missing.append(a["path"])
            continue
        if dst.stat().st_size == a["size"] and sha256(dst) == a["sha256"]:
            ok += 1
        else:
            bad.append(a["path"] + " (hash/size mismatch)")
    return ok, len(manifest["assets"]), missing + bad


def _extract_tar(tarpath: Path, dest: Path) -> None:
    with tarfile.open(tarpath, "r:gz") as tf:
        for m in tf.getmembers():
            if m.name.startswith("/") or ".." in Path(m.name).parts:
                raise RuntimeError(f"unsafe tar member: {m.name}")
        tf.extractall(dest)


def _find_in_dir(src: Path, rel: str) -> Path:
    # 支持 --source 指向 data 目录或仓库根
    for cand in (src / rel, src / "data" / Path(rel).name if rel.startswith("data/common/") else src / rel,
                 src / "data" / rel[5:] if rel.startswith("data/") else src / rel):
        if cand.exists():
            return cand
    return src / rel


def restore_from_dir(manifest: dict, src: Path, root: Path = ROOT) -> int:
    n = 0
    for a in manifest["assets"]:
        dst = root / a["path"]
        if "symlink_to" in a:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.is_symlink() and os.readlink(dst) == a["symlink_to"]:
                continue
            if dst.exists() and not dst.is_symlink():
                dst.unlink()
            if dst.is_symlink():
                dst.unlink()
            dst.symlink_to(a["symlink_to"])
            n += 1
            continue
        if dst.exists() and dst.stat().st_size == a["size"] and sha256(dst) == a["sha256"]:
            continue
        # 搜索常见布局
        cands = [src / a["path"], src / "data" / a["path"][5:], src / Path(a["path"]).name]
        # PDF 在源 data/funds/<code>/knowledge/reports 或 源 funds/.../
        found = next((c for c in cands if c.exists()), None)
        if not found and a["path"].startswith("data/common/stocks/"):
            found = src / "common" / "stocks" / Path(a["path"]).name
        if not found:
            print(f"[hydrate] missing in source: {a['path']}", file=sys.stderr)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(found, dst)
        if sha256(dst) != a["sha256"]:
            raise RuntimeError(f"checksum mismatch after copy: {a['path']}")
        n += 1
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="恢复/校验 S3-04 外部大文件")
    ap.add_argument("--manifest", default=str(MANIFEST))
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--source", default="")
    ap.add_argument("--tarball", default="")
    ap.add_argument("--url", default="")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root)
    manifest = load_manifest(Path(a.manifest))
    if a.source:
        n = restore_from_dir(manifest, Path(a.source), root)
        print(f"[hydrate] restored {n} assets from {a.source}")
    elif a.tarball or a.url:
        tmp = Path(tempfile.mkdtemp(prefix="fv_hydrate_"))
        tp = Path(a.tarball) if a.tarball else tmp / "assets.tar.gz"
        if a.url:
            print(f"[hydrate] downloading {a.url}")
            urllib.request.urlretrieve(a.url, tp)
        _extract_tar(tp, tmp)
        # tarball 内可直接是 data/ 布局或含 data/
        src = tmp
        n = restore_from_dir(manifest, src, root)
        print(f"[hydrate] restored {n} assets from archive")
    ok, total, problems = verify(manifest, root)
    print(json.dumps({"ok": len(problems) == 0, "ok_assets": ok, "total": total, "problems": problems[:20]}, ensure_ascii=False))
    if problems and not (a.source or a.tarball or a.url):
        print("提示：新 clone 缺少大文件时，用 --source /path/to/full/data 或 --tarball assets.tar.gz 恢复；"
              "页面预览（index.html）与核心卫生测试不依赖这些文件。", file=sys.stderr)
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
