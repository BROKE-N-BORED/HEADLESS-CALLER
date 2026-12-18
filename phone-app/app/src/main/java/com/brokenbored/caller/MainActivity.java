package com.brokenbored.caller;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.brokenbored.caller.core.CarrierProviders;
import com.brokenbored.caller.core.MiniJson;
import com.brokenbored.caller.core.PairingClient;
import com.brokenbored.caller.core.SipEngine;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** One plain first screen: your number, the program, call. Everything
 *  technical — SIP logins, ports, transports — is set by the app and never
 *  asked about. No choice is pre-selected where the choice is the user's. */
public final class MainActivity extends Activity {
    private static final int HOME = 0, PAIR = 1, NUMBER = 2, EXISTING = 3,
            SIGNALWIRE = 4, LOG = 5, CALL = 6;
    private Ui ui;
    private int screen = HOME;
    private String dialText = "";
    private boolean callKeypad;
    private PairingClient.Pc foundPc;
    private TextView timerView;
    private final Handler main = new Handler(Looper.getMainLooper());

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        ui = new Ui(this);
        PhoneService.start(this);
        List<String> wanted = new ArrayList<String>();
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED)
            wanted.add(Manifest.permission.RECORD_AUDIO);
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            wanted.add(Manifest.permission.POST_NOTIFICATIONS);
        if (!wanted.isEmpty()) requestPermissions(wanted.toArray(new String[0]), 1);
        render();
    }

    @Override protected void onResume() {
        super.onResume();
        PhoneService.start(this);
        PhoneService.uiCallback = new Runnable() { public void run() { refresh(); } };
        refresh();
    }

    @Override protected void onPause() {
        PhoneService.uiCallback = null;
        super.onPause();
    }

    @Override public void onBackPressed() {
        if (screen != HOME && service() != null && service().activeEngine() == null) {
            screen = HOME;
            render();
        } else super.onBackPressed();
    }

    private PhoneService service() { return PhoneService.instance; }

    private void refresh() {
        PhoneService s = service();
        if (s != null && s.activeEngine() != null) { screen = CALL; render(); }
        else if (screen == CALL || screen == HOME) { screen = HOME; render(); }
        // forms are left alone: a status poll must never wipe typed text
    }

    private void render() {
        FrameLayout[] root = new FrameLayout[1];
        LinearLayout col = ui.screen(root);
        PhoneService s = service();
        if (s == null) {
            ui.text(col, "Starting…", 18, Ui.MUTED, true);
            setContentView(root[0]);
            main.postDelayed(new Runnable() { public void run() { refresh(); } }, 400);
            return;
        }
        switch (screen) {
            case PAIR: pairScreen(col, s); break;
            case NUMBER: numberScreen(col, s); break;
            case EXISTING: existingScreen(col, s); break;
            case SIGNALWIRE: signalWireScreen(col, s); break;
            case LOG: logScreen(col, s); break;
            case CALL: callScreen(col, s); break;
            default: homeScreen(col, s);
        }
        setContentView(root[0]);
    }

    private void go(int next) { screen = next; render(); }
    private void toast(final String s) {
        main.post(new Runnable() {
            public void run() { if (s != null && s.length() > 0) Toast.makeText(MainActivity.this, s, Toast.LENGTH_LONG).show(); }
        });
    }
    private void background(Runnable r) { Thread t = new Thread(r); t.setDaemon(true); t.start(); }

    private void title(LinearLayout col, String label, String heading) {
        ui.label(col, label);
        TextView h = ui.text(col, heading, 30, Ui.TEXT, true);
        ui.space(h, 0, 18);
    }

    private void back(LinearLayout col) {
        ui.button(col, "Back", 3, new View.OnClickListener() {
            public void onClick(View v) { go(HOME); }
        });
    }

    // ---------------------------------------------------------------- home

    private void homeScreen(LinearLayout col, final PhoneService s) {
        title(col, "HEADLESS-CALLER", "Your phone");

        LinearLayout number = ui.card(col);
        ui.label(number, "YOUR NUMBER");
        if (s.line != null) {
            ui.text(number, s.line.number != null && s.line.number.length() > 0
                    ? s.line.number : "SIP login set", 28, Ui.TEXT, true);
            if (s.line.testOnly)
                ui.text(number, "Test number only — it cannot call anyone.", 14, Ui.GOLD, false);
            else
                ui.text(number, s.lineEngine != null && s.lineEngine.registered()
                        ? "Line connected." : "Line connecting…", 14, Ui.MUTED, false);
        } else if (s.pcNumber != null) {
            ui.text(number, s.pcNumber, 28, Ui.TEXT, true);
            ui.text(number, "On your PC program.", 14, Ui.MUTED, false);
        } else {
            ui.text(number, "No number yet", 24, Ui.TEXT, true);
            ui.text(number, "Calls to your program work without one. A number is for everyone else.",
                    14, Ui.MUTED, false);
            ui.button(number, "Get my number", 1, new View.OnClickListener() {
                public void onClick(View v) { go(NUMBER); }
            });
        }

        LinearLayout program = ui.card(col);
        ui.label(program, "YOUR PROGRAM");
        LinearLayout statusRow = ui.row(program);
        boolean reachable = s.programReachable();
        ui.dot(statusRow, s.paired == null ? Color.argb(140, 242, 238, 231)
                : reachable ? Ui.TEAL : Ui.RED);
        TextView status = new TextView(this);
        status.setText(s.paired == null ? "Not paired with your PC yet"
                : reachable ? (Boolean.FALSE.equals(s.programOnline)
                        ? "PC connected, program not running" : "Program online")
                : "PC not reachable on this WiFi");
        status.setTextSize(17);
        status.setTextColor(Ui.TEXT);
        statusRow.addView(status);
        if (s.paired == null) {
            ui.button(program, "Pair with my PC", 1, new View.OnClickListener() {
                public void onClick(View v) { go(PAIR); }
            });
        } else {
            ui.button(program, "Call program", 1, new View.OnClickListener() {
                public void onClick(View v) { toast(s.dial(s.paired.programExtension)); refresh(); }
            });
        }

        LinearLayout dial = ui.card(col);
        final TextView display = ui.text(dial, dialText.length() == 0 ? "Enter a number" : dialText,
                26, dialText.length() == 0 ? Ui.MUTED : Ui.TEXT, true);
        display.setGravity(Gravity.CENTER);
        ui.space(display, 2, 10);
        keypad(dial, new Key() {
            public void pressed(char c) {
                if (dialText.length() < 20) dialText += c;
                display.setText(dialText);
                display.setTextColor(Ui.TEXT);
            }
        });
        LinearLayout actions = ui.row(dial);
        Button erase = ui.button(actions, "Delete", 0, new View.OnClickListener() {
            public void onClick(View v) {
                if (dialText.length() > 0) dialText = dialText.substring(0, dialText.length() - 1);
                display.setText(dialText.length() == 0 ? "Enter a number" : dialText);
                display.setTextColor(dialText.length() == 0 ? Ui.MUTED : Ui.TEXT);
            }
        });
        Button call = ui.button(actions, "Call", 1, new View.OnClickListener() {
            public void onClick(View v) {
                String error = s.dial(dialText);
                if (error != null) toast(error); else refresh();
            }
        });
        share(erase, 1); share(call, 2);

        LinearLayout links = ui.row(col);
        share(ui.button(links, "Calls", 0, new View.OnClickListener() {
            public void onClick(View v) { go(LOG); }
        }), 1);
        share(ui.button(links, "Number", 0, new View.OnClickListener() {
            public void onClick(View v) { go(NUMBER); }
        }), 1);
        share(ui.button(links, "PC", 0, new View.OnClickListener() {
            public void onClick(View v) { go(PAIR); }
        }), 1);

        TextView note = ui.text(col,
                "WiFi calling. This is not a 911 replacement — emergency numbers don't work here.\n"
                + "When your program calls for you, it always says it is an AI and that the call is recorded.",
                12.5f, Ui.MUTED, false);
        ui.space(note, 18, 0);
    }

    private void share(View v, int weight) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, weight);
        p.topMargin = ui.dp(10);
        p.leftMargin = ui.dp(4); p.rightMargin = ui.dp(4);
        v.setLayoutParams(p);
    }

    private interface Key { void pressed(char c); }

    private void keypad(LinearLayout parent, final Key key) {
        String[] rows = {"123", "456", "789", "*0#"};
        for (String row : rows) {
            LinearLayout r = ui.row(parent);
            for (int i = 0; i < row.length(); i++) {
                final char c = row.charAt(i);
                Button b = ui.button(r, c == '0' ? "0  +" : String.valueOf(c), 0,
                        new View.OnClickListener() {
                            public void onClick(View v) { key.pressed(c); }
                        });
                b.setTextSize(20);
                if (c == '0') b.setOnLongClickListener(new View.OnLongClickListener() {
                    public boolean onLongClick(View v) { key.pressed('+'); return true; }
                });
                share(b, 1);
            }
        }
    }

    // ---------------------------------------------------------------- call

    private void callScreen(LinearLayout col, final PhoneService s) {
        final SipEngine engine = s.activeEngine();
        if (engine == null || engine.call() == null) { screen = HOME; homeScreen(col, s); return; }
        final SipEngine.Call call = engine.call();
        boolean isProgram = s.paired != null && call.peer.equals(s.paired.programExtension);
        title(col, call.incoming ? "INCOMING CALL" : "CALL", isProgram ? "Your program" : call.peer);

        LinearLayout card = ui.card(col);
        String state;
        switch (call.state) {
            case INCOMING: state = "Ringing…"; break;
            case DIALING: state = "Calling…"; break;
            case RINGING: state = "Ringing on their side…"; break;
            case CONNECTED: state = "Connected"; break;
            default: state = call.endReason;
        }
        timerView = ui.text(card, state, 18, Ui.MUTED, false);
        timerView.setGravity(Gravity.CENTER);
        if (call.state == SipEngine.State.CONNECTED) tickTimer(call);

        if (call.state == SipEngine.State.INCOMING) {
            ui.button(card, "Answer", 1, new View.OnClickListener() {
                public void onClick(View v) { engine.answer(); }
            });
            ui.button(card, "Decline", 2, new View.OnClickListener() {
                public void onClick(View v) { engine.decline(); }
            });
            return;
        }

        LinearLayout toggles = ui.row(card);
        share(ui.button(toggles, AndroidAudio.muted ? "Unmute" : "Mute", 0, new View.OnClickListener() {
            public void onClick(View v) { AndroidAudio.muted = !AndroidAudio.muted; render(); }
        }), 1);
        share(ui.button(toggles, AndroidAudio.speakerOn(this) ? "Earpiece" : "Speaker", 0,
                new View.OnClickListener() {
                    public void onClick(View v) {
                        AndroidAudio.setSpeaker(MainActivity.this, !AndroidAudio.speakerOn(MainActivity.this));
                        render();
                    }
                }), 1);
        share(ui.button(toggles, "Keypad", 0, new View.OnClickListener() {
            public void onClick(View v) { callKeypad = !callKeypad; render(); }
        }), 1);

        if (callKeypad) keypad(card, new Key() {
            public void pressed(char c) { if (c != '+') engine.dtmf(c); }
        });

        if (call.state == SipEngine.State.CONNECTED && s.paired != null && !isProgram) {
            ui.button(card, "Ask program to call me", 0, new View.OnClickListener() {
                public void onClick(View v) {
                    toast("Asking your program to call you…");
                    s.handoff(new PhoneService.Result() {
                        public void done(String error) { toast(error == null ? "Your program has it." : error); }
                    });
                }
            });
        }
        ui.button(card, "Hang up", 2, new View.OnClickListener() {
            public void onClick(View v) { callKeypad = false; engine.hangup(); }
        });
    }

    private void tickTimer(final SipEngine.Call call) {
        final TextView view = timerView;
        main.postDelayed(new Runnable() {
            public void run() {
                if (timerView != view || call.state != SipEngine.State.CONNECTED) return;
                long sec = call.seconds();
                view.setText(String.format(Locale.US, "Connected  %d:%02d", sec / 60, sec % 60));
                tickTimer(call);
            }
        }, 500);
    }

    // ---------------------------------------------------------------- pair

    private void pairScreen(LinearLayout col, final PhoneService s) {
        title(col, "YOUR PC", s.paired == null ? "Pair with my PC" : "Paired");
        LinearLayout card = ui.card(col);
        if (s.paired != null) {
            ui.text(card, s.programReachable() ? "Connected to your PC program."
                    : "Paired, but the PC isn't reachable on this WiFi right now.", 16, Ui.TEXT, false);
            ui.text(card, "This phone is “" + s.paired.extension + "”; the program is “"
                    + s.paired.programExtension + "”.", 14, Ui.MUTED, false);
            ui.button(card, "Call program", 1, new View.OnClickListener() {
                public void onClick(View v) { toast(s.dial(s.paired.programExtension)); refresh(); }
            });
            ui.button(card, "Unpair this phone", 3, new View.OnClickListener() {
                public void onClick(View v) {
                    s.store.put("paired", null);
                    foundPc = null;
                    s.reload();
                    render();
                }
            });
            back(col);
            return;
        }

        ui.text(card, "Open the program on your PC, on this same WiFi. It shows a 6-digit code.",
                15, Ui.MUTED, false);
        final TextView found = ui.text(card, foundPc == null ? "" : "Found your PC at " + foundPc.host + ".",
                15, Ui.TEAL, false);
        ui.button(card, "Find my PC", 0, new View.OnClickListener() {
            public void onClick(View v) {
                found.setText("Looking on this WiFi…");
                background(new Runnable() {
                    public void run() {
                        final PairingClient.Pc pc = PairingClient.discover();
                        main.post(new Runnable() {
                            public void run() {
                                foundPc = pc;
                                found.setText(pc == null
                                        ? "No PC answered. Make sure the program is open on this WiFi, or paste its pairing text below."
                                        : "Found your PC at " + pc.host + ".");
                            }
                        });
                    }
                });
            }
        });
        final EditText code = ui.field(card, "6-digit code from the PC", false, true);
        if (foundPc != null && foundPc.code != null) code.setText(foundPc.code);
        ui.button(card, "Pair", 1, new View.OnClickListener() {
            public void onClick(View v) {
                if (foundPc == null) { toast("Tap “Find my PC” first, or paste the pairing text."); return; }
                final String entered = code.getText().toString().trim();
                if (entered.length() != 6) { toast("The code on the PC is 6 digits."); return; }
                background(new Runnable() {
                    public void run() {
                        try {
                            PairingClient.Paired paired = PairingClient.pair(foundPc, entered, Build.MODEL);
                            s.store.put("paired", paired.toMap());
                            main.post(new Runnable() {
                                public void run() {
                                    s.reload();
                                    s.syncLine(new PhoneService.Result() {
                                        public void done(String error) { toast(error); }
                                    });
                                    toast("Paired. Your program is one tap away.");
                                    go(HOME);
                                }
                            });
                        } catch (final Exception e) {
                            toast(e.getMessage());
                        }
                    }
                });
            }
        });

        LinearLayout paste = ui.card(col);
        ui.label(paste, "OR PASTE IT");
        final EditText text = ui.field(paste, "Paste the pairing text from the PC", false, false);
        ui.button(paste, "Use this text", 0, new View.OnClickListener() {
            public void onClick(View v) {
                try {
                    foundPc = PairingClient.parsePayload(text.getText().toString());
                    render();
                } catch (Exception e) {
                    toast("That doesn't look like the pairing text.");
                }
            }
        });
        back(col);
    }

    // -------------------------------------------------------------- number

    private void numberScreen(LinearLayout col, final PhoneService s) {
        title(col, "YOUR NUMBER", "Get my number");
        if (s.line != null) {
            LinearLayout current = ui.card(col);
            ui.label(current, "NOW");
            ui.text(current, s.line.number, 24, Ui.TEXT, true);
            ui.text(current, (s.line.testOnly ? "Test mode. " : "") + s.line.note, 13.5f, Ui.MUTED, false);
            ui.button(current, "Remove from this phone", 3, new View.OnClickListener() {
                public void onClick(View v) {
                    s.store.put("line", null);
                    s.reload();
                    toast("Removed here. This does not cancel anything at a provider.");
                    render();
                }
            });
        }
        LinearLayout card = ui.card(col);
        ui.text(card, "Your program is always free and always yours. A number is only for "
                + "calling ordinary phones, and that part needs a provider. Pick the route that fits — "
                + "nothing is picked for you.", 15, Ui.MUTED, false);
        ui.button(card, "I already have a number or SIP login", 0, new View.OnClickListener() {
            public void onClick(View v) { go(EXISTING); }
        });
        ui.text(card, "Any standard SIP provider. Enter it once; the app sets itself up.",
                13, Ui.MUTED, false);
        ui.button(card, "Get a cheap SignalWire number", 0, new View.OnClickListener() {
            public void onClick(View v) { go(SIGNALWIRE); }
        });
        ui.text(card, "You see the price and confirm before anything is bought.", 13, Ui.MUTED, false);
        ui.button(card, "Test mode — fake number, just to try the screens", 3, new View.OnClickListener() {
            public void onClick(View v) {
                final CarrierProviders.MockProvider mock = new CarrierProviders.MockProvider();
                final CarrierProviders.NumberOffer offer = mock.search(null).get(0);
                confirm("Test number", offer.e164 + "\n\n" + offer.priceText
                                + ". It cannot call anyone.", "Use test number",
                        new Runnable() {
                            public void run() { saveLine(s, mock.purchaseAndConfigure(offer, true)); }
                        });
            }
        });
        back(col);
    }

    private void confirm(String heading, String message, String yes, final Runnable action) {
        new AlertDialog.Builder(this)
                .setTitle(heading)
                .setMessage(message)
                .setPositiveButton(yes, new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) { action.run(); }
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private void saveLine(final PhoneService s, CarrierProviders.LineConfig line) {
        s.store.put("line", line.toMap());
        s.reload();
        s.syncLine(new PhoneService.Result() {
            public void done(String error) {
                toast(error == null ? "Your number is set." : error);
            }
        });
        go(HOME);
    }

    private void existingScreen(LinearLayout col, final PhoneService s) {
        title(col, "YOUR NUMBER", "A login you already have");
        LinearLayout card = ui.card(col);
        ui.text(card, "From your provider's page. Stored encrypted on this phone, and shared "
                + "only with your own PC if it is paired.", 14, Ui.MUTED, false);
        final EditText server = ui.field(card, "SIP server (like sip.example.com)", false, false);
        final EditText user = ui.field(card, "Username", false, false);
        final EditText password = ui.field(card, "Password", true, false);
        final EditText number = ui.field(card, "Your number (+1…)", false, false);
        final CheckBox tcp = new CheckBox(this);
        tcp.setText("My provider told me to use TCP");
        tcp.setTextColor(Ui.MUTED);
        card.addView(tcp, ui.wrap());
        ui.button(card, "Set it up", 1, new View.OnClickListener() {
            public void onClick(View v) {
                try {
                    saveLine(s, CarrierProviders.ExistingSipProvider.configure(
                            server.getText().toString(), user.getText().toString(),
                            password.getText().toString(), number.getText().toString(), tcp.isChecked()));
                } catch (IllegalArgumentException e) {
                    toast(e.getMessage());
                }
            }
        });
        back(col);
    }

    private void signalWireScreen(final LinearLayout col, final PhoneService s) {
        title(col, "YOUR NUMBER", "SignalWire");
        final Map<String, Object> saved = s.store.get("signalwire");
        LinearLayout card = ui.card(col);
        ui.text(card, "From your SignalWire space. Kept encrypted on this phone only. "
                + "Nothing is bought until you pick a number and confirm its price.", 14, Ui.MUTED, false);
        final EditText space = ui.field(card, "Space (like myspace)", false, false);
        final EditText project = ui.field(card, "Project ID", false, false);
        final EditText token = ui.field(card, "API token", true, false);
        final EditText sipOverride = ui.field(card, "SIP server — only if SignalWire shows a different one", false, false);
        final EditText area = ui.field(card, "Area code you want", false, true);
        if (MiniJson.str(saved, "space") != null) space.setText(MiniJson.str(saved, "space"));
        if (MiniJson.str(saved, "project") != null) project.setText(MiniJson.str(saved, "project"));
        if (MiniJson.str(saved, "token") != null) token.setText(MiniJson.str(saved, "token"));

        final LinearLayout results = new LinearLayout(this);
        results.setOrientation(LinearLayout.VERTICAL);

        final CarrierProviders.PendingStore pending = new CarrierProviders.PendingStore() {
            public Map<String, Object> load() { return s.store.get("signalwire-pending"); }
            public void save(Map<String, Object> p) { s.store.put("signalwire-pending", p); }
        };

        ui.button(card, "Show me numbers", 1, new View.OnClickListener() {
            public void onClick(View v) {
                final CarrierProviders.SignalWireProvider provider = signalWire(s, space, project, token, sipOverride, pending);
                if (provider == null) return;
                final String areaCode = area.getText().toString().trim();
                results.removeAllViews();
                ui.text(results, "Looking…", 15, Ui.MUTED, false);
                background(new Runnable() {
                    public void run() {
                        try {
                            final List<CarrierProviders.NumberOffer> offers = provider.search(areaCode);
                            main.post(new Runnable() {
                                public void run() { showOffers(s, results, provider, offers); }
                            });
                        } catch (final Exception e) {
                            main.post(new Runnable() {
                                public void run() {
                                    results.removeAllViews();
                                    ui.text(results, e.getMessage(), 15, Ui.RED, false);
                                }
                            });
                        }
                    }
                });
            }
        });

        String pendingNumber = MiniJson.str(pending.load(), "number");
        if (pendingNumber != null) {
            LinearLayout resume = ui.card(col);
            ui.label(resume, "ALREADY BOUGHT");
            ui.text(resume, pendingNumber + " is yours and waiting to be set up. "
                    + "Finishing will not buy another number.", 15, Ui.TEXT, false);
            ui.button(resume, "Finish setting it up", 1, new View.OnClickListener() {
                public void onClick(View v) {
                    final CarrierProviders.SignalWireProvider provider =
                            signalWire(s, space, project, token, sipOverride, pending);
                    if (provider == null) return;
                    provision(s, provider, new CarrierProviders.NumberOffer(
                            provider.pendingNumber(), "", ""));
                }
            });
        }
        col.addView(results, ui.wrap());
        back(col);
    }

    private CarrierProviders.SignalWireProvider signalWire(PhoneService s, EditText space,
            EditText project, EditText token, EditText override, CarrierProviders.PendingStore pending) {
        if (space.getText().toString().trim().length() == 0
                || project.getText().toString().trim().length() == 0
                || token.getText().toString().trim().length() == 0) {
            toast("Space, project ID and API token are all needed.");
            return null;
        }
        Map<String, Object> saved = new LinkedHashMap<String, Object>();
        saved.put("space", space.getText().toString().trim());
        saved.put("project", project.getText().toString().trim());
        saved.put("token", token.getText().toString().trim());
        s.store.put("signalwire", saved);
        return new CarrierProviders.SignalWireProvider(space.getText().toString(),
                project.getText().toString(), token.getText().toString(),
                override.getText().toString(), pending);
    }

    private void showOffers(final PhoneService s, LinearLayout results,
                            final CarrierProviders.SignalWireProvider provider,
                            List<CarrierProviders.NumberOffer> offers) {
        results.removeAllViews();
        if (offers.isEmpty()) {
            ui.text(results, "No numbers there right now. Try another area code.", 15, Ui.MUTED, false);
            return;
        }
        for (final CarrierProviders.NumberOffer offer : offers) {
            LinearLayout card = ui.card(results);
            ui.text(card, offer.e164, 22, Ui.TEXT, true);
            if (offer.place.length() > 0) ui.text(card, offer.place, 13, Ui.MUTED, false);
            ui.text(card, offer.priceText, 13, Ui.GOLD, false);
            ui.button(card, "This one", 0, new View.OnClickListener() {
                public void onClick(View v) {
                    confirm("Buy this number?",
                            offer.e164 + "\n\n" + offer.priceText
                                    + "\n\nThis will charge your SignalWire account. "
                                    + "The app then sets up the login and points the number at this phone"
                                    + " and your PC program.",
                            "Buy this number",
                            new Runnable() { public void run() { provision(s, provider, offer); } });
                }
            });
        }
    }

    private void provision(final PhoneService s, final CarrierProviders.SignalWireProvider provider,
                           final CarrierProviders.NumberOffer offer) {
        toast("Setting it up…");
        background(new Runnable() {
            public void run() {
                try {
                    final CarrierProviders.LineConfig line = provider.purchaseAndConfigure(offer, true);
                    main.post(new Runnable() { public void run() { saveLine(s, line); } });
                } catch (final Exception e) {
                    main.post(new Runnable() {
                        public void run() { toast(e.getMessage()); render(); }
                    });
                }
            }
        });
    }

    // ----------------------------------------------------------------- log

    private void logScreen(LinearLayout col, final PhoneService s) {
        title(col, "CALLS", "Recent");
        List<Object> calls = MiniJson.asList(s.store.get("log").get("calls"));
        if (calls.isEmpty()) {
            LinearLayout card = ui.card(col);
            ui.text(card, "No calls yet.", 16, Ui.MUTED, false);
        }
        SimpleDateFormat when = new SimpleDateFormat("MMM d, h:mm a", Locale.US);
        for (Object item : calls) {
            final Map<String, Object> m = MiniJson.asMap(item);
            LinearLayout card = ui.card(col);
            final String peer = MiniJson.str(m, "peer");
            boolean isProgram = s.paired != null && peer != null && peer.equals(s.paired.programExtension);
            ui.text(card, isProgram ? "Your program" : String.valueOf(peer), 18, Ui.TEXT, false);
            Object at = m.get("at");
            Object seconds = m.get("seconds");
            ui.text(card, (MiniJson.bool(m, "incoming") ? "Incoming" : "Outgoing")
                    + (at instanceof Number ? " · " + when.format(new Date(((Number) at).longValue())) : "")
                    + (seconds instanceof Number && ((Number) seconds).longValue() > 0
                            ? " · " + ((Number) seconds).longValue() + "s" : "")
                    + "\n" + String.valueOf(MiniJson.str(m, "reason")), 13, Ui.MUTED, false);
            if (peer != null) ui.button(card, "Call again", 0, new View.OnClickListener() {
                public void onClick(View v) { toast(s.dial(peer)); refresh(); }
            });
        }
        if (!calls.isEmpty()) ui.button(col, "Clear call log", 3, new View.OnClickListener() {
            public void onClick(View v) { s.store.put("log", null); render(); }
        });
        back(col);
    }
}
