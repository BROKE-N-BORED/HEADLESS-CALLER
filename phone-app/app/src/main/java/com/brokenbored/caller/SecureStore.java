package com.brokenbored.caller;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import com.brokenbored.caller.core.MiniJson;

import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.LinkedHashMap;
import java.util.Map;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Everything private on the phone — pairing login, line login, provider
 *  keys, half-finished provisioning, call log — AES-GCM encrypted with a
 *  key that never leaves the Android Keystore. No plaintext passwords. */
public final class SecureStore {
    private static final String ALIAS = "headless-caller-store";
    private final SharedPreferences prefs;

    public SecureStore(Context context) {
        prefs = context.getSharedPreferences("secure", Context.MODE_PRIVATE);
    }

    private SecretKey key() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (!ks.containsAlias(ALIAS)) {
            KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            g.init(new KeyGenParameterSpec.Builder(ALIAS,
                    KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256)
                    .build());
            return g.generateKey();
        }
        return (SecretKey) ks.getKey(ALIAS, null);
    }

    public synchronized void put(String name, Map<String, Object> value) {
        try {
            if (value == null || value.isEmpty()) { prefs.edit().remove(name).apply(); return; }
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, key());
            byte[] cipher = c.doFinal(MiniJson.write(value).getBytes(StandardCharsets.UTF_8));
            String stored = Base64.encodeToString(c.getIV(), Base64.NO_WRAP) + ":"
                    + Base64.encodeToString(cipher, Base64.NO_WRAP);
            prefs.edit().putString(name, stored).apply();
        } catch (Exception e) {
            throw new IllegalStateException("secure storage failed", e);
        }
    }

    public synchronized Map<String, Object> get(String name) {
        String stored = prefs.getString(name, null);
        if (stored == null) return new LinkedHashMap<String, Object>();
        try {
            String[] parts = stored.split(":", 2);
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE, key(),
                    new GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)));
            byte[] plain = c.doFinal(Base64.decode(parts[1], Base64.NO_WRAP));
            return MiniJson.asMap(MiniJson.parse(new String(plain, StandardCharsets.UTF_8)));
        } catch (Exception e) {
            return new LinkedHashMap<String, Object>();   // key gone (factory reset etc): start clean, never guess
        }
    }
}
