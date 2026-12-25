package cn.sunnydesk.mobile;
import java.io.*;
import java.util.*;

public class Peer implements DeskClient.Listener {
    private static void verifyGestures() {
        TwoFinger gesture=new TwoFinger();
        gesture.begin(100,100,100,80,8,1,true);
        if (gesture.update(101,99,99,81)!=0 || gesture.update(100,82,81,82)!=120 ||
                gesture.update(100,52,51,82)!=120 || gesture.update(100,85,85,80)!=-120)
            throw new AssertionError("wheel direction, dead zone or reversal");
        gesture.begin(100,100,100,80,8,1,true);
        if (gesture.update(100,120,120,80)!=-120) throw new AssertionError("down swipe");
        gesture.begin(100,100,100,80,8,1,true);
        if (gesture.update(100,80,120,120)!=0 || gesture.mode!=TwoFinger.Mode.TRANSFORM ||
                gesture.update(100,40,80,120)!=0) throw new AssertionError("pinch sent wheel");
        gesture.begin(100,100,100,80,8,1,false);
        if (gesture.update(100,80,80,80)!=0 || gesture.mode!=TwoFinger.Mode.TRANSFORM)
            throw new AssertionError("view-only gesture");
    }
    DeskClient client;
    int frames;
    public void status(String s) { System.out.println(s); }
    public void latency(int ms) { System.out.println("LATENCY="+ms); }
    public void ended(String s) { System.out.println(s); }
    public void connected(boolean control) {
        System.out.println(control?"CONTROL":"VIEW");
        client.quality(0);
        client.event(DeskClient.MOVE, 12345, 54321);
        client.shortcut(17, 67);
    }
    public void frame(byte[] frame) throws IOException {
        if ((frame[4]&255)!=255 || (frame[5]&255)!=216) throw new IOException();
        client.acknowledge();
        if (++frames==5) { System.out.println("OK"); client.close(); }
    }
    public static void main(String[] args) throws Exception {
        verifyGestures();
        Peer p=new Peer();
        String password=new BufferedReader(new InputStreamReader(System.in)).readLine();
        if (args[1].equals("0")) {
            try (LanDiscovery search=new LanDiscovery()) {
                Map<String,java.net.InetSocketAddress> found=search.search(null,null);
                if (!found.containsKey(args[0])) throw new IOException("Automatic discovery failed");
                System.out.println("FOUND");
            }
        }
        p.client=new DeskClient(args[0],password,Integer.parseInt(args[1]),args[2],p);
        p.client.run();
    }
}
