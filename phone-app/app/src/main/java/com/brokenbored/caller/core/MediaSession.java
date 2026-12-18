package com.brokenbored.caller.core;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.security.SecureRandom;
import java.util.concurrent.ConcurrentLinkedQueue;

/** Two-way RTP PCMU + RFC 4733 DTMF.
 *
 *  rtp-tcp (our PC server): we listen, the server's media relay connects to
 *  us, packets carry RFC 4571 two-byte length framing — exactly the wire
 *  caller/wifi_server.py and caller/sip_provider.py already use.
 *  rtp-udp (ordinary providers): normal RTP/UDP, symmetric — once audio
 *  arrives we answer the address it really came from, which is what gets
 *  through home NAT on most providers. No STUN/TURN, no SRTP: unproven
 *  against a real carrier until a real line exists. */
public final class MediaSession {
    private final SipAccount cfg;
    private final AudioIo audio;
    private final ServerSocket listener;
    private final DatagramSocket udp;
    private final int port;
    private volatile Socket tcp;
    private volatile InetSocketAddress remote;
    private volatile boolean running;
    private volatile boolean dtmfOk = true;
    private final ConcurrentLinkedQueue<Character> dtmfQueue = new ConcurrentLinkedQueue<Character>();
    private int seq, timestamp;
    private final int ssrc;
    public volatile long packetsSent, packetsReceived;

    public MediaSession(SipAccount cfg, String localIp, AudioIo audio) throws IOException {
        this.cfg = cfg; this.audio = audio;
        SecureRandom r = new SecureRandom();
        seq = r.nextInt(30000); timestamp = r.nextInt(1000000); ssrc = r.nextInt();
        if (cfg.mediaTcp()) {
            listener = new ServerSocket();
            listener.setReuseAddress(true);
            listener.bind(new InetSocketAddress(InetAddress.getByName(localIp), 0));
            udp = null; port = listener.getLocalPort();
        } else {
            udp = new DatagramSocket(0, InetAddress.getByName(localIp));
            listener = null; port = udp.getLocalPort();
        }
    }

    public int port() { return port; }
    public String sdp(String localIp) { return Sdp.offer(localIp, port, cfg.mediaTcp()); }

    /** Blocking for rtp-tcp (waits for the relay to connect); call off the UI thread. */
    public void start(Sdp.Media remoteMedia, int timeoutMs) throws IOException {
        if (remoteMedia != null) {
            if (!remoteMedia.pcmu) throw new IOException("the other side offered no PCMU audio");
            dtmfOk = remoteMedia.dtmf;
            remote = new InetSocketAddress(remoteMedia.ip, remoteMedia.port);
        }
        if (listener != null) {
            listener.setSoTimeout(timeoutMs);
            tcp = listener.accept();
            tcp.setTcpNoDelay(true);
            listener.close();
        }
        running = true;
        audio.start();
        Thread send = new Thread(new Runnable() { public void run() { sendLoop(); } }, "rtp-send");
        Thread recv = new Thread(new Runnable() { public void run() { recvLoop(); } }, "rtp-recv");
        send.setDaemon(true); recv.setDaemon(true);
        send.start(); recv.start();
    }

    public boolean queueDtmf(char digit) {
        if (!dtmfOk || eventOf(digit) < 0) return false;
        dtmfQueue.add(digit);
        return true;
    }

    static int eventOf(char d) {
        if (d >= '0' && d <= '9') return d - '0';
        if (d == '*') return 10;
        if (d == '#') return 11;
        if (d >= 'A' && d <= 'D') return 12 + d - 'A';
        return -1;
    }

    public static byte[] rtpPacket(int payloadType, boolean marker, int seq, int ts, int ssrc, byte[] payload) {
        byte[] p = new byte[12 + payload.length];
        p[0] = (byte) 0x80;
        p[1] = (byte) ((marker ? 0x80 : 0) | payloadType);
        p[2] = (byte) (seq >> 8); p[3] = (byte) seq;
        p[4] = (byte) (ts >> 24); p[5] = (byte) (ts >> 16); p[6] = (byte) (ts >> 8); p[7] = (byte) ts;
        p[8] = (byte) (ssrc >> 24); p[9] = (byte) (ssrc >> 16); p[10] = (byte) (ssrc >> 8); p[11] = (byte) ssrc;
        System.arraycopy(payload, 0, p, 12, payload.length);
        return p;
    }

    private synchronized void sendPacket(byte[] packet) throws IOException {
        if (tcp != null) {
            OutputStream out = tcp.getOutputStream();
            out.write((packet.length >> 8) & 0xFF);
            out.write(packet.length & 0xFF);
            out.write(packet);
            out.flush();
        } else if (udp != null && remote != null) {
            udp.send(new DatagramPacket(packet, packet.length, remote));
        } else return;
        packetsSent++;
    }

    private void sendLoop() {
        long next = System.nanoTime();
        boolean first = true;
        try {
            while (running) {
                Character digit = dtmfQueue.poll();
                if (digit != null) {
                    // RFC 4733: same timestamp, growing duration, end bit
                    // repeated — the shape the PC code sends and accepts.
                    int ts = timestamp;
                    int[] durations = {160, 320, 480, 640, 800, 800, 800};
                    for (int i = 0; i < durations.length && running; i++) {
                        byte[] payload = {(byte) eventOf(digit), (byte) ((i >= 4 ? 0x80 : 0) | 10),
                                (byte) (durations[i] >> 8), (byte) durations[i]};
                        sendPacket(rtpPacket(101, i == 0, seq++, ts, ssrc, payload));
                        pace(next += 20_000_000L);
                    }
                    timestamp += 1600;
                    continue;
                }
                short[] frame = audio.readFrame();
                if (frame == null) frame = new short[AudioIo.FRAME];
                sendPacket(rtpPacket(0, first, seq++, timestamp, ssrc,
                        MuLaw.encode(frame, Math.min(frame.length, AudioIo.FRAME))));
                first = false;
                timestamp += AudioIo.FRAME;
                pace(next += 20_000_000L);
                if (System.nanoTime() - next > 200_000_000L) next = System.nanoTime(); // fell behind: resync, don't burst
            }
        } catch (IOException ignored) {
            // media closed under us (hangup); the SIP layer owns call state
        }
    }

    private static void pace(long deadlineNanos) {
        long wait = deadlineNanos - System.nanoTime();
        if (wait > 0) {
            try { Thread.sleep(wait / 1_000_000L, (int) (wait % 1_000_000L)); }
            catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        }
    }

    private void recvLoop() {
        try {
            if (tcp != null) {
                DataInputStream in = new DataInputStream(tcp.getInputStream());
                while (running) {
                    int n = in.readUnsignedShort();
                    byte[] packet = new byte[n];
                    in.readFully(packet);
                    deliver(packet, n);
                }
            } else if (udp != null) {
                byte[] buf = new byte[2048];
                while (running) {
                    DatagramPacket p = new DatagramPacket(buf, buf.length);
                    udp.receive(p);
                    // Symmetric RTP: reply where audio really comes from.
                    remote = new InetSocketAddress(p.getAddress(), p.getPort());
                    deliver(p.getData(), p.getLength());
                }
            }
        } catch (IOException ignored) {
        }
    }

    private void deliver(byte[] packet, int length) {
        if (length < 12 || (packet[0] & 0xC0) != 0x80) return;
        int pt = packet[1] & 0x7F;
        int offset = 12 + (packet[0] & 0x0F) * 4;              // CSRCs
        if ((packet[0] & 0x10) != 0 && length >= offset + 4)   // extension header
            offset += 4 + (((packet[offset + 2] & 0xFF) << 8) | (packet[offset + 3] & 0xFF)) * 4;
        if (pt == 0 && length > offset) {
            packetsReceived++;
            audio.write(MuLaw.decode(packet, offset, length - offset));
        }
        // telephone-event from the other side needs no action on a handset
    }

    public void close() {
        running = false;
        try { if (tcp != null) tcp.close(); } catch (IOException ignored) {}
        try { if (listener != null) listener.close(); } catch (IOException ignored) {}
        if (udp != null) udp.close();
        audio.stop();
    }
}
