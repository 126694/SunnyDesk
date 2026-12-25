package cn.sunnydesk.mobile;

import android.content.Context;
import android.net.*;
import java.net.*;
import java.io.IOException;
import java.util.*;

/** Keep LAN datagrams and their TCP connection on the same Wi-Fi network, even with mobile data. */
final class WifiPath implements LanDiscovery.Path {
    private final Network wifi;
    private final List<InetAddress> targets=new ArrayList<>();

    private WifiPath(Network network, LinkProperties properties) {
        wifi=network;
        for (LinkAddress address:properties.getLinkAddresses()) {
            int bits=address.getPrefixLength();
            if (!(address.getAddress() instanceof Inet4Address) || bits<1 || bits>30) continue;
            byte[] bytes=address.getAddress().getAddress();
            for (int bit=bits;bit<32;bit++) bytes[bit/8]|=(byte)(128>>(bit%8));
            try { targets.add(InetAddress.getByAddress(bytes)); }
            catch (UnknownHostException ignored) {}
        }
    }

    static WifiPath find(Context context) {
        ConnectivityManager cm=context.getSystemService(ConnectivityManager.class);
        try {
            for (Network net:cm.getAllNetworks()) {
                NetworkCapabilities caps=cm.getNetworkCapabilities(net);
                if (caps==null || !caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                        || !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)) continue;
                LinkProperties properties=cm.getLinkProperties(net);
                if (properties==null) continue;
                WifiPath path=new WifiPath(net,properties);
                if (!path.targets.isEmpty()) return path;
            }
        } catch (SecurityException ignored) {}
        return null;
    }

    public void bind(DatagramSocket socket) throws IOException { wifi.bindSocket(socket); }
    public void bind(Socket socket) throws IOException { wifi.bindSocket(socket); }
    public Collection<InetAddress> broadcasts() { return targets; }
}
