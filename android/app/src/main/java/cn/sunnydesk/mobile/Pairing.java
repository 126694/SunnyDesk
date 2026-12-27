package cn.sunnydesk.mobile;

import java.io.*;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.Arrays;
import java.util.Vector;
import cafe.cryptography.curve25519.*;
import org.bouncycastle.crypto.digests.SHA256Digest;
import org.bouncycastle.crypto.generators.HKDFBytesGenerator;
import org.bouncycastle.crypto.params.HKDFParameters;
import org.bouncycastle.tls.*;
import org.bouncycastle.tls.crypto.impl.bc.BcTlsCrypto;
import org.bouncycastle.util.encoders.Hex;

/** Viewer wire format of python-spake2 0.9 followed by the desktop's TLS 1.3 PSK handshake. */
final class Pairing {
    private static final String M = "15cfd18e385952982b6a8f8c7854963b58e34388c8e6dae891db756481a02312";
    private static final String N = "f04f2e7eb734b2a8f8b472eaf9c3c632576ac64aea650b496a8a20ff00e583c3";

    static byte[] ascii(String s) { return s.getBytes(StandardCharsets.US_ASCII); }

    private static EdwardsPoint point(byte[] bytes) throws IOException {
        try {
            EdwardsPoint p = new CompressedEdwardsY(bytes).decompress();
            if (p.isIdentity() || !p.isTorsionFree() || !Arrays.equals(bytes, p.compress().toByteArray()))
                throw new IOException("Invalid group element");
            return p;
        } catch (InvalidEncodingException e) {
            throw new IOException("Invalid encoding", e);
        }
    }

    private static byte[] exchange(Socket socket, String code, byte[] password, SecureRandom rng)
            throws IOException, GeneralSecurityException {
        HKDFBytesGenerator hkdf = new HKDFBytesGenerator(new SHA256Digest());
        hkdf.init(new HKDFParameters(password, null, ascii("SPAKE2 pw")));
        byte[] expanded = new byte[48], wide = new byte[64];
        hkdf.generateBytes(expanded, 0, 48);
        // python-spake2 interprets HKDF output as a big-endian integer.
        for (int i = 0; i < expanded.length; i++) wide[i] = expanded[47-i];
        Scalar w = Scalar.fromBytesModOrderWide(wide);
        Arrays.fill(expanded, (byte)0);
        Scalar x;
        do {
            rng.nextBytes(wide);
            x = Scalar.fromBytesModOrderWide(wide);
        } while (Scalar.ZERO.equals(x));
        Arrays.fill(wide, (byte)0);
        byte[] a = Constants.ED25519_BASEPOINT_TABLE.multiply(x)
                .add(point(Hex.decode(M)).multiply(w)).compress().toByteArray();
        OutputStream out = socket.getOutputStream();
        out.write('A');
        out.write(a);
        out.flush();
        DataInputStream in = new DataInputStream(socket.getInputStream());
        if (in.readUnsignedByte() != 'B') throw new IOException("Unexpected role");
        byte[] b = new byte[32];
        in.readFully(b);
        if (Arrays.equals(a,b)) throw new IOException("Invalid peer");
        EdwardsPoint peer = point(b).subtract(point(Hex.decode(N)).multiply(w));
        if (peer.isIdentity()) throw new IOException("Invalid peer");
        byte[] shared = peer.multiply(x).compress().toByteArray();
        MessageDigest hash = MessageDigest.getInstance("SHA-256");
        byte[] pw = hash.digest(password);
        byte[] viewer = hash.digest(ascii("SunnyDesk1/viewer"));
        byte[] device = hash.digest(ascii("SunnyDesk1/" + code));
        hash.update(pw);
        hash.update(viewer);
        hash.update(device);
        hash.update(a);
        hash.update(b);
        byte[] key = hash.digest(shared);
        Arrays.fill(shared, (byte)0);
        Arrays.fill(pw, (byte)0);
        return key;
    }

    static TlsClientProtocol connect(Socket socket, String code, byte[] password, boolean pairing) throws Exception {
        SecureRandom rng = new SecureRandom();
        byte[] key = exchange(socket, code, password, rng);
        BcTlsCrypto crypto = new BcTlsCrypto(rng);
        BasicTlsPSKExternal psk = new BasicTlsPSKExternal(ascii("SunnyDesk1"), crypto.createSecret(key));
        Arrays.fill(key, (byte)0);
        TlsClientProtocol protocol = new TlsClientProtocol(socket.getInputStream(), socket.getOutputStream());
        protocol.connect(new AbstractTlsClient(crypto) {
            protected Vector<ProtocolName> getProtocolNames() {
                if (!pairing) return null;
                Vector<ProtocolName> names = new Vector<>();
                names.add(ProtocolName.asUtf8Encoding("sunnydesk/1.6"));
                return names;
            }
            protected ProtocolVersion[] getSupportedVersions() {
                return new ProtocolVersion[]{ProtocolVersion.TLSv13};
            }
            protected int[] getSupportedCipherSuites() {
                return new int[]{CipherSuite.TLS_AES_128_GCM_SHA256, CipherSuite.TLS_CHACHA20_POLY1305_SHA256};
            }
            public Vector<TlsPSKExternal> getExternalPSKs() {
                Vector<TlsPSKExternal> keys = new Vector<>();
                keys.add(psk);
                return keys;
            }
            public void notifySelectedPSK(TlsPSK selected) throws IOException {
                if (selected != psk) throw new TlsFatalAlert(AlertDescription.handshake_failure);
            }
            public TlsAuthentication getAuthentication() throws IOException {
                throw new TlsFatalAlert(AlertDescription.handshake_failure);
            }
        });
        return protocol;
    }
}
