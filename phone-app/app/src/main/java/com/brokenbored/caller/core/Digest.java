package com.brokenbored.caller.core;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** SIP digest authentication: MD5 (our PC server) and SHA-256, qop=auth
 *  or plain. Mirrors _digest() in caller/sip_provider.py. */
public final class Digest {
    private Digest() {}
    private static final SecureRandom RANDOM = new SecureRandom();

    public static String hex(int bytes) {
        byte[] b = new byte[bytes];
        RANDOM.nextBytes(b);
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format("%02x", x));
        return s.toString();
    }

    public static Map<String, String> params(String text) {
        Map<String, String> m = new LinkedHashMap<String, String>();
        if (text == null) return m;
        Matcher mt = Pattern.compile("(\\w+)\\s*=\\s*(?:\"([^\"]*)\"|([^,\\s]+))").matcher(text);
        while (mt.find()) m.put(mt.group(1).toLowerCase(), mt.group(2) != null ? mt.group(2) : mt.group(3));
        return m;
    }

    public static String hash(String algorithm, String text) {
        try {
            MessageDigest d = MessageDigest.getInstance("SHA-256".equals(algorithm) ? "SHA-256" : "MD5");
            StringBuilder s = new StringBuilder();
            for (byte b : d.digest(text.getBytes(StandardCharsets.UTF_8))) s.append(String.format("%02x", b));
            return s.toString();
        } catch (Exception e) { throw new IllegalStateException(e); }
    }

    public static String authorization(SipAccount cfg, String challenge, String method, String uri) {
        Map<String, String> p = params(challenge);
        String realm = p.get("realm"), nonce = p.get("nonce");
        if (realm == null || nonce == null) throw new IllegalStateException("digest challenge lacked realm/nonce");
        String algorithm = p.containsKey("algorithm") ? p.get("algorithm").toUpperCase() : "MD5";
        if (!algorithm.equals("MD5") && !algorithm.equals("SHA-256"))
            throw new IllegalStateException("unsupported digest algorithm " + algorithm);
        String user = cfg.authUser();
        String ha1 = hash(algorithm, user + ":" + realm + ":" + cfg.password);
        String ha2 = hash(algorithm, method + ":" + uri);
        StringBuilder f = new StringBuilder("Digest ");
        f.append("username=\"").append(user).append("\", realm=\"").append(realm)
         .append("\", nonce=\"").append(nonce).append("\", uri=\"").append(uri)
         .append("\", algorithm=").append(algorithm);
        String qop = p.get("qop");
        String response;
        if (qop != null && qop.contains("auth")) {
            String cnonce = hex(8), nc = "00000001";
            response = hash(algorithm, ha1 + ":" + nonce + ":" + nc + ":" + cnonce + ":auth:" + ha2);
            f.append(", qop=auth, nc=").append(nc).append(", cnonce=\"").append(cnonce).append('"');
        } else if (qop != null && qop.trim().length() > 0) {
            throw new IllegalStateException("provider offered no supported digest qop");
        } else {
            response = hash(algorithm, ha1 + ":" + nonce + ":" + ha2);
        }
        f.append(", response=\"").append(response).append('"');
        if (p.get("opaque") != null) f.append(", opaque=\"").append(p.get("opaque")).append('"');
        return f.toString();
    }
}
