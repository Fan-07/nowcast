package io.github.fan07.nowcast;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.widget.ProgressBar;
import android.widget.Toast;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * The "Update now" window: when GitHub has a newer Nowcast than this one, says so, downloads it
 * inside the app and hands it to Android's installer. Same key, so it installs over this one and
 * everything saved stays.
 */
final class Updater {
    private static final String LATEST = "https://api.github.com/repos/" + BuildConfig.REPO + "/releases/latest";
    private static final long DAY_MS = 24 * 3600 * 1000;

    private static String waitingApk, waitingVersion; // asked Android's permission to install

    /** Once a day at most, unless asked. Quiet when there is no signal or nothing new. */
    static void check(Activity activity, boolean asked) {
        var prefs = activity.getSharedPreferences("nowcast", 0);
        long now = System.currentTimeMillis();
        if (!asked && now - prefs.getLong("update-checked", 0) < DAY_MS) return;
        prefs.edit().putLong("update-checked", now).apply();
        new Thread(() -> {
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(LATEST).openConnection();
                c.setConnectTimeout(15_000);
                c.setReadTimeout(15_000);
                c.setRequestProperty("Accept", "application/vnd.github+json");
                if (c.getResponseCode() != 200) return;
                JSONObject release = new JSONObject(AlertCheck.read(c.getInputStream()));
                String version = release.getString("tag_name").replaceFirst("^v", "");
                String apk = null;
                JSONArray assets = release.optJSONArray("assets");
                for (int i = 0; assets != null && i < assets.length(); i++) {
                    JSONObject a = assets.getJSONObject(i);
                    if (a.getString("name").endsWith(".apk")) apk = a.getString("browser_download_url");
                }
                if (apk == null || !newer(version, BuildConfig.VERSION_NAME)) return;
                String file = apk;
                activity.runOnUiThread(() -> offer(activity, version, file));
            } catch (Exception ignored) {
                // no signal: next time
            }
        }).start();
    }

    static boolean newer(String a, String b) {
        String[] x = a.split("\\."), y = b.split("\\.");
        for (int i = 0; i < 3; i++) {
            int p = part(x, i), q = part(y, i);
            if (p != q) return p > q;
        }
        return false;
    }

    private static int part(String[] parts, int i) {
        try {
            return i < parts.length ? Integer.parseInt(parts[i].replaceAll("\\D.*", "")) : 0;
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private static void offer(Activity activity, String version, String apk) {
        if (activity.isFinishing()) return;
        new AlertDialog.Builder(activity)
            .setIcon(R.mipmap.ic_launcher)
            .setTitle(activity.getString(R.string.updateTitle, version))
            .setMessage(activity.getString(R.string.updateMessage, BuildConfig.VERSION_NAME))
            .setPositiveButton(R.string.updateNow, (d, w) -> start(activity, version, apk))
            .setNegativeButton(R.string.updateLater, null)
            .show();
    }

    private static void start(Activity activity, String version, String apk) {
        if (Build.VERSION.SDK_INT >= 26 && !activity.getPackageManager().canRequestPackageInstalls()) {
            // once only: Android asks the person to let Nowcast install its own updates
            waitingApk = apk;
            waitingVersion = version;
            Toast.makeText(activity, R.string.updateAllow, Toast.LENGTH_LONG).show();
            activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + activity.getPackageName())));
            return;
        }
        download(activity, version, apk);
    }

    /** Back from the settings screen: carry on if the person allowed it. */
    static void resume(Activity activity) {
        if (waitingApk == null || Build.VERSION.SDK_INT < 26) return;
        String apk = waitingApk, version = waitingVersion;
        waitingApk = null;
        if (activity.getPackageManager().canRequestPackageInstalls()) download(activity, version, apk);
    }

    private static void download(Activity activity, String version, String apk) {
        ProgressBar bar = new ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal);
        bar.setMax(100);
        int pad = Math.round(24 * activity.getResources().getDisplayMetrics().density);
        bar.setPadding(pad, pad / 2, pad, 0);
        AlertDialog dialog = new AlertDialog.Builder(activity)
            .setTitle(activity.getString(R.string.updateDownloading, version))
            .setView(bar)
            .setCancelable(false)
            .show();
        new Thread(() -> {
            File dir = new File(activity.getCacheDir(), "updates");
            File file = new File(dir, "nowcast-" + version + ".apk");
            try {
                dir.mkdirs();
                HttpURLConnection c = (HttpURLConnection) new URL(apk).openConnection();
                c.setConnectTimeout(30_000);
                c.setReadTimeout(30_000);
                long size = c.getContentLengthLong(), done = 0;
                try (InputStream in = c.getInputStream(); FileOutputStream out = new FileOutputStream(file)) {
                    byte[] buffer = new byte[16384];
                    for (int n; (n = in.read(buffer)) > 0; ) {
                        out.write(buffer, 0, n);
                        done += n;
                        if (size > 0) {
                            int percent = (int) (done * 100 / size);
                            activity.runOnUiThread(() -> bar.setProgress(percent));
                        }
                    }
                }
                activity.runOnUiThread(() -> {
                    dialog.dismiss();
                    install(activity, file);
                });
            } catch (Exception e) {
                file.delete();
                activity.runOnUiThread(() -> {
                    dialog.dismiss();
                    Toast.makeText(activity, R.string.updateFailed, Toast.LENGTH_LONG).show();
                });
            }
        }).start();
    }

    private static void install(Activity activity, File file) {
        Uri uri = androidx.core.content.FileProvider.getUriForFile(activity, activity.getPackageName() + ".fileprovider", file);
        Intent intent = new Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        activity.startActivity(intent);
    }
}
