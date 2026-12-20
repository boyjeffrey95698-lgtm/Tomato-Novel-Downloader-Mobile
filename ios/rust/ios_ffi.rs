//! iOS FFI entry: start the embedded Web UI server in a background thread.
//!
//! This file is copied into the upstream Tomato-Novel-Downloader crate by
//! `scripts/prepare_ios_rust.py`. It is only compiled for iOS targets.

use std::ffi::CStr;
use std::os::raw::c_char;

/// Starts the Web UI server (`--server`) in a background thread.
///
/// `data_dir` is a NUL-terminated UTF-8 path to a writable directory inside the
/// app sandbox (the Documents folder). The process working directory is moved
/// there, so default downloads and `config.yml` land in the sandbox and are
/// visible in the Files app (`UIFileSharingEnabled`).
///
/// Returns:
///   0  server thread spawned
///  -1  null pointer
///  -2  invalid UTF-8
///  -3  empty path
///  -4  thread spawn failed
#[unsafe(no_mangle)]
pub extern "C" fn tomato_ios_start(data_dir: *const c_char) -> i32 {
    if data_dir.is_null() {
        return -1;
    }
    let Ok(dir_str) = (unsafe { CStr::from_ptr(data_dir) }).to_str() else {
        return -2;
    };
    let dir = dir_str.trim().to_string();
    if dir.is_empty() {
        return -3;
    }

    let _ = std::fs::create_dir_all(&dir);
    let _ = std::env::set_current_dir(&dir);

    // SAFETY: called once when the app starts, before the server thread is spawned.
    unsafe {
        // Upstream treats a present `CARGO` env var as "dev run" and skips the
        // startup GitHub self-update check (which is useless inside the sandbox).
        std::env::set_var("CARGO", "1");
        // Bind to loopback only; the WKWebView loads this fixed address.
        std::env::set_var("TOMATO_WEB_ADDR", "127.0.0.1:18423");
        std::env::set_var("TND_DISABLE_ACCEL", "1");
    }

    let args = vec![
        "tomato-novel-downloader".to_string(),
        "--server".to_string(),
        "--data-dir".to_string(),
        dir,
    ];

    let spawned = std::thread::Builder::new()
        .name("tomato-web-server".to_string())
        .spawn(move || {
            if let Err(err) = crate::cli_main_from(args) {
                eprintln!("[tomato-ios] web server exited with error: {err:#}");
            }
        });

    match spawned {
        Ok(_) => 0,
        Err(_) => -4,
    }
}

/// Optional helper: returns 1 if the iOS entry is compiled in (sanity check).
#[unsafe(no_mangle)]
pub extern "C" fn tomato_ios_abi_version() -> i32 {
    1
}
