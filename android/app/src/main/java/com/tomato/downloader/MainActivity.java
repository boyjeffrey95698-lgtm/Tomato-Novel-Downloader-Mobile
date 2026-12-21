package com.tomato.downloader;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.JavascriptInterface;
import android.webkit.JsPromptResult;
import android.webkit.JsResult;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;

public class MainActivity extends Activity {
    private static final String TAG = "TomatoMobileMain";
    private static final int REQ_NOTIFICATION = 100;

    private WebView webView;
    private View loadingView;
    private ProgressBar progressBar;
    private TextView statusText;
    private Button retryButton;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private boolean webShown = false;
    private String mobileCss = "";
    private String patchedAppJs = "";
    private int waitGeneration = 0;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.WHITE);

        webView = new WebView(this);
        webView.setLayoutParams(new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        webView.setBackgroundColor(Color.WHITE);
        webView.setVisibility(View.INVISIBLE);
        mobileCss = loadAsset("mobile.css");
        patchedAppJs = loadAsset("app.android.js");

        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setDatabaseEnabled(true);
        ws.setLoadWithOverviewMode(true);
        ws.setUseWideViewPort(true);
        ws.setMediaPlaybackRequiresUserGesture(false);
        ws.setAllowFileAccess(false);
        ws.setAllowContentAccess(false);
        ws.setCacheMode(WebSettings.LOAD_NO_CACHE);
        ws.setUserAgentString(ws.getUserAgentString() + " TomatoNovelApp/" + BuildConfig.VERSION_NAME);

        webView.clearCache(true);
        CookieManager.getInstance().setAcceptCookie(true);
        webView.addJavascriptInterface(new NativeBridge(), "TnmNative");

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onConsoleMessage(android.webkit.ConsoleMessage consoleMessage) {
                Log.d(TAG, "console[" + consoleMessage.messageLevel() + "]: " + consoleMessage.message());
                return true;
            }

            @Override
            public boolean onJsAlert(WebView view, String url, String message, final JsResult result) {
                if (isFinishing() || isDestroyed()) {
                    result.cancel();
                    return true;
                }
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("提示")
                        .setMessage(message == null ? "" : message)
                        .setPositiveButton("确定", (dialog, which) -> result.confirm())
                        .setOnCancelListener(dialog -> result.confirm())
                        .show();
                return true;
            }

            @Override
            public boolean onJsConfirm(WebView view, String url, String message, final JsResult result) {
                if (isFinishing() || isDestroyed()) {
                    result.cancel();
                    return true;
                }
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("请确认")
                        .setMessage(message == null ? "" : message)
                        .setPositiveButton("确定", (dialog, which) -> result.confirm())
                        .setNegativeButton("取消", (dialog, which) -> result.cancel())
                        .setOnCancelListener(dialog -> result.cancel())
                        .show();
                return true;
            }

            @Override
            public boolean onJsPrompt(WebView view, String url, String message, String defaultValue,
                                      final JsPromptResult result) {
                if (isFinishing() || isDestroyed()) {
                    result.cancel();
                    return true;
                }
                final EditText input = new EditText(MainActivity.this);
                input.setInputType(InputType.TYPE_CLASS_TEXT);
                input.setSingleLine(false);
                if (defaultValue != null) {
                    input.setText(defaultValue);
                    input.setSelection(input.getText().length());
                }
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle(message == null || message.isEmpty() ? "输入" : message)
                        .setView(input)
                        .setPositiveButton("确定", (dialog, which) -> result.confirm(input.getText().toString()))
                        .setNegativeButton("取消", (dialog, which) -> result.cancel())
                        .setOnCancelListener(dialog -> result.cancel())
                        .show();
                return true;
            }
        });

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (uri != null) {
                    String host = uri.getHost();
                    String path = uri.getPath();
                    boolean local = "127.0.0.1".equals(host) || "localhost".equals(host);
                    boolean isAppJs = path != null && (path.equals("/assets/app.js") || path.endsWith("/assets/app.js"));
                    if (local && isAppJs && patchedAppJs != null && !patchedAppJs.isEmpty()) {
                        try {
                            Map<String, String> headers = new HashMap<>();
                            headers.put("Cache-Control", "no-cache");
                            headers.put("Content-Type", "application/javascript; charset=utf-8");
                            return new WebResourceResponse(
                                    "application/javascript", "UTF-8", 200, "OK", headers,
                                    new ByteArrayInputStream(patchedAppJs.getBytes(StandardCharsets.UTF_8)));
                        } catch (Exception e) {
                            Log.w(TAG, "serve patched app.js failed, fallback to upstream", e);
                        }
                    }
                    // 安卓封装版不再请求上游 GitHub API 检查更新，避免国内网络超时报错。
                    if (local && "/api/app_update".equals(path)) {
                        String version = BuildConfig.VERSION_NAME;
                        String json = "{\"current\":\"" + version + "\",\"current_tag\":\"v" + version + "\",\""
                                + "\"latest_tag\":\"v" + version + "\",\"latest_name\":\"番茄小说下载器\",\""
                                + "\"latest_body\":\"安卓封装版由 Tomato Novel Downloader Mobile 项目发布，当前版本 v" + version + "，更新请查看项目 GitHub Releases。\",\""
                                + "\"latest_url\":\"https://github.com/boyjeffrey95698-lgtm/Tomato-Novel-Downloader-Mobile/releases/latest\",\""
                                + "\"published_at\":null,\"has_update\":false,\"has_hotfix\":false,\"docker_build\":false}";
                        Map<String, String> headers = new HashMap<>();
                        headers.put("Cache-Control", "no-store");
                        headers.put("Content-Type", "application/json; charset=utf-8");
                        return new WebResourceResponse("application/json", "UTF-8", 200, "OK", headers,
                                new ByteArrayInputStream(json.getBytes(StandardCharsets.UTF_8)));
                    }
                }
                return super.shouldInterceptRequest(view, request);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                String host = uri.getHost();
                if ("127.0.0.1".equals(host) || "localhost".equals(host)) {
                    return false;
                }
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, uri));
                } catch (ActivityNotFoundException ignored) {
                }
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                Log.d(TAG, "page finished: " + url);
                injectMobileEnhancements(view, url);
            }
        });

        webView.setDownloadListener(new DownloadListener() {
            @Override
            public void onDownloadStart(String url, String userAgent, String contentDisposition,
                                        String mimetype, long contentLength) {
                DownloadHelper.start(MainActivity.this, url, userAgent, contentDisposition, mimetype);
            }
        });

        // 加载中遮罩
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);

        progressBar = new ProgressBar(this);
        box.addView(progressBar);

        statusText = new TextView(this);
        statusText.setText("正在启动本地服务…");
        statusText.setTextColor(Color.parseColor("#6B7280"));
        statusText.setTextSize(15f);
        statusText.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams textLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        textLp.topMargin = dp(16);
        box.addView(statusText, textLp);

        retryButton = new Button(this);
        retryButton.setText("重试");
        retryButton.setVisibility(View.GONE);
        retryButton.setOnClickListener(v -> retryStart());
        LinearLayout.LayoutParams btnLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        btnLp.topMargin = dp(12);
        box.addView(retryButton, btnLp);

        FrameLayout.LayoutParams boxLp = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        boxLp.gravity = Gravity.CENTER;
        loadingView = box;

        root.addView(webView);
        root.addView(box, boxLp);

        setContentView(root);

        // 启动前台服务，托管本地服务进程
        Intent svc = new Intent(this, ServerService.class);
        startForegroundService(svc);

        requestNotificationPermissionIfNeeded();
        startServerAndWait();
    }

    private class NativeBridge {
        @JavascriptInterface
        public String deleteLibraryItem(String rootPath, String relPath) {
            try {
                if (rootPath == null || rootPath.trim().isEmpty()) {
                    return deleteErrorJson("根目录为空");
                }
                if (relPath == null || relPath.trim().isEmpty()) {
                    return deleteErrorJson("路径为空");
                }
                File root = new File(rootPath).getCanonicalFile();
                if (!isAllowedRoot(root)) {
                    return deleteErrorJson("拒绝删除应用目录之外的文件");
                }
                File target = new File(root, relPath).getCanonicalFile();
                String rootPrefix = root.getPath().endsWith(File.separator)
                        ? root.getPath() : root.getPath() + File.separator;
                if (target.getPath().equals(root.getPath()) || !target.getPath().startsWith(rootPrefix)) {
                    return deleteErrorJson("路径无效");
                }
                if (!target.exists()) {
                    return deleteErrorJson("文件不存在或已被删除");
                }
                deleteRecursively(target);
                JSONObject out = new JSONObject();
                out.put("ok", true);
                return out.toString();
            } catch (Exception e) {
                return deleteErrorJson(e.getMessage() == null ? "删除失败" : e.getMessage());
            }
        }
    }

    private String deleteErrorJson(String message) {
        try {
            JSONObject out = new JSONObject();
            out.put("ok", false);
            out.put("error", message);
            return out.toString();
        } catch (Exception ignored) {
            return "{\"ok\":false,\"error\":\"删除失败\"}";
        }
    }

    private boolean isAllowedRoot(File root) {
        try {
            File[] allowed = new File[]{
                    getFilesDir(),
                    getCacheDir(),
                    getExternalFilesDir(null),
                    getExternalCacheDir()
            };
            String rootPath = root.getCanonicalPath();
            for (File dir : allowed) {
                if (dir == null) continue;
                String dirPath = dir.getCanonicalPath();
                if (rootPath.equals(dirPath)) return true;
                String prefix = dirPath.endsWith(File.separator) ? dirPath : dirPath + File.separator;
                if (rootPath.startsWith(prefix)) return true;
            }
        } catch (Exception ignored) {
        }
        return false;
    }

    private void deleteRecursively(File file) throws Exception {
        if (file.isDirectory()) {
            File[] children = file.listFiles();
            if (children != null) {
                for (File child : children) {
                    deleteRecursively(child);
                }
            }
        }
        if (!file.delete() && file.exists()) {
            throw new Exception("无法删除：" + file.getName());
        }
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private String loadAsset(String name) {
        try (InputStream in = getAssets().open(name)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
            }
            return out.toString("UTF-8");
        } catch (Exception e) {
            Log.w(TAG, "asset not found: " + name, e);
            return "";
        }
    }

    private void injectMobileEnhancements(WebView view, String url) {
        if (url == null || !(url.contains("127.0.0.1") || url.contains("localhost"))) {
            return;
        }
        StringBuilder js = new StringBuilder();
        js.append("(function(){");
        if (mobileCss != null && !mobileCss.isEmpty()) {
            js.append("var id='tnm-mobile-css';")
                    .append("var s=document.getElementById(id);")
                    .append("if(!s){s=document.createElement('style');s.id=id;")
                    .append("(document.head||document.documentElement).appendChild(s);}")
                    .append("s.textContent=").append(JSONObject.quote(mobileCss)).append(";");
        }
        js.append("document.documentElement.classList.add('tnm-android');");
        // 上游 IID 注册失败时会弹全屏模态框挡住整个页面；安卓端改为只保留页面内的提示卡片。
        js.append("try{window.showIidWarningModal=function(){};}catch(e){}")
                .append("var im=document.getElementById('iidWarningModal');")
                .append("if(im){im.classList.add('hidden');}")
                .append("if(document.body){document.body.style.overflow='';}");
        // 上游的“检查程序更新/执行自更新”检查的是上游仓库，且无法替换 APK 内的二进制；改为封装版说明。
        js.append("var ub=document.getElementById('appUpdateBanner');")
                .append("if(ub){ub.classList.add('hidden');}")
                .append("var ob=document.getElementById('appUpdateCheck');")
                .append("if(ob&&ob.parentNode){")
                .append("var nb=ob.cloneNode(true);")
                .append("nb.textContent='检查封装版更新';")
                .append("nb.disabled=false;")
                .append("ob.parentNode.replaceChild(nb,ob);")
                .append("nb.addEventListener('click',function(e){")
                .append("if(e){e.preventDefault();}")
                .append("var h=document.getElementById('appUpdateHint');")
                .append("if(h){h.textContent='当前为安卓封装版 v" + BuildConfig.VERSION_NAME + "（基于上游 Tomato Novel Downloader v2.5.2）。更新由 Tomato Novel Downloader Mobile 项目的 GitHub Actions 构建发布，请前往项目的 GitHub Releases 页面下载新安装包。';}")
                .append("});}");
        // 上游 index.html 默认 active 在“状态”页；安卓端在页面加载完成后再次强制设为搜索首页，状态移到最后。
        js.append("try{")
                .append("var nav=document.querySelector('.nav');")
                .append("var sl=nav&&nav.querySelector('a[href=\"#status\"]');")
                .append("if(nav&&sl&&sl!==nav.lastElementChild){nav.appendChild(sl);}")
                .append("var main=document.querySelector('main.main-content');")
                .append("var ss=document.getElementById('status');")
                .append("if(main&&ss&&ss!==main.lastElementChild){main.appendChild(ss);}")
                .append("var ls=document.querySelectorAll('.nav a');")
                .append("for(var i=0;i<ls.length;i++){ls[i].classList.toggle('active',ls[i].getAttribute('href')==='#search');}")
                .append("var scs=document.querySelectorAll('.section');")
                .append("for(var j=0;j<scs.length;j++){scs[j].classList.toggle('active',scs[j].id==='search');}")
                .append("if(!window.location.hash||window.location.hash==='#status'){window.location.hash='#search';}")
                .append("}catch(e){}");
        js.append("})();");
        view.evaluateJavascript(js.toString(), null);
    }

    private void requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                    != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, REQ_NOTIFICATION);
            }
        }
    }

    private void startServerAndWait() {
        final int generation = ++waitGeneration;
        webShown = false;
        webView.setVisibility(View.INVISIBLE);
        loadingView.setVisibility(View.VISIBLE);
        progressBar.setVisibility(View.VISIBLE);
        retryButton.setVisibility(View.GONE);
        statusText.setVisibility(View.VISIBLE);
        statusText.setText("正在启动本地服务…");

        new Thread(() -> {
            boolean started = ServerManager.ensureStarted(getApplicationContext());
            if (!started) {
                handler.post(() -> {
                    if (generation == waitGeneration) {
                        showError("无法启动本地服务（内置二进制缺失或没有执行权限）。\n可查看应用日志或重试。");
                    }
                });
                return;
            }
            for (int i = 0; i < 240 && generation == waitGeneration; i++) {
                if (ServerManager.ping()) {
                    handler.post(() -> {
                        if (generation == waitGeneration) {
                            showWeb();
                        }
                    });
                    return;
                }
                try {
                    Thread.sleep(500);
                } catch (InterruptedException e) {
                    return;
                }
            }
            handler.post(() -> {
                if (generation == waitGeneration) {
                    showError("等待本地服务启动超时，请重试。");
                }
            });
        }, "tomato-mobile-server-wait").start();
    }

    private void retryStart() {
        Intent svc = new Intent(this, ServerService.class);
        startForegroundService(svc);
        startServerAndWait();
    }

    private void showWeb() {
        if (webShown || isFinishing() || isDestroyed()) {
            return;
        }
        webShown = true;
        webView.setVisibility(View.VISIBLE);
        loadingView.setVisibility(View.GONE);
        webView.loadUrl(ServerManager.BASE_URL);
    }

    private void showError(String message) {
        statusText.setText(message);
        retryButton.setVisibility(View.VISIBLE);
        progressBar.setVisibility(View.GONE);
    }

    @SuppressLint("GestureBackNavigation")
    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
            return;
        }
        moveTaskToBack(true);
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        if (isFinishing() && webView != null) {
            webView.setWebViewClient(null);
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
