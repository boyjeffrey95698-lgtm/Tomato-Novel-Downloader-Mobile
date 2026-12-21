package com.tomato.downloader;

import android.content.ContentResolver;
import android.content.ContentUris;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Log;
import android.webkit.CookieManager;
import android.webkit.MimeTypeMap;
import android.widget.Toast;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLDecoder;

/**
 * 接管 WebView 里的文件下载（Web UI 的“下载 / 打包下载”链接），
 * 用 App 自己发 HTTP 请求（带上 WebView 的 Cookie），保存到系统“下载/TomatoNovel”。
 */
final class DownloadHelper {
    private static final String TAG = "TomatoMobileDownload";
    private static final String DOWNLOAD_SUBDIR = Environment.DIRECTORY_DOWNLOADS + "/TomatoNovel";

    private DownloadHelper() {
    }

    static void start(Context context, String url, String userAgent, String contentDisposition, String mimetype) {
        if (url == null || url.isEmpty()) {
            return;
        }
        final Context appCtx = context.getApplicationContext();
        Toast.makeText(appCtx, "开始下载…", Toast.LENGTH_SHORT).show();
        new Thread(() -> {
            String fileName = resolveFileName(url, contentDisposition, mimetype);
            String result = fetchAndSave(appCtx, url, userAgent, contentDisposition, fileName, mimetype);
            new Handler(Looper.getMainLooper()).post(
                    () -> Toast.makeText(appCtx, result, Toast.LENGTH_LONG).show());
        }, "tomato-mobile-download").start();
    }

    private static String fetchAndSave(Context ctx, String url, String userAgent, String contentDisposition,
                                       String fileName, String mime) {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
            conn.setConnectTimeout(15000);
            conn.setReadTimeout(120000);
            conn.setInstanceFollowRedirects(true);
            conn.setRequestMethod("GET");
            if (userAgent != null && !userAgent.isEmpty()) {
                conn.setRequestProperty("User-Agent", userAgent);
            }
            String cookie = CookieManager.getInstance().getCookie(url);
            if (cookie != null && !cookie.isEmpty()) {
                conn.setRequestProperty("Cookie", cookie);
            }

            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) {
                return "下载失败：HTTP " + code;
            }

            String contentType = conn.getContentType();
            if (mime == null || mime.isEmpty() || "application/octet-stream".equals(mime)) {
                if (contentType != null && !contentType.isEmpty()) {
                    mime = contentType.split(";")[0].trim();
                }
            }
            if (mime == null || mime.isEmpty() || "application/octet-stream".equals(mime)) {
                mime = guessMime(fileName);
            }

            try (InputStream in = new BufferedInputStream(conn.getInputStream())) {
                if (Build.VERSION.SDK_INT >= 29) {
                    return saveToPublicDownloads(ctx, in, fileName, mime);
                }
                return saveToAppExternal(ctx, in, fileName);
            }
        } catch (Exception e) {
            Log.e(TAG, "download failed: " + url, e);
            return "下载失败：" + e.getMessage();
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    private static String saveToPublicDownloads(Context ctx, InputStream in, String fileName, String mime)
            throws Exception {
        ContentResolver resolver = ctx.getContentResolver();
        removeExistingDownload(resolver, fileName);
        ContentValues values = new ContentValues();
        values.put(MediaStore.Downloads.DISPLAY_NAME, fileName);
        values.put(MediaStore.Downloads.MIME_TYPE, mime);
        values.put(MediaStore.Downloads.RELATIVE_PATH, DOWNLOAD_SUBDIR);
        values.put(MediaStore.Downloads.IS_PENDING, 1);

        Uri uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
        if (uri == null) {
            return "下载失败：无法在下载目录创建文件";
        }
        try (OutputStream out = resolver.openOutputStream(uri)) {
            if (out == null) {
                return "下载失败：无法写入系统下载目录";
            }
            copy(in, out);
        } catch (Exception e) {
            resolver.delete(uri, null, null);
            throw e;
        }
        values.clear();
        values.put(MediaStore.Downloads.IS_PENDING, 0);
        resolver.update(uri, values, null, null);
        return "已保存到 系统下载/TomatoNovel/" + fileName;
    }

    private static void removeExistingDownload(ContentResolver resolver, String fileName) {
        try (Cursor cursor = resolver.query(
                MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                new String[]{MediaStore.Downloads._ID},
                MediaStore.Downloads.DISPLAY_NAME + "=? AND " + MediaStore.Downloads.RELATIVE_PATH + "=?",
                new String[]{fileName, DOWNLOAD_SUBDIR + "/"},
                null)) {
            if (cursor == null) return;
            while (cursor.moveToNext()) {
                long id = cursor.getLong(0);
                Uri existing = ContentUris.withAppendedId(MediaStore.Downloads.EXTERNAL_CONTENT_URI, id);
                try {
                    resolver.delete(existing, null, null);
                } catch (Exception ignored) {
                }
            }
        } catch (Exception e) {
            Log.w(TAG, "cleanup existing download failed: " + fileName, e);
        }
    }

    private static String saveToAppExternal(Context ctx, InputStream in, String fileName) throws Exception {
        File base = ctx.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
        if (base == null) {
            base = new File(ctx.getFilesDir(), "downloads");
        }
        File dir = new File(base, "TomatoNovel");
        if (!dir.exists()) {
            //noinspection ResultOfMethodCallIgnored
            dir.mkdirs();
        }
        File outFile = new File(dir, fileName);
        if (outFile.exists()) {
            //noinspection ResultOfMethodCallIgnored
            outFile.delete();
        }
        try (OutputStream out = new FileOutputStream(outFile)) {
            copy(in, out);
        }
        return "已保存到 " + outFile.getAbsolutePath();
    }

    private static File uniqueFile(File dir, String name) {
        File candidate = new File(dir, name);
        if (!candidate.exists()) {
            return candidate;
        }
        int dot = name.lastIndexOf('.');
        String stem = dot > 0 ? name.substring(0, dot) : name;
        String ext = dot > 0 ? name.substring(dot) : "";
        for (int i = 1; i < 1000; i++) {
            candidate = new File(dir, stem + " (" + i + ")" + ext);
            if (!candidate.exists()) {
                return candidate;
            }
        }
        return new File(dir, System.currentTimeMillis() + "_" + name);
    }

    private static void copy(InputStream in, OutputStream out) throws Exception {
        byte[] buf = new byte[64 * 1024];
        int n;
        while ((n = in.read(buf)) > 0) {
            out.write(buf, 0, n);
        }
        out.flush();
    }

    private static String resolveFileName(String url, String contentDisposition, String mime) {
        String name = null;
        if (contentDisposition != null) {
            name = parseDispositionFilename(contentDisposition);
        }
        if (name == null || name.trim().isEmpty()) {
            try {
                String path = new URL(url).getPath();
                int idx = path.lastIndexOf('/');
                String last = idx >= 0 ? path.substring(idx + 1) : path;
                name = URLDecoder.decode(last.replace("+", "%2B"), "UTF-8");
            } catch (Exception ignored) {
            }
        }
        if (name == null) {
            name = "";
        }
        name = name.replace('/', '_').replace('\\', '_').replace("\u0000", "").trim();
        if (name.isEmpty() || ".".equals(name) || "..".equals(name)) {
            name = "download";
        }
        if (!name.contains(".")) {
            String ext = MimeTypeMap.getSingleton().getExtensionFromMimeType(mime == null ? "" : mime);
            if (ext != null && !ext.isEmpty()) {
                name = name + "." + ext;
            }
        }
        return name;
    }

    private static String parseDispositionFilename(String cd) {
        try {
            int star = cd.toLowerCase().indexOf("filename*=");
            if (star >= 0) {
                String v = cd.substring(star + "filename*=".length());
                int semi = v.indexOf(';');
                if (semi >= 0) {
                    v = v.substring(0, semi);
                }
                v = v.trim();
                if (v.length() > 1 && v.startsWith("\"") && v.endsWith("\"")) {
                    v = v.substring(1, v.length() - 1);
                }
                int qq = v.indexOf("''");
                if (qq >= 0) {
                    v = v.substring(qq + 2);
                }
                return URLDecoder.decode(v.replace("+", "%2B"), "UTF-8");
            }
            int idx = cd.indexOf("filename=");
            if (idx >= 0) {
                String v = cd.substring(idx + "filename=".length());
                int semi = v.indexOf(';');
                if (semi >= 0) {
                    v = v.substring(0, semi);
                }
                v = v.trim();
                if (v.length() > 1 && v.startsWith("\"") && v.endsWith("\"")) {
                    v = v.substring(1, v.length() - 1);
                }
                return URLDecoder.decode(v.replace("+", "%2B"), "UTF-8");
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    private static String guessMime(String fileName) {
        int dot = fileName.lastIndexOf('.');
        if (dot >= 0 && dot + 1 < fileName.length()) {
            String ext = fileName.substring(dot + 1).toLowerCase();
            String mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
            if (mime != null) {
                return mime;
            }
        }
        return "application/octet-stream";
    }
}
