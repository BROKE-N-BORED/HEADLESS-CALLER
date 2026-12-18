package com.brokenbored.caller;

import android.annotation.SuppressLint;
import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.media.MediaRecorder;

import com.brokenbored.caller.core.AudioIo;

/** Ear and mouth: 8 kHz mono PCM16, voice-communication path so the phone's
 *  own echo canceller and routing apply. Mute sends real silence. */
public final class AndroidAudio implements AudioIo {
    public static volatile boolean muted;
    private final Context context;
    private AudioRecord record;
    private AudioTrack track;

    public AndroidAudio(Context context) { this.context = context.getApplicationContext(); }

    @SuppressLint("MissingPermission")   // the activity asks; a refusal means silence, not a crash
    public synchronized void start() {
        AudioManager am = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (am != null) am.setMode(AudioManager.MODE_IN_COMMUNICATION);
        int inMin = AudioRecord.getMinBufferSize(8000, AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT);
        try {
            record = new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, 8000,
                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
                    Math.max(inMin, FRAME * 2 * 10));
            if (record.getState() == AudioRecord.STATE_INITIALIZED) record.startRecording();
            else { record.release(); record = null; }
        } catch (Exception e) {
            record = null;
        }
        int outMin = AudioTrack.getMinBufferSize(8000, AudioFormat.CHANNEL_OUT_MONO,
                AudioFormat.ENCODING_PCM_16BIT);
        track = new AudioTrack.Builder()
                .setAudioAttributes(new AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                .setAudioFormat(new AudioFormat.Builder().setSampleRate(8000)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
                .setBufferSizeInBytes(Math.max(outMin, FRAME * 2 * 10))
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build();
        track.play();
    }

    public short[] readFrame() {
        short[] frame = new short[FRAME];
        AudioRecord r = record;
        if (r == null) {
            try { Thread.sleep(20); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            return frame;
        }
        int got = 0;
        while (got < FRAME) {
            int n = r.read(frame, got, FRAME - got);
            if (n <= 0) break;
            got += n;
        }
        if (muted) java.util.Arrays.fill(frame, (short) 0);
        return frame;
    }

    public void write(short[] pcm) {
        AudioTrack t = track;
        if (t != null) t.write(pcm, 0, pcm.length);
    }

    public synchronized void stop() {
        if (record != null) { try { record.stop(); } catch (Exception ignored) {} record.release(); record = null; }
        if (track != null) { try { track.stop(); } catch (Exception ignored) {} track.release(); track = null; }
        AudioManager am = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (am != null) { am.setMode(AudioManager.MODE_NORMAL); am.setSpeakerphoneOn(false); }
        muted = false;
    }

    public static void setSpeaker(Context context, boolean on) {
        AudioManager am = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        if (am != null) am.setSpeakerphoneOn(on);
    }

    public static boolean speakerOn(Context context) {
        AudioManager am = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        return am != null && am.isSpeakerphoneOn();
    }
}
