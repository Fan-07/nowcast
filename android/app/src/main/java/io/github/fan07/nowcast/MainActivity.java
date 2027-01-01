package io.github.fan07.nowcast;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.JavascriptInterface;
import android.webkit.ServiceWorkerClient;
import android.webkit.ServiceWorkerController;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/**
 * Nowcast as an app of its own: the whole interface ships inside the APK and opens at once, with
 * no browser. Only the weather itself (anything under /api) comes from the Nowcast server.
 */
public class MainActivity extends Activity {
    private static final int ASK_LOCATION = 1, ASK_NOTIFICATIONS = 2;

    private WebView web;
    private Shell shell;
    private String waitingOrigin;
    private GeolocationPermissions.Callback waitingLocation;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        shell = new Shell(this, BuildConfig.SERVER);
        web = new WebView(this);
        web.setBackgroundColor(Color.TRANSPARENT); // the logo shows through until the page draws
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setGeolocationEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false); // the alert chime
        CookieManager.getInstance().setAcceptCookie(true); // which saved places are this phone's

        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return shell.open(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (shell.isOurs(request.getUrl())) return false;
                openOutside(request.getUrl()); // GitHub, map credits and the like: the browser
                return true;
            }

            @Override
            public void onPageCommitVisible(WebView view, String url) {
                getWindow().setBackgroundDrawable(new ColorDrawable(getColor(R.color.background)));
            }
        });
        ServiceWorkerController.getInstance().setServiceWorkerClient(new ServiceWorkerClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebResourceRequest request) {
                return shell.open(request.getUrl());
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
                if (hasLocation()) {
                    callback.invoke(origin, true, false);
                    return;
                }
                waitingOrigin = origin;
                waitingLocation = callback;
                requestPermissions(new String[] {Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, ASK_LOCATION);
            }
        });
        web.addJavascriptInterface(new Bridge(), "NowcastApp");

        // Newer Android draws apps under the status and navigation bars: keep the page clear of them
        web.setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
            } else {
                v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(), insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            }
            return insets;
        });
        setContentView(web);

        Uri link = getIntent().getData();
        if (saved != null) web.restoreState(saved);
        else web.loadUrl(link != null && shell.isOurs(link) ? link.toString() : shell.home());
        Updater.check(this, false);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        Uri link = intent.getData();
        if (link != null && shell.isOurs(link)) web.loadUrl(link.toString());
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
        Updater.resume(this);
    }

    @Override
    protected void onPause() {
        web.onPause();
        CookieManager.getInstance().flush(); // the background alert check reads it
        super.onPause();
    }

    @SuppressWarnings("deprecation")
    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        if (code == ASK_LOCATION && waitingLocation != null) {
            waitingLocation.invoke(waitingOrigin, hasLocation(), false);
            waitingLocation = null;
        } else if (code == ASK_NOTIFICATIONS) {
            answered();
        }
    }

    private boolean has(String permission) {
        return checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    private boolean hasLocation() {
        return has(Manifest.permission.ACCESS_FINE_LOCATION) || has(Manifest.permission.ACCESS_COARSE_LOCATION);
    }

    private String notificationState() {
        if (Build.VERSION.SDK_INT < 33 || has(Manifest.permission.POST_NOTIFICATIONS)) return "granted";
        boolean canAsk = !Notifier.askedBefore(this) || shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS);
        return canAsk ? "default" : "denied";
    }

    private void answered() {
        web.evaluateJavascript("window.nowcastAllowed && window.nowcastAllowed()", null);
    }

    void openOutside(Uri uri) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri));
        } catch (android.content.ActivityNotFoundException ignored) {
            // nothing on the phone opens it
        }
    }

    /** What the page can ask of the app, as window.NowcastApp. */
    private class Bridge {
        @JavascriptInterface
        public String notificationState() {
            return MainActivity.this.notificationState();
        }

        @JavascriptInterface
        public void askNotifications() {
            runOnUiThread(() -> {
                if (Build.VERSION.SDK_INT >= 33 && !has(Manifest.permission.POST_NOTIFICATIONS)) {
                    Notifier.markAsked(MainActivity.this);
                    requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, ASK_NOTIFICATIONS);
                } else {
                    answered();
                }
            });
        }

        @JavascriptInterface
        public boolean watchAlerts() {
            AlertCheck.schedule(MainActivity.this);
            return true;
        }

        @JavascriptInterface
        public void notify(String title, String body, String tag) {
            Notifier.show(MainActivity.this, title, body, tag);
        }

        @JavascriptInterface
        public String version() {
            return BuildConfig.VERSION_NAME;
        }
    }
}
