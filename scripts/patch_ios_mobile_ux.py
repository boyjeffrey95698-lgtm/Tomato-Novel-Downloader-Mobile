#!/usr/bin/env python3
"""Apply the shared mobile library/format UX patch to the upstream Web UI before the iOS build."""

import pathlib
import sys

from mobile_ux_patch import apply_mobile_ux


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: patch_ios_mobile_ux.py <upstream_dir>", file=sys.stderr)
        return 2
    root = pathlib.Path(sys.argv[1]).resolve()
    templates = root / "src" / "ui" / "web" / "templates"
    app_js = templates / "app.js"
    index_html = templates / "index.html"
    if not app_js.is_file() or not index_html.is_file():
        print(f"templates not found under {templates}", file=sys.stderr)
        return 1
    js = app_js.read_text(encoding="utf-8")
    app_js.write_text(apply_mobile_ux(js), encoding="utf-8")
    html = index_html.read_text(encoding="utf-8")
    if 'class="tnm-ios"' not in html:
        html = html.replace('<html lang="zh-CN"', '<html lang="zh-CN" class="tnm-ios"', 1)
        index_html.write_text(html, encoding="utf-8")
    print("applied mobile library/format UX patch to iOS source")
    return 0


if __name__ == "__main__":
    sys.exit(main())
