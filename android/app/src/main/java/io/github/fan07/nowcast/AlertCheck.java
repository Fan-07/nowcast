package io.github.fan07.nowcast;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.SharedPreferences;
import android.webkit.CookieManager;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.HashSet;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * With the app closed, asks the server every 15 minutes or so (as often as Android allows) for
 * this phone's open alerts, and shows the ones it has not shown yet.
 */
public class AlertCheck extends JobService {
    private static final int JOB = 1;
    private static final long EVERY_MS = 15 * 60 * 1000;

    static void schedule(Context context) {
        JobScheduler jobs = context.getSystemService(JobScheduler.class);
        if (jobs == null || jobs.getPendingJob(JOB) != null) return;
        jobs.schedule(new JobInfo.Builder(JOB, new ComponentName(context, AlertCheck.class))
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setPeriodic(EVERY_MS)
            .setPersisted(true) // carries on after the phone restarts
            .build());
    }

    @Override
    public boolean onStartJob(JobParameters params) {
        new Thread(() -> {
            try {
                check(this);
            } catch (Exception ignored) {
                // no signal, or the server is waking up: next time
            }
            jobFinished(params, false);
        }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return true;
    }

    private static void check(Context context) throws Exception {
        String address = BuildConfig.SERVER + "/api/alerts";
        String cookie = CookieManager.getInstance().getCookie(address);
        if (cookie == null) return; // nothing saved yet, so nothing to be alerted about
        HttpURLConnection c = (HttpURLConnection) new URL(address).openConnection();
        c.setConnectTimeout(60_000); // the free server can take most of a minute to wake
        c.setReadTimeout(60_000);
        c.setRequestProperty("Cookie", cookie);
        if (c.getResponseCode() != 200) return;
        JSONArray alerts = new JSONArray(read(c.getInputStream()));
        SharedPreferences prefs = context.getSharedPreferences("nowcast", 0);
        Set<String> shown = new HashSet<>(prefs.getStringSet("shown", new HashSet<>()));
        Set<String> open = new HashSet<>();
        for (int i = 0; i < alerts.length(); i++) {
            JSONObject a = alerts.getJSONObject(i);
            String tag = a.getString("tag");
            open.add(tag);
            if (!shown.contains(tag)) Notifier.show(context, a.getString("title"), a.optString("body"), tag);
        }
        prefs.edit().putStringSet("shown", open).apply(); // only the open ones need remembering
    }

    static String read(InputStream in) throws Exception {
        try (in) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
            return out.toString("UTF-8");
        }
    }
}
