package cn.sunnydesk.mobile;
import java.io.*;
import java.util.*;
import static android.view.KeyEvent.*;

public class Peer implements DeskClient.Listener {
    private static void verifyWheel() {
        RemotePointer pointer=new RemotePointer();
        if (pointer.wheel(1,0)!=120 || pointer.wheel(-2,10)!=-240 ||
                pointer.wheel(15,20)!=1200 || pointer.wheel(-15,30)!=-1200)
            throw new AssertionError("mouse wheel direction or limit");
        for (int i=0;i<120;i++) {
            if (pointer.wheel(1f/120,50+i)!=(i==119?120:0))
                throw new AssertionError("high-resolution mouse wheel");
        }
        if (pointer.wheel(-.75f,200)!=0 || pointer.wheel(.5f,210)!=0 ||
                pointer.wheel(.5f,220)!=120 || pointer.wheel(.5f,230)!=0 ||
                pointer.wheel(.5f,1000)!=0)
            throw new AssertionError("wheel reversal or idle reset");
        pointer.resetWheel();
        if (pointer.wheel(.5f,1010)!=0 || pointer.wheel(Float.NaN,1020)!=0)
            throw new AssertionError("wheel reset or invalid value");
        if (RemotePointer.coordinate(110,10,201)!=32768 ||
                RemotePointer.coordinate(50,-50,401)!=16384 ||
                RemotePointer.coordinate(210,10,201)!=65535 ||
                RemotePointer.coordinate(0,10,201)!=0)
            throw new AssertionError("scaled desktop coordinates");

        pointer.begin(RemotePointer.AUTO,true,false,false);
        if (pointer.swipe(1,5,8,40,false)!=0 || pointer.scrolling() ||
                pointer.swipe(2,12,8,40,false)!=120 || !pointer.scrolling() ||
                pointer.swipe(2,30,8,40,false)!=0 || !pointer.scrolling() ||
                pointer.swipe(2,92,8,40,false)!=240 || pointer.swipe(2,50,8,40,false)!=-120)
            throw new AssertionError("simulated wheel gesture");
        pointer.cancel();
        if (pointer.scrolling() || pointer.swipe(0,-12,8,40,false)!=0)
            throw new AssertionError("stale wheel after cancel");
        pointer.begin(RemotePointer.AUTO,true,true,false);
        if (pointer.swipe(0,20,8,40,false)!=0) throw new AssertionError("left drag");
        pointer.begin(RemotePointer.AUTO,true,false,false);
        if (pointer.swipe(0,20,8,40,true)!=0) throw new AssertionError("button during drag");
        pointer.begin(RemotePointer.AUTO,false,false,false);
        if (pointer.swipe(0,-20,8,40,false)!=0) throw new AssertionError("finger without mouse");
        pointer.begin(RemotePointer.NATIVE,true,false,false);
        if (pointer.swipe(0,20,8,40,false)!=0) throw new AssertionError("native-only drag");
        pointer.begin(RemotePointer.COMPAT,true,false,true);
        if (pointer.swipe(0,-20,8,40,false)!=0) throw new AssertionError("stylus");
        pointer.begin(RemotePointer.COMPAT,false,false,false);
        if (pointer.swipe(20,1,8,40,false)!=0 || pointer.swipe(20,70,8,40,false)!=0)
            throw new AssertionError("horizontal drag changed to wheel");
        pointer.begin(RemotePointer.COMPAT,false,true,false);
        if (pointer.swipe(0,-12,8,40,true)!=-120) throw new AssertionError("forced gesture");
    }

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
    boolean switched;
    public void display(int count,int index,int fps) {
        System.out.println("DISPLAY="+count+","+index+","+fps);
        if (count==2 && index==0 && fps==30) {
            client.rate(60);
            client.monitor(1);
        }
        if (count==2 && index==1 && fps==60) switched=true;
    }
    public void status(String s) { System.out.println(s); }
    public void latency(int ms) { System.out.println("LATENCY="+ms); }
    public void ended(String s) { System.out.println(s); }
    public void connected(boolean control) {
        System.out.println(control?"CONTROL":"VIEW");
        client.quality(0);
        client.event(DeskClient.MOVE, 12345, 54321);
        PhysicalKeyboard keys=new PhysicalKeyboard((vk,down)->
                client.event(down?DeskClient.KEYDOWN:DeskClient.KEYUP,vk,0));
        keys.handle(KEYCODE_CTRL_LEFT,ACTION_DOWN,0,META_CTRL_ON,false);
        keys.handle(KEYCODE_C,ACTION_DOWN,0,META_CTRL_ON,false);
        keys.handle(KEYCODE_C,ACTION_UP,0,META_CTRL_ON,false);
        keys.handle(KEYCODE_CTRL_LEFT,ACTION_UP,0,0,false);
        keys.handle(KEYCODE_DPAD_RIGHT,ACTION_DOWN,0,0,false);
        keys.release();
        RemotePointer pointer=new RemotePointer();
        client.scrollAt(RemotePointer.coordinate(50,-50,401),32768,pointer.wheel(1,0),false);
        client.scrollAt(44000,23456,pointer.wheel(-.5f,5),false);
        client.scrollAt(45123,23456,pointer.wheel(-1.5f,10),false);
        pointer.begin(RemotePointer.AUTO,true,false,false);
        for (int dy:new int[]{16,36,56,-24})
            client.scrollAt(22334,33556,pointer.swipe(1,dy,8,40,false),false);
        client.scrollAt(22334,33556,120,true);
        client.scrollAt(22334,33556,-120,true);
    }
    public void frame(byte[] frame) throws IOException {
        if ((frame[4]&255)!=255 || (frame[5]&255)!=216) throw new IOException();
        if (switched && frame[0]!=1) throw new IOException("Wrong display");
        client.acknowledge();
        if (++frames==5) { System.out.println("OK"); client.close(); }
    }
    public static void main(String[] args) throws Exception {
        verifyGestures();
        verifyWheel();
        if (!DeskClient.connectionPassword("AbcdE 23456").equals("ABCDE23456") ||
                !DeskClient.connectionPassword("Desk-MixedCase!4").equals("Desk-MixedCase!4") ||
                !DeskClient.connectionPassword("short").isEmpty()) throw new AssertionError("password");
        Peer p=new Peer();
        String password=new BufferedReader(new InputStreamReader(System.in)).readLine();
        if (args[1].equals("0")) {
            try (LanDiscovery search=new LanDiscovery()) {
                Map<String,java.net.InetSocketAddress> found=search.search(null,null);
                if (!found.containsKey(args[0])) throw new IOException("Automatic discovery failed");
                System.out.println("FOUND");
            }
        }
        DeskClient.Trust store=new DeskClient.Trust() {
            String saved;
            public String identity() { return "A123456789"; }
            public String load(String code) { return saved; }
            public void save(String code,String credential) { saved=credential; }
        };
        p.client=new DeskClient(args[0],password,Integer.parseInt(args[1]),args[2],p,null,null,store);
        p.client.run();
        if (args.length>3) {
            if (store.load(args[0])==null) throw new AssertionError("No pairing");
            Thread.sleep(300);
            Peer next=new Peer();
            next.client=new DeskClient(args[0],"",Integer.parseInt(args[1]),args[2],next,null,null,store);
            next.client.run();
            if (next.frames<5) throw new AssertionError("Reconnection failed");
        }
    }
}
