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

PREFIX = """/* Tomato-Novel-Mobile: Android compatibility build of upstream app.js.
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


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    src = pathlib.Path(sys.argv[1]).resolve()
    out = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else pathlib.Path(__file__).resolve().parent.parent / "mobile" / "app.android.js"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp_out = pathlib.Path(td) / "app.esbuild.js"
        subprocess.run(
            [
                "npx", "--yes", "esbuild@0.24.0", str(src),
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