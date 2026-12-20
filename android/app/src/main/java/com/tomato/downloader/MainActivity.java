package com.tomato.downloader;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;

public class MainActivity extends Activity {
    private static final String TAG = "TomatoMain";
    private static final int REQ_NOTIFICATION = 100;

    private WebView webView;
    private View loadingView;
    private ProgressBar progressBar;
    private TextView statusText;
    private Button retryButton;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private boolean webShown = false;
    private String mobileCss = "";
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

        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setDatabaseEnabled(true);
        ws.setLoadWithOverviewMode(true);
        ws.setUseWideViewPort(true);
        ws.setMediaPlaybackRequiresUserGesture(false);
        ws.setAllowFileAccess(false);
        ws.setAllowContentAccess(false);
        ws.setCacheMode(WebSettings.LOAD_DEFAULT);
        ws.setUserAgentString(ws.getUserAgentString() + " TomatoNovelApp/2.5.2");

        CookieManager.getInstance().setAcceptCookie(true);

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onConsoleMessage(android.webkit.ConsoleMessage consoleMessage) {
                Log.d(TAG, "console: " + consoleMessage.message());
                return true;
            }
        });

        webView.setWebViewClient(new WebViewClient() {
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
                injectMobileCss(view, url);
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

    private void injectMobileCss(WebView view, String url) {
        if (mobileCss == null || mobileCss.isEmpty()) {
            return;
        }
        if (url == null || !(url.contains("127.0.0.1") || url.contains("localhost"))) {
            return;
        }
        String js = "(function(){var id='tnm-mobile-css';"
                + "var s=document.getElementById(id);"
                + "if(!s){s=document.createElement('style');s.id=id;"
                + "(document.head||document.documentElement).appendChild(s);}"
                + "s.textContent=" + JSONObject.quote(mobileCss) + ";})();";
        view.evaluateJavascript(js, null);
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
        }, "tomato-server-wait").start();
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
