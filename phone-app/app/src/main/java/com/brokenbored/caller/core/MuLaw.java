package com.brokenbored.caller.core;

/** G.711 mu-law (PCMU), matching Python's audioop lin2ulaw/ulaw2lin so the
 *  phone and the PC program hear each other byte-for-byte. */
public final class MuLaw {
    private MuLaw() {}
    private static final int BIAS = 0x84;
    private static final int CLIP = 32635;
    private static final int[] EXP = {0, 132, 396, 924, 1980, 4092, 8316, 16764};

    public static byte encodeSample(int sample) {
        int sign = (sample >> 8) & 0x80;
        if (sign != 0) sample = -sample;
        if (sample > CLIP) sample = CLIP;
        sample += BIAS;
        int exponent = 7;
        for (int mask = 0x4000; (sample & mask) == 0 && exponent > 0; mask >>= 1) exponent--;
        int mantissa = (sample >> (exponent + 3)) & 0x0F;
        return (byte) ~(sign | (exponent << 4) | mantissa);
    }

    public static short decodeSample(byte b) {
        int u = ~b;
        int sign = u & 0x80;
        int exponent = (u >> 4) & 0x07;
        int mantissa = u & 0x0F;
        int sample = EXP[exponent] + (mantissa << (exponent + 3));
        return (short) (sign != 0 ? -sample : sample);
    }

    public static byte[] encode(short[] pcm, int count) {
        byte[] out = new byte[count];
        for (int i = 0; i < count; i++) out[i] = encodeSample(pcm[i]);
        return out;
    }

    public static short[] decode(byte[] data, int offset, int count) {
        short[] out = new short[count];
        for (int i = 0; i < count; i++) out[i] = decodeSample(data[offset + i]);
        return out;
    }
}
