package cn.sunnydesk.mobile;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.*;

/** Local subnet queries only. Discovery does not connect to a desktop or send credentials. */
final class LanDiscovery implements Closeable {
    static final int PORT=47069;
    private static final byte[] FIND=Pairing.ascii("SunnyDesk1/?");
    private static final byte[] HERE=Pairing.ascii("SunnyDesk1/!");
    interface Path {
        void bind(DatagramSocket socket) throws IOException;
        void bind(Socket socket) throws IOException;
        Collection<InetAddress> broadcasts();
    }
    private volatile boolean cancelled;
    private volatile DatagramSocket socket;

    static byte[] query(String code) {
        if (code!=null) return Pairing.ascii("SunnyDesk1/"+code);
        byte[] bytes=new byte[FIND.length+8];
        new SecureRandom().nextBytes(bytes);
        System.arraycopy(FIND,0,bytes,0,FIND.length);
        return bytes;
    }

    static String parse(byte[] query, DatagramPacket reply, String code) {
        int n=reply.getLength();
        if (reply.getPort()!=PORT || reply.getOffset()!=0 ||
                n!=query.length+(code==null?11:2)) return null;
        byte[] raw=reply.getData();
        if (((raw[n-2]&255)*256+(raw[n-1]&255))!=PORT) return null;
        for (int i=0;i<query.length;i++) {
            byte expected=(code==null && i<HERE.length)?HERE[i]:query[i];
            if (raw[i]!=expected) return null;
        }
        if (code!=null) return code;
        String id=new String(raw,query.length,9,StandardCharsets.US_ASCII);
        return id.matches("[1-9][0-9]{8}")?id:null;
    }

    Map<String,InetSocketAddress> search(Path path,String code) throws IOException {
        byte[] query=query(code);
        Set<InetAddress> targets=new LinkedHashSet<>();
        if (path!=null) targets.addAll(path.broadcasts());
        if (targets.isEmpty()) {
            try {
                Enumeration<NetworkInterface> nets=NetworkInterface.getNetworkInterfaces();
                while (nets!=null && nets.hasMoreElements()) {
                    NetworkInterface nic=nets.nextElement();
                    if (!nic.isUp() || nic.isLoopback()) continue;
                    for (InterfaceAddress entry:nic.getInterfaceAddresses())
                        if (entry.getBroadcast()!=null) targets.add(entry.getBroadcast());
                }
            } catch (SocketException | SecurityException ignored) {}
        }
        targets.add(InetAddress.getByName("255.255.255.255"));
        targets.add(InetAddress.getByName("239.255.47.69"));
        Map<String,InetSocketAddress> found=new TreeMap<>();
        try (MulticastSocket udp=new MulticastSocket(null)) {
            socket=udp;
            if (cancelled) return found;
            udp.setReuseAddress(false);
            udp.setBroadcast(true);
            udp.setTimeToLive(1);
            udp.bind(new InetSocketAddress(0));
            if (path!=null) path.bind(udp);
            for (int i=0;i<(code==null?3:4) && !cancelled;i++) {
                for (InetAddress dst:targets) {
                    try { udp.send(new DatagramPacket(query,query.length,dst,PORT)); }
                    catch (IOException ignored) {}
                }
                long deadline=System.nanoTime()+(code==null?550000000L:800000000L);
                while (System.nanoTime()<deadline && !cancelled) {
                    udp.setSoTimeout(Math.max(1,(int)((deadline-System.nanoTime())/1000000L)));
                    DatagramPacket packet=new DatagramPacket(new byte[100],100);
                    try { udp.receive(packet); } catch (SocketTimeoutException e) { break; }
                    String id=parse(query,packet,code);
                    if (id==null || !(packet.getAddress() instanceof Inet4Address)) continue;
                    found.put(id,new InetSocketAddress(packet.getAddress(),PORT));
                    if (code!=null || found.size()>=64) return found;
                }
            }
        } finally { socket=null; }
        return found;
    }

    public void close() {
        cancelled=true;
        DatagramSocket active=socket;
        if (active!=null) active.close();
    }
}
