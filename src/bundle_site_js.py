#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S3-05：把 site/src/{core,data,charts,views} 模块按 site/modules.json 打包为单份 IIFE。

说明：本项目原 app.js 为单个 IIFE，跨模块共享词法作用域；为保证行为 100% 等价，
这里采用确定性拼接打包（模块在共享 IIFE 内按顺序求值），产物仍是单份内联脚本，
不产生额外网络请求。若后续改为 ESM，可无缝替换为 Vite/Rollup。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load_modules(site_dir: Path) -> list[Path]:
    site_dir = Path(site_dir)
    man = json.loads((site_dir / "modules.json").read_text(encoding="utf-8"))
    out = [site_dir / m["path"] for m in man["order"]]
    listed = {p.resolve() for p in out}
    extra = sorted(str(p.relative_to(site_dir)) for p in (site_dir / "src").rglob("*.js") if p.resolve() not in listed)
    if extra:
        raise RuntimeError(f"site/modules.json 未登记的模块: {extra}")
    for p in out:
        if not p.exists():
            raise FileNotFoundError(f"模块缺失: {p}")
    return out


def bundle_app_js(site_dir: Path, check: bool = True) -> str:
    site_dir = Path(site_dir)
    text = "".join(p.read_text(encoding="utf-8") for p in load_modules(site_dir))
    if check:
        app = site_dir / "app.js"
        if app.exists() and app.read_text(encoding="utf-8") != text:
            raise RuntimeError("site/app.js 与 site/src 打包结果不一致；请运行 python3 src/bundle_site_js.py")
    return text


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    site = Path(args[0] if args else Path(__file__).resolve().parents[1] / "site")
    text = bundle_app_js(site, check=False)
    (site / "app.js").write_text(text, encoding="utf-8")
    mods = load_modules(site)
    print(json.dumps({"ok": True, "modules": len(mods), "chars": len(text)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
