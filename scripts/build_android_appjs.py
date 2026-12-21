#!/usr/bin/env python3
"""Build the Android-compatible web UI script (mobile/app.android.js).

The upstream app.js uses ES2020 syntax (optional chaining, nullish coalescing,
Promise.allSettled, AbortController...) which breaks on older Android System
WebView builds: the whole script fails to parse, so every button in the page
stops responding. This script transpiles upstream app.js down to Chrome 61
syntax with esbuild and prepends small polyfills for the few runtime APIs the
transpiler cannot lower.

Usage:
    python3 scripts/build_android_appjs.py <upstream_app.js> [output_path]
"""
import pathlib
import subprocess
import sys
import tempfile

from mobile_ux_patch import apply_mobile_ux
from search_ux_patch import apply_search_ux

PREFIX = """/* Tomato Novel Downloader Mobile: Android compatibility build of upstream app.js.
   Transpiled to Chrome 61 syntax so old Android System WebView can run it;
   the original upstream file is still served to desktop / iOS. */
(function () {
  if (window.Promise) {
    if (!Promise.prototype.finally) {
      Promise.prototype.finally = function (cb) {
        var P = this.constructor || Promise;
        return this.then(
          function (v) { return P.resolve(cb()).then(function () { return v; }); },
          function (e) { return P.resolve(cb()).then(function () { throw e; }); }
        );
      };
    }
    if (!Promise.allSettled) {
      Promise.allSettled = function (iterable) {
        return Promise.all(Array.prototype.map.call(iterable, function (p) {
          return Promise.resolve(p).then(
            function (v) { return { status: 'fulfilled', value: v }; },
            function (r) { return { status: 'rejected', reason: r }; }
          );
        }));
      };
    }
  }
  if (!window.AbortController) {
    window.AbortController = function () { this.signal = { aborted: false }; };
    window.AbortController.prototype.abort = function () { if (this.signal) this.signal.aborted = true; };
  }
})();
"""


MOBILE_UI_PATCH = """// Tomato Novel Downloader Mobile: make Search the default home section and move Status to the end.
(function () {
  try {
    var nav = document.querySelector('.nav');
    var statusLink = nav && nav.querySelector('a[href="#status"]');
    if (nav && statusLink && statusLink !== nav.lastElementChild) nav.appendChild(statusLink);
    var main = document.querySelector('main.main-content');
    var statusSec = document.getElementById('status');
    if (main && statusSec && statusSec !== main.lastElementChild) main.appendChild(statusSec);
    var links = document.querySelectorAll('.nav a');
    var secs = document.querySelectorAll('.section');
    for (var i = 0; i < links.length; i++) {
      links[i].classList.toggle('active', links[i].getAttribute('href') === '#search');
    }
    for (var j = 0; j < secs.length; j++) {
      secs[j].classList.toggle('active', secs[j].id === 'search');
    }
    if (!window.location.hash || window.location.hash === '#status') {
      window.location.hash = '#search';
    }
  } catch (e) {}
})();
"""


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    src = pathlib.Path(sys.argv[1]).resolve()
    out = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else pathlib.Path(__file__).resolve().parent.parent / "mobile" / "app.android.js"
    out.parent.mkdir(parents=True, exist_ok=True)
    source = src.read_text(encoding="utf-8")
    version = (pathlib.Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    source = source.replace("if (!hash) hash = '#status';", "if (!hash) hash = '#search';", 1)
    source = source.replace("if (hint) hint.textContent = '已是最新版本';", "if (hint) hint.textContent = '已是最新封装版';", 1)
    old_version_line = "document.getElementById('version').textContent = data.version || '';"
    if old_version_line not in source:
        raise SystemExit("status version line not found in upstream app.js")
    # Show the wrapper project's own version instead of the upstream kernel version.
    source = source.replace(old_version_line, f"document.getElementById('version').textContent = '{version}';", 1)
    source = apply_search_ux(source)
    source = apply_mobile_ux(source)
    source += "\n\n" + MOBILE_UI_PATCH + "\n"
    with tempfile.TemporaryDirectory() as td:
        tmp_in = pathlib.Path(td) / "app.input.js"
        tmp_out = pathlib.Path(td) / "app.esbuild.js"
        tmp_in.write_text(source, encoding="utf-8")
        subprocess.run(
            [
                "npx", "--yes", "esbuild@0.24.0", str(tmp_in),
                "--target=chrome61", "--format=iife",
                "--outfile=" + str(tmp_out),
            ],
            check=True,
        )
        transpiled = tmp_out.read_text(encoding="utf-8")
    out.write_text(PREFIX + transpiled, encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
