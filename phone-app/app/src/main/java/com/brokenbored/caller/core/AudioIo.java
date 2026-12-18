package com.brokenbored.caller.core;

/** The phone's ear and mouth, behind an interface so the SIP/media core can
 *  be tested on a plain JVM with fake audio. 8 kHz mono PCM16, 160-sample
 *  (20 ms) frames. */
public interface AudioIo {
    int FRAME = 160;
    void start();
    /** One 20 ms frame from the microphone; silence if muted/unavailable. */
    short[] readFrame();
    void write(short[] pcm);
    void stop();
}
