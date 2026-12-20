#!/usr/bin/env python3
"""Patch the upstream Tomato-Novel-Downloader source so it can be built as an
iOS static library exposing `tomato_ios_start` to the Swift wrapper app.

Usage: prepare_ios_rust.py <upstream_dir> <ios_ffi.rs>
"""

import pathlib
import shutil
import sys


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: prepare_ios_rust.py <upstream_dir> <ios_ffi.rs>", file=sys.stderr)
        return 2

    root = pathlib.Path(sys.argv[1]).resolve()
    ffi_src = pathlib.Path(sys.argv[2]).resolve()
    src = root / "src"
    main_rs = src / "main.rs"
    lib_rs = src / "lib.rs"

    if not main_rs.is_file():
        print(f"not found: {main_rs}", file=sys.stderr)
        return 1

    text = main_rs.read_text(encoding="utf-8")

    # 1) Turn the binary entry point into library entry points.
    old = (
        "fn main() -> Result<()> {\n"
        "    let cli = Cli::parse();\n"
        "\n"
        "    if cli.version {"
    )
    new = (
        "pub fn cli_main() -> Result<()> {\n"
        "    let cli = Cli::parse();\n"
        "    cli_main_with(cli)\n"
        "}\n"
        "\n"
        "pub fn cli_main_from(args: Vec<String>) -> Result<()> {\n"
        "    let cli = Cli::parse_from(args);\n"
        "    cli_main_with(cli)\n"
        "}\n"
        "\n"
        "fn cli_main_with(cli: Cli) -> Result<()> {\n"
        "    if cli.version {"
    )
    count = text.count(old)
    if count != 1:
        print(f"expected exactly 1 entry-point match in main.rs, found {count}", file=sys.stderr)
        return 1
    text = text.replace(old, new)
    text += '\n#[cfg(target_os = "ios")]\npub mod ios_ffi;\n'
    lib_rs.write_text(text, encoding="utf-8")

    # 2) Tiny binary shim so the original CLI still builds normally.
    main_rs.write_text(
        "fn main() -> anyhow::Result<()> {\n"
        "    tomato_core::cli_main()\n"
        "}\n",
        encoding="utf-8",
    )

    # 3) Add the FFI module.
    shutil.copyfile(ffi_src, src / "ios_ffi.rs")

    # 4) Add the [lib] target (rlib for the binary shim + staticlib for the iOS app).
    cargo = root / "Cargo.toml"
    cargo_text = cargo.read_text(encoding="utf-8")
    if "[lib]" not in cargo_text:
        cargo_text += (
            '\n[lib]\n'
            'name = "tomato_core"\n'
            'crate-type = ["rlib", "staticlib"]\n'
        )
        cargo.write_text(cargo_text, encoding="utf-8")

    # 5) Append the shared mobile layout CSS to the embedded Web UI stylesheet
    #    (APP_CSS = include_str!("templates/app.css") is compiled into the static lib).
    mobile_css = pathlib.Path(__file__).resolve().parent.parent / "mobile" / "mobile.css"
    app_css = src / "ui" / "web" / "templates" / "app.css"
    if mobile_css.is_file() and app_css.is_file():
        css = app_css.read_text(encoding="utf-8")
        marker = "/* Tomato-Novel-Mobile: mobile layout patch */"
        if marker not in css:
            css += "\n\n" + marker + "\n" + mobile_css.read_text(encoding="utf-8") + "\n"
            app_css.write_text(css, encoding="utf-8")
            print("appended mobile.css ->", app_css)
        else:
            print("mobile.css already appended")
    else:
        print(
            f"warning: mobile.css not applied (css={mobile_css.is_file()}, app_css={app_css.is_file()})",
            file=sys.stderr,
        )

    print("patched upstream source:", root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
