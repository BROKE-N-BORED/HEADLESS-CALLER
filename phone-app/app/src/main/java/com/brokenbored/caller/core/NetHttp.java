package com.brokenbored.caller.core;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

/** Minimal JSON-over-HTTP. Bodies and credentials are never logged. */
public final class NetHttp {
    private NetHttp() {}

    public static final class Resp {
        public final int status;
        public final String body;
        public final Map<String, Object> json;
        Resp(int status, String body) {
            this.status = status; this.body = body == null ? "" : body;
            Map<String, Object> parsed;
            try { parsed = MiniJson.asMap(MiniJson.parse(this.body)); }
            catch (Exception e) { parsed = new LinkedHashMap<String, Object>(); }
            this.json = parsed;
        }
        public boolean ok() { return status >= 200 && status < 300; }
        /** A short, safe error line: status plus a server "error"/"message" if any. */
        public String errorLine() {
            String m = MiniJson.str(json, "error", "message", "detail");
            return "HTTP " + status + (m == null ? "" : ": " + m);
        }
    }

    public static Resp request(String method, String url, Map<String, Object> body,
                               Map<String, String> headers) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setRequestMethod(method);
        c.setConnectTimeout(10000);
        c.setReadTimeout(30000);
        c.setRequestProperty("Accept", "application/json");
        if (headers != null) for (Map.Entry<String, String> e : headers.entrySet())
            c.setRequestProperty(e.getKey(), e.getValue());
        if (body != null) {
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            OutputStream out = c.getOutputStream();
            out.write(MiniJson.write(body).getBytes(StandardCharsets.UTF_8));
            out.close();
        }
        int status = c.getResponseCode();
        InputStream in = status >= 400 ? c.getErrorStream() : c.getInputStream();
        String text = "";
        if (in != null) {
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            byte[] chunk = new byte[8192];
            int n;
            while ((n = in.read(chunk)) >= 0) buf.write(chunk, 0, n);
            in.close();
            text = new String(buf.toByteArray(), StandardCharsets.UTF_8);
        }
        c.disconnect();
        return new Resp(status, text);
    }
}
