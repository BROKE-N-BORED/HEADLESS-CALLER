package com.brokenbored.caller.core;

import java.util.regex.Pattern;

/** What may be dialled. Emergency numbers are blocked here and again on the
 *  PC server: this app is not a 911 replacement and never pretends to be. */
public final class Destinations {
    private Destinations() {}
    private static final Pattern EXTENSION = Pattern.compile("[A-Za-z0-9._-]{1,32}");
    private static final Pattern NUMBER = Pattern.compile("\\+?\\d{7,15}");
    private static final String[] EMERGENCY = {"911", "112", "999", "988"};

    public static String clean(String raw) {
        return raw == null ? "" : raw.trim().replaceAll("[\\s\\-().]", "");
    }

    public static boolean isEmergency(String raw) {
        String d = clean(raw);
        if (d.startsWith("+1")) d = d.substring(2);
        else if (d.startsWith("1") && d.length() == 4) d = d.substring(1);
        for (String e : EMERGENCY) if (e.equals(d)) return true;
        return false;
    }

    /** Returns the SIP user part, or throws with a plain reason. */
    public static String check(String raw) {
        String d = clean(raw);
        if (d.length() == 0) throw new IllegalArgumentException("Enter a number first.");
        if (isEmergency(d)) throw new IllegalArgumentException(
                "Emergency numbers don't work in this app. Use a real phone for 911.");
        if (NUMBER.matcher(d).matches() || EXTENSION.matcher(d).matches()) return d;
        throw new IllegalArgumentException("That doesn't look like a number or extension.");
    }

    /** A short name/number is one of ours (the program); a full number goes
     *  out on the line. */
    public static boolean looksLikeExtension(String cleaned) {
        return !cleaned.startsWith("+") && cleaned.replaceAll("\\d", "").length() > 0
                || cleaned.length() <= 6;
    }
}
