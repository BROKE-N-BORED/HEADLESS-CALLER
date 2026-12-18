package com.brokenbored.caller;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.Ringtone;
import android.media.RingtoneManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;

import com.brokenbored.caller.core.AudioIo;
import com.brokenbored.caller.core.CarrierProviders;
import com.brokenbored.caller.core.Destinations;
import com.brokenbored.caller.core.MiniJson;
import com.brokenbored.caller.core.NetHttp;
import com.brokenbored.caller.core.PairingClient;
import com.brokenbored.caller.core.SipAccount;
import com.brokenbored.caller.core.SipEngine;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Keeps the phone registered — to the PC program, to the outside line, or
 *  both — and rings for incoming calls. A foreground service with one quiet
 *  notification; reconnection backs off instead of hammering the battery. */
public final class PhoneService extends Service implements SipEngine.Listener {
    public static final String ACTION_ANSWER = "answer";
    public static final String ACTION_DECLINE = "decline";
    public static PhoneService instance;
    public static Runnable uiCallback;

    public SecureStore store;
    public PairingClient.Paired paired;
    public CarrierProviders.LineConfig line;
    public volatile SipEngine homeEngine, lineEngine;
    public volatile Boolean programOnline;
    public volatile String pcNumber, lastMessage = "";
    private volatile int generation;
    private Ringtone ringtone;
    private final Handler main = new Handler(Looper.getMainLooper());

    public static void start(Context c) {
        Intent i = new Intent(c, PhoneService.class);
        if (Build.VERSION.SDK_INT >= 26) c.startForegroundService(i); else c.startService(i);
    }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public void onCreate() {
        super.onCreate();
        instance = this;
        store = new SecureStore(this);
        channels();
        Notification n = statusNotification("Starting…");
        if (Build.VERSION.SDK_INT >= 34)
            startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        else startForeground(1, n);
        reload();
        Thread poll = new Thread(new Runnable() { public void run() { statusLoop(); } }, "pc-status");
        poll.setDaemon(true); poll.start();
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_ANSWER.equals(intent.getAction())) {
            SipEngine e = activeEngine();
            if (e != null) e.answer();
            Intent open = new Intent(this, MainActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            startActivity(open);
        } else if (intent != null && ACTION_DECLINE.equals(intent.getAction())) {
            SipEngine e = activeEngine();
            if (e != null) e.decline();
        }
        return START_STICKY;
    }

    @Override public void onDestroy() {
        generation++;
        if (homeEngine != null) homeEngine.close();
        if (lineEngine != null) lineEngine.close();
        instance = null;
        super.onDestroy();
    }

    /** Re-read pairing/line from encrypted storage and (re)register. */
    public synchronized void reload() {
        generation++;
        if (homeEngine != null) { homeEngine.close(); homeEngine = null; }
        if (lineEngine != null) { lineEngine.close(); lineEngine = null; }
        paired = PairingClient.Paired.fromMap(store.get("paired"));
        line = CarrierProviders.LineConfig.fromMap(store.get("line"));
        programOnline = null;
        final int gen = generation;
        if (paired != null) supervise(gen, true, paired.account());
        if (line != null && !line.testOnly && line.account != null) supervise(gen, false, line.account);
        updateNotification();
        notifyUi();
    }

    private void supervise(final int gen, final boolean home, final SipAccount account) {
        Thread t = new Thread(new Runnable() {
            public void run() {
                long backoff = 5000;
                while (gen == generation) {
                    SipEngine engine = new SipEngine(home ? "program" : "line", account,
                            PhoneService.this, new SipEngine.AudioFactory() {
                                public AudioIo create() { return new AndroidAudio(PhoneService.this); }
                            });
                    if (home) homeEngine = engine; else lineEngine = engine;
                    try {
                        engine.connect();
                        backoff = 5000;
                        while (gen == generation && engine.registered()) Thread.sleep(10000);
                    } catch (Exception e) {
                        // PC off, wrong WiFi, provider down: wait and try again quietly
                    }
                    engine.close();
                    notifyUi();
                    try { Thread.sleep(backoff); } catch (InterruptedException e) { return; }
                    backoff = Math.min(backoff * 2, 60000);
                }
            }
        }, "supervise-" + (home ? "program" : "line"));
        t.setDaemon(true); t.start();
    }

    private void statusLoop() {
        while (true) {
            try {
                PairingClient.Paired p = paired;
                if (p != null) {
                    try {
                        Map<String, Object> s = PairingClient.status(p);
                        Object online = s.get("program_online");
                        programOnline = online instanceof Boolean ? (Boolean) online : null;
                        pcNumber = MiniJson.str(s, "number");
                    } catch (Exception e) {
                        programOnline = null;
                    }
                    notifyUi();
                }
                Thread.sleep(30000);
            } catch (InterruptedException e) { return; }
        }
    }

    // ------------------------------------------------------------- calling

    public SipEngine activeEngine() {
        if (homeEngine != null && homeEngine.call() != null) return homeEngine;
        if (lineEngine != null && lineEngine.call() != null) return lineEngine;
        return null;
    }

    public boolean programReachable() {
        return homeEngine != null && homeEngine.registered();
    }

    /** Returns null if the call is going out, else a plain reason. */
    public String dial(String target) {
        String cleaned;
        try { cleaned = Destinations.check(target); }
        catch (IllegalArgumentException e) { return e.getMessage(); }
        if (activeEngine() != null) return "Already on a call.";
        boolean ours = Destinations.looksLikeExtension(cleaned)
                || (paired != null && cleaned.equals(paired.programExtension));
        SipEngine engine = ours ? homeEngine : lineEngine;
        if (ours && (engine == null || !engine.registered()))
            return paired == null ? "Pair with your PC first."
                    : "Your PC program isn't reachable on this WiFi right now.";
        if (!ours && (engine == null || !engine.registered()))
            return line == null ? "Get your number first — then outside calls work."
                    : line.testOnly ? "That is a test number. It cannot call anyone."
                    : "Your line isn't connected right now.";
        engine.dial(cleaned);
        notifyUi();
        return null;
    }

    public interface Result { void done(String errorOrNull); }

    /** Queue a program callback. The PC server does not move a live call
     *  (no REFER), and says so; this call only ends here if a future server
     *  reports live_call_transferred=true. */
    public void handoff(final Result result) {
        final SipEngine engine = activeEngine();
        final PairingClient.Paired p = paired;
        if (engine == null || engine.call() == null) { result.done("No call to hand over."); return; }
        if (p == null) { result.done("Pair with your PC first."); return; }
        Thread t = new Thread(new Runnable() {
            public void run() {
                String error = null;
                try {
                    NetHttp.Resp r = PairingClient.handoff(p, engine.call().peer, engine.name());
                    if (!r.ok()) error = r.errorLine();
                    else if (!com.brokenbored.caller.core.MiniJson.bool(r.json, "live_call_transferred"))
                        error = "QUEUED";
                } catch (Exception e) {
                    error = e.getMessage();
                }
                if (error == null) engine.endAfterHandoff();
                final String finalError = error == null ? null
                        : "QUEUED".equals(error)
                            ? "Queued. This call stays yours — the program will call you next."
                            : "The program couldn't be queued. You're still on this call. (" + error + ")";
                main.post(new Runnable() { public void run() { result.done(finalError); notifyUi(); } });
            }
        }, "handoff");
        t.setDaemon(true); t.start();
    }

    /** REFER only means anything on our own PC server; a carrier has never
     *  heard of the program extension, so we never send it there. */
    private String referIfHome(SipEngine engine, PairingClient.Paired p) {
        return engine == homeEngine ? engine.refer(p.programExtension)
                : "the PC control endpoint didn't accept it";
    }

    /** Give the line to the user's own PC so the program uses the same number. */
    public void syncLine(final Result result) {
        final PairingClient.Paired p = paired;
        final CarrierProviders.LineConfig l = line;
        if (p == null || l == null || l.account == null || l.testOnly) { result.done(null); return; }
        Thread t = new Thread(new Runnable() {
            public void run() {
                String error = null;
                try {
                    NetHttp.Resp r = PairingClient.postLine(p, l.provider, l.number, l.account);
                    if (!r.ok()) error = "Number saved on the phone. The PC didn't accept it yet (" + r.errorLine() + ").";
                } catch (Exception e) {
                    error = "Number saved on the phone. The PC wasn't reachable to share it.";
                }
                final String e2 = error;
                main.post(new Runnable() { public void run() { result.done(e2); } });
            }
        }, "line-sync");
        t.setDaemon(true); t.start();
    }

    // --------------------------------------------------------- engine events

    public void registration(SipEngine e, boolean ok, String detail) {
        updateNotification();
        notifyUi();
    }

    public void incoming(SipEngine e, SipEngine.Call c) {
        SipEngine other = e == homeEngine ? lineEngine : homeEngine;
        if (other != null && other.call() != null) { e.decline(); return; }  // one call at a time
        String who = paired != null && c.peer.equals(paired.programExtension)
                ? "Your program" : c.peer;
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        PendingIntent open = PendingIntent.getActivity(this, 2,
                new Intent(this, MainActivity.class)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        PendingIntent answer = PendingIntent.getService(this, 3,
                new Intent(this, PhoneService.class).setAction(ACTION_ANSWER),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        PendingIntent decline = PendingIntent.getService(this, 4,
                new Intent(this, PhoneService.class).setAction(ACTION_DECLINE),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder b = builder("calls")
                .setSmallIcon(android.R.drawable.sym_call_incoming)
                .setContentTitle(who)
                .setContentText("Incoming WiFi call")
                .setCategory(Notification.CATEGORY_CALL)
                .setContentIntent(open)
                .setFullScreenIntent(open, true)
                .setOngoing(true)
                .addAction(new Notification.Action.Builder(android.R.drawable.sym_call_outgoing, "Answer", answer).build())
                .addAction(new Notification.Action.Builder(android.R.drawable.sym_call_missed, "Decline", decline).build());
        if (nm != null) nm.notify(2, b.build());
        try {
            ringtone = RingtoneManager.getRingtone(this,
                    RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE));
            if (ringtone != null) ringtone.play();
        } catch (Exception ignored) {}
        notifyUi();
    }

    public void callChanged(SipEngine e, SipEngine.Call c) {
        stopRinging();
        notifyUi();
    }

    public void callEnded(SipEngine e, SipEngine.Call c) {
        stopRinging();
        lastMessage = c.endReason;
        Map<String, Object> log = store.get("log");
        List<Object> calls = MiniJson.asList(log.get("calls"));
        Map<String, Object> item = new LinkedHashMap<String, Object>();
        item.put("peer", c.peer);
        item.put("incoming", c.incoming);
        item.put("at", c.startedAt);
        item.put("seconds", c.seconds());
        item.put("reason", c.endReason);
        item.put("via", e.name());
        calls.add(0, item);
        while (calls.size() > 200) calls.remove(calls.size() - 1);
        Map<String, Object> out = new LinkedHashMap<String, Object>();
        out.put("calls", new ArrayList<Object>(calls));
        store.put("log", out);
        notifyUi();
    }

    private void stopRinging() {
        if (ringtone != null) { try { ringtone.stop(); } catch (Exception ignored) {} ringtone = null; }
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (nm != null) nm.cancel(2);
    }

    // ----------------------------------------------------------- notification

    private void channels() {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (nm == null) return;
        nm.createNotificationChannel(new NotificationChannel("status", "Phone status",
                NotificationManager.IMPORTANCE_LOW));
        NotificationChannel calls = new NotificationChannel("calls", "Incoming calls",
                NotificationManager.IMPORTANCE_HIGH);
        calls.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        nm.createNotificationChannel(calls);
    }

    private Notification.Builder builder(String channel) {
        return Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, channel) : new Notification.Builder(this);
    }

    private Notification statusNotification(String text) {
        PendingIntent open = PendingIntent.getActivity(this, 1,
                new Intent(this, MainActivity.class),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        return builder("status")
                .setSmallIcon(android.R.drawable.sym_call_outgoing)
                .setContentTitle("HEADLESS-CALLER")
                .setContentText(text)
                .setContentIntent(open)
                .setOngoing(true)
                .build();
    }

    private void updateNotification() {
        List<String> parts = new ArrayList<String>();
        if (paired != null) parts.add(programReachable() ? "Program connected" : "Program not reachable");
        if (line != null && !line.testOnly)
            parts.add(lineEngine != null && lineEngine.registered() ? "Line connected" : "Line connecting");
        String text = parts.isEmpty() ? "Pair with your PC or get your number"
                : android.text.TextUtils.join(" · ", parts);
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (nm != null) nm.notify(1, statusNotification(text));
    }

    private void notifyUi() {
        main.post(new Runnable() {
            public void run() { if (uiCallback != null) uiCallback.run(); }
        });
    }
}
