package cn.sunnydesk.mobile;

import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.SecureRandom;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Pairing secrets are encrypted with an app-scoped Android Keystore key. */
final class PairedDevices implements DeskClient.Trust {
    private static final String ALIAS="SunnyDesk.pairs.v1";
    private final SharedPreferences prefs;
    private final String identity;

    PairedDevices(SharedPreferences prefs) {
        this.prefs=prefs;
        String value=prefs.getString("installation",null);
        if (value==null) {
            value="A"+(100000000+new SecureRandom().nextInt(900000000));
            prefs.edit().putString("installation",value).apply();
        }
        identity=value;
    }

    public String identity() { return identity; }
    boolean has(String code) { return prefs.contains("pair."+code); }
    void forget(String code) { prefs.edit().remove("pair."+code).apply(); }

    private static synchronized SecretKey key(boolean create) throws Exception {
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        SecretKey key=(SecretKey)store.getKey(ALIAS,null);
        if (key!=null) return key;
        if (!create) throw new IOException("No key");
        KeyGenerator generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(ALIAS,
                KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return generator.generateKey();
    }

    public void save(String code,String credential) throws Exception {
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE,key(true));
        cipher.updateAAD(binding(code));
        byte[] encrypted=cipher.doFinal(Pairing.ascii(credential));
        String encoded=Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP)+"."+
                Base64.encodeToString(encrypted,Base64.NO_WRAP);
        if (!prefs.edit().putString("pair."+code,encoded).commit()) throw new IOException("Storage failed");
    }

    private byte[] binding(String code) { return Pairing.ascii(identity+":"+code); }

    public String load(String code) throws Exception {
        String[] fields=prefs.getString("pair."+code,"").split("\\.",-1);
        if (fields.length!=2) throw new IOException("Missing pairing");
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,key(false),new GCMParameterSpec(128,Base64.decode(fields[0],Base64.NO_WRAP)));
        cipher.updateAAD(binding(code));
        return new String(cipher.doFinal(Base64.decode(fields[1],Base64.NO_WRAP)),StandardCharsets.US_ASCII);
    }
}
