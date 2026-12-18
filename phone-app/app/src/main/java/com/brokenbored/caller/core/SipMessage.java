package com.brokenbored.caller.core;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** One SIP message, parsed the same way caller/sip_provider.py parses them
 *  (plus compact header names real providers sometimes send). */
public final class SipMessage {
    public final String start;
    public final Map<String, List<String>> headers = new LinkedHashMap<String, List<String>>();
    public final String body;

    private static final Map<String, String> COMPACT = new LinkedHashMap<String, String>();
    static {
        COMPACT.put("v", "via"); COMPACT.put("f", "from"); COMPACT.put("t", "to");
        COMPACT.put("i", "call-id"); COMPACT.put("m", "contact"); COMPACT.put("l", "content-length");
        COMPACT.put("c", "content-type"); COMPACT.put("s", "subject"); COMPACT.put("k", "supported");
    }

    public SipMessage(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8);
        int split = text.indexOf("\r\n\r\n");
        String head = split >= 0 ? text.substring(0, split) : text;
        body = split >= 0 ? text.substring(split + 4) : "";
        String[] lines = head.split("\r\n");
        start = lines.length > 0 ? lines[0] : "";
        String lastKey = null;
        for (int i = 1; i < lines.length; i++) {
            String line = lines[i];
            if ((line.startsWith(" ") || line.startsWith("\t")) && lastKey != null) {
                List<String> v = headers.get(lastKey);
                v.set(v.size() - 1, v.get(v.size() - 1) + " " + line.trim());
                continue;
            }
            int colon = line.indexOf(':');
            if (colon < 0) continue;
            String key = line.substring(0, colon).trim().toLowerCase();
            if (COMPACT.containsKey(key)) key = COMPACT.get(key);
            lastKey = key;
            List<String> v = headers.get(key);
            if (v == null) { v = new ArrayList<String>(); headers.put(key, v); }
            v.add(line.substring(colon + 1).trim());
        }
    }

    public int status() {
        Matcher m = Pattern.compile("^SIP/2\\.0 (\\d{3})").matcher(start);
        return m.find() ? Integer.parseInt(m.group(1)) : 0;
    }

    public String method() {
        int sp = start.indexOf(' ');
        return status() > 0 || sp < 0 ? "" : start.substring(0, sp).toUpperCase();
    }

    public String header(String name) {
        List<String> v = headers.get(name.toLowerCase());
        return v == null || v.isEmpty() ? "" : v.get(0);
    }

    public List<String> all(String name) {
        List<String> v = headers.get(name.toLowerCase());
        return v == null ? new ArrayList<String>() : v;
    }

    public int cseqNumber() {
        Matcher m = Pattern.compile("^(\\d+)").matcher(header("cseq").trim());
        return m.find() ? Integer.parseInt(m.group(1)) : 0;
    }

    public String cseqMethod() {
        String[] p = header("cseq").trim().split("\\s+");
        return p.length > 1 ? p[1].toUpperCase() : "";
    }

    public static String tagOf(String headerValue) {
        Matcher m = Pattern.compile(";tag=([^;\\s]+)").matcher(headerValue == null ? "" : headerValue);
        return m.find() ? m.group(1) : "";
    }

    public static String uriOf(String headerValue) {
        if (headerValue == null) return "";
        Matcher m = Pattern.compile("<([^>]+)>").matcher(headerValue);
        if (m.find()) return m.group(1).trim();
        return headerValue.split(";")[0].trim();
    }

    /** sip:program@home -> program ; "Name" <sip:+13025550100@x> -> +13025550100 */
    public static String userOf(String headerValue) {
        String uri = uriOf(headerValue).replaceFirst("(?i)^sips?:", "");
        int at = uri.indexOf('@');
        String user = at >= 0 ? uri.substring(0, at) : uri;
        return user.split(";")[0];
    }
}
