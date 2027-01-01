package io.github.fan07.nowcast;

import android.content.Context;
import android.net.Uri;
import android.webkit.WebResourceResponse;
import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;

/**
 * Answers for the page's own files from inside the APK, under the server's own address so the
 * page, its cookie and its live updates all stay on one site. Anything not packed in the app
 * (the weather, under /api) is left to the network.
 */
final class Shell {
    private static final Map<String, String> TYPES = new HashMap<>();

    static {
        TYPES.put("html", "text/html");
        TYPES.put("js", "text/javascript");
        TYPES.put("mjs", "text/javascript");
        TYPES.put("css", "text/css");
        TYPES.put("json", "application/json");
        TYPES.put("svg", "image/svg+xml");
        TYPES.put("png", "image/png");
        TYPES.put("ico", "image/x-icon");
        TYPES.put("woff2", "font/woff2");
        TYPES.put("txt", "text/plain");
    }

    private final Context context;
    private final Uri server;

    Shell(Context context, String server) {
        this.context = context.getApplicationContext();
        this.server = Uri.parse(server);
    }

    /** The first page. ?app= tells the page which app and version it is in. */
    String home() {
        return server.buildUpon().path("/").appendQueryParameter("app", "android-" + BuildConfig.VERSION_NAME).build().toString();
    }

    boolean isOurs(Uri uri) {
        return "https".equals(uri.getScheme()) && server.getHost().equals(uri.getHost());
    }

    WebResourceResponse open(Uri uri) {
        if (!isOurs(uri)) return null;
        String path = uri.getPath() == null || uri.getPath().equals("/") ? "/index.html" : uri.getPath();
        if (path.startsWith("/api/") || path.startsWith("/.well-known/") || path.contains("..")) return null;
        InputStream file;
        try {
            file = context.getAssets().open("web" + path);
        } catch (IOException notPacked) {
            return null;
        }
        String type = TYPES.getOrDefault(path.substring(path.lastIndexOf('.') + 1), "application/octet-stream");
        Map<String, String> headers = new HashMap<>();
        headers.put("Cache-Control", "no-cache");
        String charset = type.startsWith("text/") || type.endsWith("json") ? "utf-8" : null;
        return new WebResourceResponse(type, charset, 200, "OK", headers, file);
    }
}
