package cn.sunnydesk.mobile;

import java.io.*;
import java.net.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.atomic.AtomicBoolean;
import org.bouncycastle.tls.TlsClientProtocol;

/** Standalone networking component. No Android dependencies, so it can also run in JVM integration tests. */
final class DeskClient implements Runnable, Closeable {
    interface Listener {
        void status(String text);
        void connected(boolean control);
        void latency(int milliseconds);
        void display(int count,int monitor,int fps);
        void frame(byte[] frame) throws IOException;
        void ended(String reason);
    }
    static final int AUTO=0, DIRECT=1, RELAY=2;
    static final int MOVE=0, DOWN=1, UP=2, WHEEL=3, KEYDOWN=4, KEYUP=5, RELEASE=6;
    private static final int PORT=47069;
    private final String code, address;
    private final int route;
    private final byte[] password;
    private final Listener listener;
    private final Socket tcp = new Socket();
    private final LanDiscovery discovery=new LanDiscovery();
    private final LanDiscovery.Path wifi;
    private final InetSocketAddress nearby;
    private volatile Thread writer;
    private final AtomicBoolean closed = new AtomicBoolean();
    private final ArrayBlockingQueue<byte[]> outbound = new ArrayBlockingQueue<>(256);
    private volatile boolean control;
    private volatile String error;

    DeskClient(String code, String pass, int route, String address, Listener listener) {
        this(code,pass,route,address,listener,null,null);
    }

    DeskClient(String code,String pass,int route,String address,Listener listener,
               LanDiscovery.Path wifi,InetSocketAddress nearby) {
        this.nearby=nearby;
        this.wifi=wifi;
        this.code=code;
        this.password=Pairing.ascii(pass);
        this.route=route;
        this.address=address;
        this.listener=listener;
    }

    static String connectionPassword(String input) {
        if (input.matches("[!-~]{12,64}")) return input;
        if (input.matches("[2-9A-HJ-NP-Za-hj-np-z]{5}[ -]?[2-9A-HJ-NP-Za-hj-np-z]{5}"))
            return input.toUpperCase(Locale.ROOT).replaceAll("[ -]","");
        return "";
    }

    static InetSocketAddress endpoint(String text, int route) throws IOException {
        String[] parts=text.trim().split(":",-1);
        if (parts.length > 2 || !parts[0].matches("[a-zA-Z0-9._-]{1,253}"))
            throw new IOException("地址格式有误，请输入 IPv4 或域名");
        int port=route==RELAY ? 47071 : PORT;
        if (parts.length==2) {
            if (!parts[1].matches("[0-9]{1,5}")) throw new IOException("端口格式有误");
            port=Integer.parseInt(parts[1]);
            if (port<1 || port>65535) throw new IOException("端口范围为 1–65535");
        }
        return InetSocketAddress.createUnresolved(parts[0],port);
    }

    private void open() throws IOException {
        InetSocketAddress target;
        if (route==AUTO) {
            error="未发现电脑，请核对设备码和 Wi-Fi，或切换到指定 IP";
            listener.status("正在局域网中查找电脑…");
            target=nearby!=null?nearby:discovery.search(wifi,code).get(code);
            if (target==null) throw new IOException("Device not found");
            if (wifi!=null) wifi.bind(tcp);
        } else {
            InetSocketAddress unresolved=endpoint(address,route);
            target=new InetSocketAddress(unresolved.getHostString(),unresolved.getPort());
        }
        error="连接失败，请检查网络、地址和电脑防火墙";
        if (closed.get()) throw new EOFException();
        tcp.connect(target,6500);
        tcp.setSoTimeout(9000);
        tcp.setTcpNoDelay(true);
        if (route==RELAY) {
            tcp.getOutputStream().write(Pairing.ascii("C"+code));
            error="中继未找到设备，请检查设备是否在线或正在忙碌";
            if (tcp.getInputStream().read()!='>') throw new IOException();
        }
    }

    private static byte[] packet(int kind, byte... data) {
        return ByteBuffer.allocate(5+data.length).put((byte)kind).putInt(data.length).put(data).array();
    }

    private static byte[] receive(DataInputStream in, int kind, int max) throws IOException {
        int tag=in.readUnsignedByte(), length=in.readInt();
        if (tag!=kind || length<0 || length>max) throw new IOException("Unexpected packet");
        byte[] data=new byte[length];
        in.readFully(data);
        return data;
    }

    public void run() {
        error="无法连接，请检查网络设置";
        try {
            open();
            error="验证失败，请核对电脑设备码和连接密码";
            listener.status("正在验证连接密码…");
            TlsClientProtocol tls=Pairing.connect(tcp,code,password);
            Arrays.fill(password,(byte)0);
            OutputStream out=tls.getOutputStream();
            DataInputStream in=new DataInputStream(new BufferedInputStream(tls.getInputStream(),32768));
            out.write(packet('R'));
            out.flush();
            receive(in,'W',0);
            listener.status("验证通过，等待电脑端确认…");
            tcp.setSoTimeout(38000);
            error="电脑已拒绝请求或确认超时";
            String mode=new String(receive(in,'Y',7),StandardCharsets.US_ASCII);
            if (!mode.equals("control") && !mode.equals("view")) throw new IOException();
            control=mode.equals("control");
            tcp.setSoTimeout(18000);
            error="电脑已断开连接或网络中断";
            writer=new Thread(()->writeLoop(out),"SunnyDesk-send");
            writer.start();
            send(packet('D'));
            listener.connected(control);
            while (!closed.get()) {
                int tag=in.readUnsignedByte(), size=in.readInt();
                if (tag=='D' && size==3) {
                    int count=in.readUnsignedByte(), index=in.readUnsignedByte(), fps=in.readUnsignedByte();
                    if (index>=count || (fps!=15 && fps!=30 && fps!=60)) throw new IOException("Invalid display");
                    listener.display(count,index,fps);
                    continue;
                }
                if (tag=='L' && size==4) {
                    int ms=in.readInt();
                    if (ms<0) throw new IOException("Invalid latency");
                    listener.latency(ms);
                    continue;
                }
                if (tag!='F' || size<8 || size>8*1024*1024) throw new IOException("Invalid frame");
                byte[] frame=new byte[size];
                in.readFully(frame);
                listener.frame(frame);
            }
        } catch (Exception e) {
            if (closed.get()) error="已断开连接";
        } finally {
            Arrays.fill(password,(byte)0);
            close();
            listener.ended(error);
        }
    }

    private void writeLoop(OutputStream out) {
        try {
            while (!closed.get()) {
                out.write(outbound.take());
                out.flush();
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (IOException e) { close(); }
    }

    private void send(byte[] message) {
        if (!closed.get() && !outbound.offer(message)) close();
    }

    // Ask for latency updates in the ACK payload. Older hosts ignore the payload.
    void acknowledge() { send(packet('A',(byte)'L')); }
    void rate(int fps) { if (fps==15 || fps==30 || fps==60) send(packet('P',(byte)fps)); }
    void monitor(int index) { if (index>=0 && index<255) send(packet('M',(byte)index)); }
    void quality(int q) { if (q>=0 && q<3) send(packet('Q',(byte)q)); }

    void event(int kind,int a,int b) {
        if (!control || closed.get()) return;
        if (kind==MOVE && outbound.size()>30) return;
        send(packet('I',(byte)kind,(byte)(a>>8),(byte)a,(byte)(b>>8),(byte)b));
    }

    void shortcut(int... keys) {
        for (int vk:keys) event(KEYDOWN,vk,0);
        for (int i=keys.length-1;i>=0;i--) event(KEYUP,keys[i],0);
    }

    public void close() {
        closed.set(true);
        Thread w=writer;
        if (w!=null) w.interrupt();
        discovery.close();
        try { tcp.close(); } catch (IOException ignored) {}
    }
}
