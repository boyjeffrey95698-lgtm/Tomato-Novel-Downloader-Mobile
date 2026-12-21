package com.tomato.downloader;

import android.content.Context;
import android.util.Log;

import java.io.File;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * 管理内置的 Tomato-Novel-Downloader 服务进程（官方 Android 原生二进制）。
 * 二进制以 libTomatoCore.so 的名字放在 jniLibs 中，安装后被解压到 nativeLibraryDir，
 * App 进程可以直接 exec 它。
 */
final class ServerManager {
    private static final String TAG = "TomatoMobileServer";
    static final int PORT = 18423;
    static final String BASE_URL = "http://127.0.0.1:" + PORT + "/";
    private static final String BINARY_NAME = "libTomatoCore.so";

    private static Process process;

    private ServerManager() {
    }

    static synchronized boolean isRunning() {
        Process p = process;
        if (p == null) {
            return false;
        }
        try {
            p.exitValue();
            process = null;
            return false;
        } catch (IllegalThreadStateException alive) {
            return true;
        }
    }

    static synchronized boolean ensureStarted(Context ctx) {
        if (isRunning()) {
            return true;
        }
        if (ping()) {
            // 端口上已经有服务在跑（例如 App 进程被系统重建但子进程仍存活）
            return true;
        }

        File nativeDir = new File(ctx.getApplicationInfo().nativeLibraryDir);
        File exe = new File(nativeDir, BINARY_NAME);
        if (!exe.exists()) {
            Log.e(TAG, "builtin binary missing: " + exe.getAbsolutePath());
            return false;
        }
        if (!exe.canExecute()) {
            //noinspection ResultOfMethodCallIgnored
            exe.setExecutable(true);
        }

        File filesDir = ctx.getFilesDir();
        File dataDir = new File(filesDir, "tomato");
        if (!dataDir.exists() && !dataDir.mkdirs()) {
            Log.w(TAG, "mkdirs failed: " + dataDir.getAbsolutePath());
        }
        File logFile = new File(dataDir, "server-stdout.log");

        try {
            ProcessBuilder pb = new ProcessBuilder(
                    exe.getAbsolutePath(),
                    "--server",
                    "--data-dir",
                    dataDir.getAbsolutePath()
            );
            // 工作目录设为私有 files 目录，默认下载目录（cwd）即落在这里，可写
            pb.directory(filesDir);
            pb.redirectErrorStream(true);
            pb.redirectOutput(ProcessBuilder.Redirect.appendTo(logFile));

            pb.environment().put("CARGO", "1"); // 上游用它识别开发态，从而跳过启动时的 GitHub 自更新检查
            pb.environment().put("TOMATO_WEB_ADDR", "127.0.0.1:" + PORT);
            pb.environment().put("TND_DISABLE_ACCEL", "1");
            pb.environment().put("TMPDIR", ctx.getCacheDir().getAbsolutePath());
            pb.environment().put("HOME", filesDir.getAbsolutePath());

            process = pb.start();
            Log.i(TAG, "server started: " + process);
            return true;
        } catch (Exception e) {
            Log.e(TAG, "failed to start server", e);
            process = null;
            return false;
        }
    }

    /** 探测本地 Web UI 是否已经可以响应。 */
    static boolean ping() {
        HttpURLConnection conn = null;
        try {
            URL url = new URL(BASE_URL);
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(800);
            conn.setReadTimeout(800);
            conn.setInstanceFollowRedirects(false);
            int code = conn.getResponseCode();
            return code > 0;
        } catch (Exception e) {
            return false;
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    static synchronized void stop() {
        Process p = process;
        process = null;
        if (p != null) {
            p.destroy();
            Log.i(TAG, "server stopped");
        }
    }
}