#!/usr/bin/env python3
"""Patch the upstream Tomato-Novel-Downloader source so it can be built as an
iOS static library exposing `tomato_ios_start` to the Swift wrapper app.

Usage: prepare_ios_rust.py <upstream_dir> <ios_ffi.rs>
"""

import pathlib
import re
import shutil
import sys

from search_ux_patch import apply_search_ux

# ── iOS wrapper patches ─────────────────────────────────────────────

SEARCH_RS_FALLBACK = r"""use axum::Json;
use axum::extract::{Query, State};
use axum::http::StatusCode;
use serde::Deserialize;
use serde_json::{Value, json};

use crate::ui::web::state::AppState;

const SEARCH_FALLBACK_ENDPOINT: &str = "https://api.fanqiecli.com/api/search";

#[derive(Debug, Deserialize)]
pub(crate) struct SearchQuery {
    pub(crate) q: String,
}

pub(crate) async fn api_search(
    State(_state): State<AppState>,
    Query(q): Query<SearchQuery>,
) -> Result<Json<Value>, (StatusCode, Json<Value>)> {
    let keyword = q.q.trim().to_string();
    if keyword.is_empty() {
        return Ok(Json(json!({"items": []})));
    }

    let client = reqwest::Client::builder()
        .timeout(std::time::Duration::from_secs(20))
        .user_agent("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
        .build()
        .map_err(|err| api_error(StatusCode::INTERNAL_SERVER_ERROR, format!("搜索客户端初始化失败: {err}")))?;

    let resp = client
        .get(SEARCH_FALLBACK_ENDPOINT)
        .query(&[("q", keyword.as_str()), ("offset", "0"), ("search_id", "")])
        .header(reqwest::header::ACCEPT, "application/json")
        .send()
        .await
        .map_err(|err| api_error(StatusCode::BAD_GATEWAY, format!("搜索请求失败: {err}")))?;

    let status = resp.status();
    if !status.is_success() {
        let text = resp.text().await.unwrap_or_default();
        let detail: String = text.chars().take(200).collect();
        return Err(api_error(
            StatusCode::BAD_GATEWAY,
            format!("搜索服务返回 {status}: {detail}"),
        ));
    }

    let data: Value = resp
        .json()
        .await
        .map_err(|err| api_error(StatusCode::BAD_GATEWAY, format!("搜索响应解析失败: {err}")))?;
    let raw_items = data
        .get("items")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();

    let items: Vec<Value> = raw_items
        .into_iter()
        .filter_map(|b| {
            let book_id = value_to_string(b.get("book_id"))
                .or_else(|| value_to_string(b.get("bookId")))?;
            let title = b
                .get("book_name")
                .or_else(|| b.get("title"))
                .and_then(Value::as_str)
                .unwrap_or("")
                .trim()
                .to_string();
            let author = b
                .get("author")
                .and_then(Value::as_str)
                .unwrap_or("")
                .trim()
                .to_string();
            Some(json!({
                "book_id": book_id,
                "title": title,
                "author": author,
                "raw": b,
            }))
        })
        .collect();

    Ok(Json(json!({"items": items})))
}

fn value_to_string(value: Option<&Value>) -> Option<String> {
    match value {
        Some(Value::String(s)) => {
            let trimmed = s.trim();
            if trimmed.is_empty() {
                None
            } else {
                Some(trimmed.to_string())
            }
        }
        Some(Value::Number(n)) => Some(n.to_string()),
        _ => None,
    }
}

fn api_error(status: StatusCode, message: impl Into<String>) -> (StatusCode, Json<Value>) {
    (status, Json(json!({"items": [], "error": message.into()})))
}
"""

APP_UPDATE_RS_FALLBACK = r"""const WRAPPER_BUILD_INFO_URL: &str =
    "https://github.com/boyjeffrey95698-lgtm/Tomato-Novel-Downloader-Mobile/releases/download/build-latest/build-info.txt";
const WRAPPER_RELEASES_URL: &str =
    "https://github.com/boyjeffrey95698-lgtm/Tomato-Novel-Downloader-Mobile/releases/latest";

fn current_wrapper_build_id() -> String {
    option_env!("TND_WRAPPER_BUILD_ID")
        .unwrap_or("dev")
        .trim()
        .to_string()
}

pub(crate) async fn api_app_update() -> Result<Json<Value>, (StatusCode, Json<Value>)> {
    let current_version = option_env!("TND_WRAPPER_VERSION").unwrap_or(env!("CARGO_PKG_VERSION"));
    let current_tag = format!("v{current_version}");
    let current_build = current_wrapper_build_id();

    let client = reqwest::Client::builder()
        .timeout(std::time::Duration::from_secs(15))
        .user_agent("Tomato-Novel-Downloader-Mobile-iOS")
        .build()
        .map_err(|err| api_update_error(format!("更新检查初始化失败: {err}")))?;

    let resp = client
        .get(WRAPPER_BUILD_INFO_URL)
        .header(reqwest::header::ACCEPT, "text/plain, */*")
        .send()
        .await
        .map_err(|err| api_update_error(format!("网络请求失败: {err}")))?;
    if !resp.status().is_success() {
        return Err(api_update_error(format!(
            "更新源返回 HTTP {}",
            resp.status()
        )));
    }
    let remote_build = resp.text().await.unwrap_or_default().trim().to_string();
    if remote_build.is_empty() || remote_build.len() > 128 {
        return Err(api_update_error("更新源返回了无效的构建信息".to_string()));
    }

    let short_id = |id: &str| -> String { id.chars().take(8).collect() };
    let remote_short = short_id(&remote_build);
    let local_short = short_id(&current_build);
    let has_update = current_build != "dev"
        && !current_build.is_empty()
        && remote_build != current_build;
    let latest_tag = format!("build-{remote_short}");
    let (latest_name, latest_body) = if has_update {
        (
            "Tomato Novel Downloader Mobile 新构建",
            format!(
                "发现新的封装版构建（{}）。当前安装版本为 {}，请点击“打开 Release”下载最新安装包后重新安装。",
                remote_short, local_short
            ),
        )
    } else {
        (
            "Tomato Novel Downloader Mobile 封装版",
            "当前已是最新的封装版构建。".to_string(),
        )
    };

    Ok(Json(json!({
        "current": current_version,
        "current_tag": current_tag,
        "latest_tag": latest_tag,
        "latest_name": latest_name,
        "latest_body": latest_body,
        "latest_url": WRAPPER_RELEASES_URL,
        "published_at": Value::Null,
        "has_update": has_update,
        "has_hotfix": false,
        "docker_build": false,
    })))
}

fn api_update_error(message: String) -> (StatusCode, Json<Value>) {
    (
        StatusCode::BAD_GATEWAY,
        Json(json!({"error": format!("检查更新失败: {message}")})),
    )
}

"""


def apply_ios_unsupported_ui(html: str, js: str) -> tuple[str, str]:
    """Hide/remove UI controls that require features not compiled into the iOS build.

    The iOS build uses `--no-default-features --features no-official-api,docker`:
    - no `official-api`: official API toggle, segment comments and comment media don't exist
    - no `tts`: audiobook generation doesn't exist
    - no desktop shell: auto-open downloaded files and the legacy CLI UI option don't apply
    """
    for field_id in ("cfgEnableAudiobook", "cfgAudiobookFormat"):
        pattern = re.compile(
            r'\n[ \t]*<div class="config-field">\s*'
            r'(?:(?!</div>).)*?id="' + re.escape(field_id) + r'"(?:(?!</div>).)*?</div>',
            re.S,
        )
        html, count = pattern.subn("", html, count=1)
        if count != 1:
            raise RuntimeError(f"quick config field not found in index.html: {field_id}")

    lines_to_remove = [
        "      { key: 'auto_open_downloaded_files', label: '下载完成后自动打开', type: 'bool' },\n",
        "      { key: 'old_cli', label: '旧版 CLI UI', type: 'bool' },\n",
        "      { key: 'use_official_api', label: '使用官方 API', type: 'bool' },\n",
        "      { key: 'download_comment_images', label: '下载评论图片', type: 'bool' },\n",
        "      { key: 'download_comment_avatars', label: '下载评论头像', type: 'bool' },\n",
    ]
    for line in lines_to_remove:
        if line not in js:
            raise RuntimeError(f"full config field not found in app.js: {line.strip()}")
        js = js.replace(line, "", 1)

    # Drop the whole segment-comments section.
    seg_start = js.index("  {\n    title: '段评',")
    media_start = js.index("  {\n    title: '媒体下载',", seg_start)
    js = js[:seg_start] + js[media_start:]

    # Drop the whole audiobook section (TTS feature is disabled on iOS).
    audio_start = js.index("  {\n    title: '有声书',")
    audio_end = js.index("\n];\n\nconst AUDIOBOOK_VOICE_PRESETS", audio_start)
    js = js[:audio_start] + js[audio_end:]

    # The remaining API list is for third-party chapter content on iOS.
    js = js.replace("    title: 'API',", "    title: '第三方 API',", 1)
    js = js.replace(
        "{ key: 'api_endpoints', label: 'API 列表', type: 'list', placeholder: '每行一条或用逗号分隔' }",
        "{ key: 'api_endpoints', label: '正文 API 地址', type: 'list', placeholder: '每行一条或逗号分隔；用于获取章节正文' }",
        1,
    )

    # Quick save should always leave audiobook off on iOS and never send the removed format field.
    old_save = (
        "  const ea = !!document.getElementById('cfgEnableAudiobook')?.checked;\n"
        "  const af = document.getElementById('cfgAudiobookFormat')?.value;\n"
        "\n"
        "  await j('/api/config', {\n"
        "    method: 'POST',\n"
        "    headers: { 'content-type': 'application/json' },\n"
        "    body: JSON.stringify({\n"
        "      novel_format: nf,\n"
        "      enable_audiobook: ea,\n"
        "      audiobook_format: af\n"
        "    })\n"
        "  });"
    )
    new_save = (
        "  await j('/api/config', {\n"
        "    method: 'POST',\n"
        "    headers: { 'content-type': 'application/json' },\n"
        "    body: JSON.stringify({\n"
        "      novel_format: nf,\n"
        "      enable_audiobook: false\n"
        "    })\n"
        "  });"
    )
    if old_save not in js:
        raise RuntimeError("saveConfig block not found in app.js")
    js = js.replace(old_save, new_save, 1)
    return html, js


def patch_ios_web_ui(src: pathlib.Path) -> None:
    """Rewrite navigation order, default home page and wrapper update text."""
    index_path = src / "ui" / "web" / "templates" / "index.html"
    app_js_path = src / "ui" / "web" / "templates" / "app.js"

    html = index_path.read_text(encoding="utf-8")
    nav_open = '<nav class="nav">'
    nav_close = "</nav>"
    nav_start = html.index(nav_open) + len(nav_open)
    nav_end = html.index(nav_close, nav_start)
    nav = html[nav_start:nav_end]

    status_match = re.search(r'\s*<a href="#status".*?</a>', nav, re.S)
    if not status_match:
        raise RuntimeError("status nav link not found in index.html")
    status_link = status_match.group(0).strip()
    status_link = re.sub(
        r'^<a href="#status"[^>]*>', '<a href="#status">', status_link, count=1
    )
    nav = nav[: status_match.start()] + nav[status_match.end() :]
    if '<a href="#search"' not in nav:
        raise RuntimeError("search nav link not found in index.html")
    nav = re.sub(
        r'<a href="#search"[^>]*>', '<a href="#search" class="active">', nav, count=1
    )
    nav = nav.rstrip() + "\n            " + status_link + "\n        "
    html = html[:nav_start] + nav + html[nav_end:]

    html = re.sub(
        r'<section id="status" class="section[^"]*">',
        '<section id="status" class="section">',
        html,
        count=1,
    )
    html = re.sub(
        r'<section id="search" class="section[^"]*">',
        '<section id="search" class="section active">',
        html,
        count=1,
    )

    status_section = re.search(
        r'\s*<!-- ===== Status ===== -->\s*<section id="status" class="section">.*?</section>',
        html,
        re.S,
    )
    if not status_section:
        raise RuntimeError("status section not found in index.html")
    status_block = status_section.group(0).strip()
    html = html[: status_section.start()] + html[status_section.end() :]
    if "</main>" not in html:
        raise RuntimeError("</main> not found in index.html")
    html = html.replace(
        "</main>", "\n\n        " + status_block + "\n    </main>", 1
    )
    html = html.replace("检查程序更新", "检查封装版更新")
    index_path.write_text(html, encoding="utf-8")

    js = app_js_path.read_text(encoding="utf-8")
    old_default = "if (!hash) hash = '#status';"
    if old_default not in js:
        raise RuntimeError("default section code not found in app.js")
    js = js.replace(old_default, "if (!hash) hash = '#search';", 1)
    js = js.replace(
        "if (hint) hint.textContent = '已是最新版本';",
        "if (hint) hint.textContent = '已是最新封装版';",
        1,
    )
    js = apply_search_ux(js)
    html, js = apply_ios_unsupported_ui(html, js)
    index_path.write_text(html, encoding="utf-8")
    app_js_path.write_text(js, encoding="utf-8")
    print("patched iOS web UI (search as home, status last, unsupported controls hidden)")


def patch_ios_rust_routes(src: pathlib.Path) -> None:
    """Use a public Fanqie search backend and wrapper update checks on iOS."""
    search_path = src / "ui" / "web" / "routes" / "search.rs"
    search_path.write_text(SEARCH_RS_FALLBACK, encoding="utf-8")
    print("patched iOS search route ->", search_path)

    status_path = src / "ui" / "web" / "routes" / "status.rs"
    status_text = status_path.read_text(encoding="utf-8")
    old_status = '"docker_build": cfg!(feature = "docker"),'
    if old_status not in status_text:
        raise RuntimeError("docker_build flag not found in status.rs")
    status_text = status_text.replace(old_status, '"docker_build": false,', 1)
    version = (pathlib.Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    old_version = 'const VERSION: &str = env!("CARGO_PKG_VERSION");'
    if old_version not in status_text:
        raise RuntimeError("VERSION constant not found in status.rs")
    # Status page shows the wrapper project's own version, not the upstream kernel version.
    status_text = status_text.replace(old_version, f'const VERSION: &str = "{version}";', 1)
    status_path.write_text(status_text, encoding="utf-8")
    print(f"patched iOS status route docker_build=false, version={version}")

    update_path = src / "ui" / "web" / "routes" / "app_update.rs"
    update_text = update_path.read_text(encoding="utf-8")
    start_marker = "pub(crate) async fn api_app_update()"
    # The end marker in the file contains a real newline, not escaped characters.
    end_marker = "\n#[derive(serde::Deserialize)]\npub(crate) struct StartUpdate {}"
    start = update_text.index(start_marker)
    end = update_text.index(end_marker, start)
    update_text = update_text[:start] + APP_UPDATE_RS_FALLBACK + update_text[end:]
    update_path.write_text(update_text, encoding="utf-8")
    print("patched iOS app update route")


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
        marker = "/* Tomato Novel Downloader Mobile: mobile layout patch */"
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

    # 6) iOS wrapper UI & backend patches.
    patch_ios_web_ui(src)
    patch_ios_rust_routes(src)

    print("patched upstream source:", root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
