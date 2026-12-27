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
    interface Trust {
        String identity();
        String load(String code) throws Exception;
        void save(String code, String credential) throws Exception;
    }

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
    private final Trust trust;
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
        this(code,pass,route,address,listener,null,null,null);
    }

    DeskClient(String code,String pass,int route,String address,Listener listener,
               LanDiscovery.Path wifi,InetSocketAddress nearby,Trust trust) {
        this.trust=trust;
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
            boolean paired=password.length==0;
            if (paired) {
                error="配对凭据不可用，请输入密码重新连接";
                listener.status("正在验证设备授权…");
                String credential=trust.load(code);
                if (!credential.matches("[a-f0-9]{96}")) throw new IOException();
                OutputStream raw=tcp.getOutputStream();
                raw.write(Pairing.ascii("T"+credential.substring(0,32)));
                raw.flush();
                byte[] key=Pairing.ascii("trusted/"+credential.substring(32));
                try { handshake(key,true); } finally { Arrays.fill(key,(byte)0); }
            } else {
                error="验证失败，请核对电脑设备码和连接密码";
                listener.status("正在验证连接密码…");
                handshake(password,false);
            }
        } catch (Exception e) {
            if (closed.get()) error="已断开连接";
        } finally {
            Arrays.fill(password,(byte)0);
            close();
            listener.ended(error);
        }
    }

    private void handshake(byte[] key,boolean paired) throws Exception {
        TlsClientProtocol tls=Pairing.connect(tcp,code,key,trust!=null);
        Arrays.fill(key,(byte)0);
        OutputStream out=tls.getOutputStream();
        DataInputStream in=new DataInputStream(new BufferedInputStream(tls.getInputStream(),32768));
        out.write(packet('R'));
        out.flush();
        byte[] pin=receive(in,'W',6);
        if (pin.length!=0) {
            String digits=new String(pin,StandardCharsets.US_ASCII);
            if (paired || !digits.matches("[0-9]{6}")) throw new IOException();
            if (trust==null) throw new IOException();
            String identity=trust.identity();
            out.write(packet('J',Pairing.ascii(identity)));
            out.flush();
            listener.status("核对码 "+digits+" · 等待电脑端确认");
        } else listener.status("验证通过，等待电脑端响应…");
        tcp.setSoTimeout(38000);
        error="电脑已拒绝请求或确认超时";
        int response=in.readUnsignedByte();
        if (response=='T' && pin.length==6 && trust!=null) {
            error="无法安全保存配对凭据，请重新连接";
            if (in.readInt()!=96) throw new IOException();
            byte[] token=new byte[96];
            in.readFully(token);
            String value=new String(token,StandardCharsets.US_ASCII);
            if (!value.matches("[a-f0-9]{96}")) throw new IOException();
            trust.save(code,value);
            out.write(packet('S'));
            out.flush();
            response=in.readUnsignedByte();
            error="电脑未能确认授权，请输入密码重新连接";
        }
        if (response!='Y') throw new IOException();
        int len=in.readInt();
        if (len!=4 && len!=7) throw new IOException();
        byte[] permission=new byte[len];
        in.readFully(permission);
        String mode=new String(permission,StandardCharsets.US_ASCII);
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

    private static byte[] inputPacket(int kind,int a,int b) {
        return packet('I',(byte)kind,(byte)(a>>8),(byte)a,(byte)(b>>8),(byte)b);
    }

    void event(int kind,int a,int b) {
        if (!control || closed.get()) return;
        if (kind==MOVE && outbound.size()>30) return;
        send(inputPacket(kind,a,b));
    }

    void scrollAt(int x,int y,int delta,boolean page) {
        if (!control || closed.get() || delta==0) return;
        if (page) {
            shortcut(delta>0?0x21:0x22);
            return;
        }
        // Queue both packets together so MOVE throttling cannot redirect a scroll.
        byte[] move=inputPacket(MOVE,x,y), wheel=inputPacket(WHEEL,32768+delta,0);
        send(ByteBuffer.allocate(move.length+wheel.length).put(move).put(wheel).array());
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
