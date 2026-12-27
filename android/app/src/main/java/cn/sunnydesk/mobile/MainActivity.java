package cn.sunnydesk.mobile;

import android.app.*;
import android.content.*;
import android.content.pm.ActivityInfo;
import android.content.res.Configuration;
import android.graphics.*;
import android.graphics.drawable.*;
import android.hardware.input.InputManager;
import android.os.*;
import android.text.*;
import android.text.method.PasswordTransformationMethod;
import android.view.*;
import android.view.inputmethod.*;
import android.widget.*;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import static cn.sunnydesk.mobile.DeskClient.*;

public final class MainActivity extends Activity {
    static final int BLUE=0xff2762e8, INK=0xff192c4a, MUTED=0xff637792, BG=0xfff2f6fd,
            DARK=0xff142039, WHITE=Color.WHITE, MATCH=-1, WRAP=-2;
    private SharedPreferences prefs;
    private PairedDevices paired;
    private TextView forget;
    private FrameLayout root;
    private EditText code,secret,address;
    private TextView status,connect,show,modeLabel,quality,rateButton,monitorButton,hint;
    private final TextView[] tabs=new TextView[3];
    private HorizontalScrollView choices;
    private LinearLayout devices;
    private TextView refresh;
    private LanDiscovery search;
    private Map<String,InetSocketAddress> nearby=Collections.emptyMap();
    private final Runnable repeatSearch=()->scan(false);
    private boolean foreground;
    private int route,level=1;
    // Only approved sessions enter this list. The form owns at most one pending request.
    private final ArrayList<Session> sessions=new ArrayList<>();
    private Session pending,active,recent;
    private boolean overview;
    private TextView returnButton;
    private LinearLayout deviceTabs;
    private DesktopView desktop;
    private PhysicalKeyboard physical;
    private boolean resumed;
    private static final String[] WHEEL_LABELS={"滚轮 · 自动","滚轮 · 兼容","滚轮 · 翻页","滚轮 · 原生"};
    private final InputManager.InputDeviceListener inputDevices=new InputManager.InputDeviceListener() {
        public void onInputDeviceAdded(int id) { if (desktop!=null) desktop.refreshMouse(); }
        public void onInputDeviceChanged(int id) { if (desktop!=null) desktop.refreshMouse(); }
        public void onInputDeviceRemoved(int id) {
            if (desktop!=null) { desktop.cancelTouch(); desktop.refreshMouse(); }
            // An unplugged keyboard may never deliver key-up events.
            if (physical!=null) physical.release();
        }
    };
    private View toolbar,footer;
    private TextView exitFull,latency,fullLatency,wheelButton;
    private int normalOrientation;
    private boolean fullscreen;
    private AlertDialog dialog;
    private long lastBack;
    private int dp(int n) { return Math.round(n*getResources().getDisplayMetrics().density); }
    private LinearLayout line(boolean column) {
        LinearLayout l=new LinearLayout(this);
        l.setOrientation(column?LinearLayout.VERTICAL:LinearLayout.HORIZONTAL);
        if (!column) l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }
    private void pad(View v,int h,int y) { v.setPadding(dp(h),dp(y),dp(h),dp(y)); }
    private void gap(LinearLayout l,int h) { l.addView(new Space(this),1,dp(h)); }
    private void flex(LinearLayout l,View v) { l.addView(v,new LinearLayout.LayoutParams(0,WRAP,1)); }
    private TextView text(String s,int size,int color,boolean bold) {
        TextView v=new TextView(this);
        v.setText(s);
        v.setTextSize(size);
        v.setTextColor(color);
        v.setIncludeFontPadding(false);
        v.setGravity(Gravity.CENTER_VERTICAL);
        if (bold) v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);
        return v;
    }
    private GradientDrawable box(int color,int radius,int border) {
        GradientDrawable d=new GradientDrawable();
        d.setCornerRadius(dp(radius));
        d.setColor(color);
        if (border!=0) d.setStroke(dp(1),border);
        return d;
    }
    private TextView action(String label,int fg,int bg,int size,Runnable callback) {
        TextView v=text(label,size,fg,true);
        v.setGravity(Gravity.CENTER);
        pad(v,12,10);
        v.setBackground(new RippleDrawable(android.content.res.ColorStateList.valueOf(0x265989ec),
                box(bg,11,0),null));
        v.setFocusable(true);
        v.setOnClickListener(x->callback.run());
        return v;
    }
    private EditText input(String hint,int type,int max) {
        EditText v=new EditText(this);
        v.setHint(hint);
        v.setHintTextColor(0xff91a3bb);
        v.setTextColor(INK);
        v.setTextSize(16);
        v.setSingleLine();
        v.setInputType(type);
        v.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});
        v.setBackground(null);
        v.setMinHeight(dp(50));
        v.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        v.setSaveEnabled(false);
        pad(v,13,0);
        return v;
    }
    private LinearLayout field(EditText e) {
        LinearLayout row=line(false);
        row.setBackground(box(0xfff9fbff,11,0xffd7e2f3));
        flex(row,e);
        e.setOnFocusChangeListener((v,yes)->row.setBackground(box(yes?WHITE:0xfff9fbff,11,yes?BLUE:0xffd7e2f3)));
        return row;
    }
    private void label(LinearLayout l,String name) {
        gap(l,18);
        l.addView(text(name,14,INK,true));
        gap(l,8);
    }

    public void onCreate(Bundle state) {
        super.onCreate(state);
        prefs=getSharedPreferences("devices",MODE_PRIVATE);
        paired=new PairedDevices(prefs);
        route=prefs.getInt("route",AUTO);
        level=prefs.getInt("level",1);
        root=new FrameLayout(this) {
            @Override public boolean dispatchKeyEventPreIme(KeyEvent event) {
                // A tablet IME can consume hardware keys before Activity.dispatchKeyEvent.
                return remoteKey(event) || super.dispatchKeyEventPreIme(event);
            }
        };
        root.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(i.getSystemWindowInsetLeft(),i.getSystemWindowInsetTop(),
                    i.getSystemWindowInsetRight(),i.getSystemWindowInsetBottom());
            return i;
        });
        setContentView(root);
        home("");
    }

    private void bars(boolean dark) {
        int color=dark?DARK:BG;
        root.setBackgroundColor(color);
        getWindow().setStatusBarColor(color);
        getWindow().setNavigationBarColor(color);
        getWindow().getDecorView().setSystemUiVisibility(dark?0:
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
    }

    private void home(String message) {
        bars(false);
        root.removeAllViews();
        ScrollView scroll=new ScrollView(this);
        scroll.setFillViewport(true);
        root.addView(scroll,new FrameLayout.LayoutParams(MATCH,MATCH));
        LinearLayout body=line(true);
        body.setFocusableInTouchMode(true);
        pad(body,19,18);
        scroll.addView(body,new ScrollView.LayoutParams(MATCH,WRAP));
        LinearLayout brand=line(false);
        ImageView logo=new ImageView(this);
        logo.setImageResource(R.drawable.logo);
        brand.addView(logo,dp(35),dp(35));
        TextView title=text("晴窗远程",20,INK,true);
        pad(title,10,0);
        brand.addView(title);
        flex(brand,text("SunnyDesk",13,MUTED,false));
        returnButton=action("",BLUE,0xffe2edff,13,this::returnToSessions);
        brand.addView(returnButton);
        updateReturnButton();
        body.addView(brand);
        gap(body,21);
        LinearLayout intro=line(false);
        intro.setBackground(box(0xffe2edff,18,0xffd8e7ff));
        pad(intro,16,11);
        LinearLayout heading=line(true);
        heading.addView(text(sessions.isEmpty()?"连接电脑":"添加电脑",23,INK,true));
        gap(heading,7);
        TextView help=text("打开电脑端晴窗远程\n开启「允许接收协助请求」",13,0xff516c93,false);
        help.setLineSpacing(dp(3),1);
        heading.addView(help);
        flex(intro,heading);
        intro.addView(new DevicesArt(this),dp(104),dp(82));
        body.addView(intro);
        gap(body,16);
        LinearLayout card=line(true);
        pad(card,17,19);
        card.setBackground(box(WHITE,18,0xffe1e9f6));
        body.addView(card);
        LinearLayout routes=line(false);
        routes.setBackground(box(0xffedf2fa,12,0));
        pad(routes,4,4);
        String[] names={"自动发现","指定 IP","自建中继"};
        for (int i=0;i<3;i++) {
            final int index=i;
            tabs[i]=action(names[i],MUTED,WHITE,13,()->switchMode(index));
            pad(tabs[i],1,0);
            routes.addView(tabs[i],new LinearLayout.LayoutParams(0,dp(39),1));
        }
        card.addView(routes);
        modeLabel=text("",12,MUTED,false);
        LinearLayout searchBar=line(false);
        flex(searchBar,modeLabel);
        refresh=action("刷新",BLUE,0,13,()->scan(true));
        searchBar.addView(refresh);
        searchBar.setMinimumHeight(dp(38));
        card.addView(searchBar);
        choices=new HorizontalScrollView(this);
        choices.setHorizontalScrollBarEnabled(false);
        devices=line(false);
        choices.addView(devices);
        card.addView(choices);
        address=input("",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI,260);
        card.addView(field(address));
        label(card,"电脑设备码");
        code=input("请输入 9 位设备码",InputType.TYPE_CLASS_NUMBER,9);
        if (sessions.isEmpty()) code.setText(prefs.getString("code",""));
        code.setImeOptions(EditorInfo.IME_ACTION_NEXT);
        card.addView(field(code));
        label(card,"连接密码");
        secret=input("输入临时密码或自定义密码",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD,65);
        secret.setTypeface(Typeface.DEFAULT);
        secret.setImeOptions(EditorInfo.IME_ACTION_DONE|EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
        secret.setOnEditorActionListener((v,id,e)->{
            if (id==EditorInfo.IME_ACTION_DONE && pending==null) { begin(); return true; }
            return false;
        });
        LinearLayout pass=field(secret);
        show=action("显示",BLUE,0,13,()->{
            boolean masked=secret.getTransformationMethod()!=null;
            secret.setTransformationMethod(masked?null:PasswordTransformationMethod.getInstance());
            secret.setSelection(secret.length());
            show.setText(masked?"隐藏":"显示");
        });
        pass.addView(show);
        card.addView(pass);
        forget=action("已获授权 · 忘记此电脑的配对",BLUE,0,13,()->{
            String id=code.getText().toString();
            if (pending!=null || !paired.has(id)) return;
            dialog=new AlertDialog.Builder(this).setTitle("忘记 "+id+" 的配对？")
                    .setMessage("下次访问需要输入密码并由电脑确认。")
                    .setNegativeButton("取消",null)
                    .setPositiveButton("忘记",(d,w)->{ paired.forget(id); updatePairing(); }).show();
        });
        card.addView(forget);
        code.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s,int start,int count,int after) {}
            public void onTextChanged(CharSequence s,int start,int before,int count) {}
            public void afterTextChanged(Editable value) { updatePairing(); }
        });
        updatePairing();
        gap(card,22);
        connect=action("连接电脑   →",WHITE,BLUE,16,()->{
            if (pending==null) begin(); else cancelPending();
        });
        card.addView(connect,MATCH,dp(51));
        status=text(message,13,MUTED,false);
        status.setGravity(Gravity.CENTER);
        status.setMinHeight(dp(42));
        body.addView(status);
        TextView notice=text("已配对可直接访问   ·   切到后台自动断开",12,MUTED,false);
        notice.setGravity(Gravity.CENTER);
        body.addView(notice);
        switchMode(route);
        body.requestFocus();
    }

    private void updatePairing() {
        boolean saved=paired.has(code.getText().toString());
        forget.setVisibility(saved?View.VISIBLE:View.GONE);
        secret.setHint(saved?"已配对，留空直接连接":"输入临时密码或自定义密码");
    }

    private void switchMode(int next) {
        if (pending!=null) return;
        stopSearch();
        nearby=Collections.emptyMap();
        devices.removeAllViews();
        choices.setVisibility(View.GONE);
        refresh.setVisibility(next==AUTO?View.VISIBLE:View.GONE);
        route=next;
        for (int i=0;i<3;i++) {
            tabs[i].setTextColor(i==next?BLUE:MUTED);
            tabs[i].setBackground(box(i==next?WHITE:0,9,0));
            tabs[i].setSelected(i==next);
        }
        ((View)address.getParent()).setVisibility(next==AUTO?View.GONE:View.VISIBLE);
        modeLabel.setText(next==AUTO?"手机和电脑需连接同一局域网":
                next==DIRECT?"输入电脑的 IPv4 地址，默认端口 47069":"与电脑端填写同一中继，默认端口 47071");
        address.setHint(next==DIRECT?"例如 192.168.1.20":"中继域名或 IP:端口");
        address.setText(next==DIRECT && !sessions.isEmpty()?"":prefs.getString("address"+next,""));
        scan(true);
    }

    private void stopSearch() {
        root.removeCallbacks(repeatSearch);
        if (search!=null) search.close();
        search=null;
    }

    private void scan(boolean manual) {
        if (route!=AUTO || pending!=null || active!=null || overview || !foreground) return;
        stopSearch();
        if (manual) modeLabel.setText("正在查找局域网电脑…");
        LanDiscovery active=new LanDiscovery();
        search=active;
        new Thread(()->{
            try {
                Map<String,InetSocketAddress> found=active.search(WifiPath.find(this),null);
                runOnUiThread(()->finishScan(active,found));
            } catch (IOException | SecurityException e) {
                runOnUiThread(()->finishScan(active,null));
            }
        },"SunnyDesk-discover").start();
    }

    private void finishScan(LanDiscovery active,Map<String,InetSocketAddress> found) {
        if (search!=active) return;
        search=null;
        nearby=found==null?Collections.emptyMap():new LinkedHashMap<>(found);
        if (found!=null) for (Session s:sessions) nearby.remove(s.id);
        devices.removeAllViews();
        choices.setVisibility(nearby.isEmpty()?View.GONE:View.VISIBLE);
        if (nearby.isEmpty()) {
            modeLabel.setText(found==null?"请检查 Wi-Fi 和本地网络权限":
                    sessions.isEmpty()?"未发现电脑，请检查同一 Wi-Fi 和电脑端版本":"未发现其他空闲电脑，可刷新或指定 IP");
        } else {
            modeLabel.setText("发现 "+nearby.size()+" 台电脑，点选设备");
            if (nearby.size()==1 && code.length()==0 && !code.hasFocus())
                code.setText(nearby.keySet().iterator().next());
            for (String id:nearby.keySet()) {
                String ip=nearby.get(id).getAddress().getHostAddress();
                TextView item=action(id.substring(0,3)+" "+id.substring(3,6)+" "+id.substring(6)+"\n"+ip,
                        BLUE,0xffeaf2ff,14,()->{
                            if (pending!=null) return;
                            code.setText(id);
                            secret.requestFocus();
                            getSystemService(InputMethodManager.class).showSoftInput(secret,InputMethodManager.SHOW_IMPLICIT);
                        });
                pad(item,14,7);
                devices.addView(item);
                devices.addView(new Space(this),dp(8),1);
            }
        }
        root.postDelayed(repeatSearch,8500);
    }

    private void busy(boolean active,String msg) {
        for (View v:new View[]{code,secret,address,show,forget,refresh,tabs[0],tabs[1],tabs[2]}) v.setEnabled(!active);
        status.setText(msg);
        status.setTextColor(active?BLUE:0xffb24738);
        connect.setText(active?"取消连接":"连接电脑   →");
    }
    private void begin() {
        if (pending!=null || active!=null || overview || !foreground) return;
        String id=code.getText().toString().replaceAll("[ -]","");
        String pw=DeskClient.connectionPassword(secret.getText().toString());
        String addr=address.getText().toString().trim();
        if (!id.matches("[1-9][0-9]{8}")) { busy(false,"请填写电脑端的 9 位设备码"); return; }
        for (Session s:sessions) if (s.id.equals(id)) {
            busy(false,"这台电脑已连接，请从设备总览中选择");
            return;
        }
        if (pw.isEmpty() && (secret.length()!=0 || !paired.has(id))) {
            busy(false,"请输入 10 位临时密码或 12–64 位自定义密码"); return;
        }
        try { if (route!=AUTO) DeskClient.endpoint(addr,route); }
        catch (IOException e) { busy(false,e.getMessage()); return; }
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(secret.getWindowToken(),0);
        prefs.edit().putString("code",id).putInt("route",route).putString("address"+route,addr).apply();
        secret.setText("");
        secret.setTransformationMethod(PasswordTransformationMethod.getInstance());
        show.setText("显示");
        busy(true,"正在连接…");
        stopSearch();
        pending=new Session(id,pw,addr);
        new Thread(pending.owner,"SunnyDesk-receive").start();
    }

    private final class Session implements DeskClient.Listener {
        final String id;
        final DeskClient owner;
        boolean control,closed;
        int qualityLevel=level,ms=-1;
        int monitors,monitor,pendingMonitor=-1,rate=30;
        Bitmap image;
        int cursorX,cursorY;
        ImageView preview;
        TextView delay;
        final Runnable expire=()->{ ms=-1; displayLatency(this); };

        // The receiver reads this flag. All view and session state stays on the UI thread.
        volatile boolean focused;
        private long nextPreview;

        Session(String id,String password,String addr) {
            this.id=id;
            owner=new DeskClient(id,password,route,addr,this,
                    route==AUTO?WifiPath.find(MainActivity.this):null,nearby.get(id),paired);
        }

        void post(Runnable work) { runOnUiThread(()->{ if (!closed) work.run(); }); }
        public void status(String msg) {
            post(()->{
                if (pending!=this) return;
                status.setText(msg);
                if (msg.startsWith("核对码 ")) connect.setText(msg.substring(0,10)+" · 取消连接");
            });
        }
        public void connected(boolean allowed) {
            post(()->{
                if (pending!=this) return;
                pending=null;
                control=allowed;
                sessions.add(this);
                remote(this);
            });
        }
        public void display(int count,int index,int fps) {
            post(()->{
                monitors=count;
                monitor=index;
                if (pendingMonitor==index) pendingMonitor=-1;
                if (active==this) updateTools(this);
            });
        }
        public void latency(int value) {
            post(()->{
                ms=value;
                displayLatency(this);
                root.removeCallbacks(expire);
                root.postDelayed(expire,4000);
            });
        }
        public void ended(String reason) { post(()->disconnect(this,reason)); }

        public void frame(byte[] data) throws IOException {
            // Keep ACK order and the host's latency measurement intact. Only decode
            // a small preview four times per second for non-selected desktops.
            boolean previewOnly=!focused;
            long now=SystemClock.elapsedRealtime();
            if (previewOnly && now<nextPreview) {
                post(owner::acknowledge);
                return;
            }
            BitmapFactory.Options opt=new BitmapFactory.Options();
            opt.inJustDecodeBounds=true;
            BitmapFactory.decodeByteArray(data,4,data.length-4,opt);
            if (opt.outWidth<1 || opt.outHeight<1 || opt.outWidth>2560 || opt.outHeight>2560 ||
                    !"image/jpeg".equals(opt.outMimeType)) throw new IOException();
            opt.inJustDecodeBounds=false;
            opt.inPreferredConfig=Bitmap.Config.RGB_565;
            if (previewOnly) {
                nextPreview=now+250;
                opt.inSampleSize=1;
                while (Math.max(opt.outWidth,opt.outHeight)/opt.inSampleSize>640)
                    opt.inSampleSize*=2;
            }
            Bitmap bmp=BitmapFactory.decodeByteArray(data,4,data.length-4,opt);
            if (bmp==null) throw new IOException();
            int x=((data[0]&255)<<8)|(data[1]&255),y=((data[2]&255)<<8)|(data[3]&255);
            post(()->{
                if (pendingMonitor>=0) { owner.acknowledge(); return; }
                image=bmp;
                cursorX=x;
                cursorY=y;
                if (active==this) desktop.show(bmp,x,y);
                if (preview!=null) preview.setImageBitmap(bmp);
                owner.acknowledge();
            });
        }

        void close() {
            closed=true;
            root.removeCallbacks(expire);
            preview=null;
            delay=null;
            image=null;
            owner.close();
        }
    }

    private void updateReturnButton() {
        returnButton.setVisibility(sessions.isEmpty()?View.GONE:View.VISIBLE);
        returnButton.setText("已连接 "+sessions.size()+" 台");
    }

    private void cancelPending() {
        if (pending!=null) disconnect(pending,"连接已取消");
    }

    private void returnToSessions() {
        cancelPending();
        if (sessions.size()==1) remote(sessions.get(0));
        else if (!sessions.isEmpty()) showOverview();
    }

    private boolean remoteKey(KeyEvent event) {
        if (physical==null || !resumed || !hasWindowFocus() || active==null || active.closed ||
                !active.control || active.image==null || active.pendingMonitor>=0 ||
                (dialog!=null && dialog.isShowing()) || getCurrentFocus() instanceof EditText ||
                (event.getFlags()&KeyEvent.FLAG_SOFT_KEYBOARD)!=0) return false;
        if (!event.isFromSource(InputDevice.SOURCE_KEYBOARD)) {
            // A keyboard's arrow cluster can be reported as a directional pad.
            InputDevice device=event.getDevice();
            if (!event.isFromSource(InputDevice.SOURCE_DPAD) || device==null ||
                    device.getKeyboardType()!=InputDevice.KEYBOARD_TYPE_ALPHABETIC) return false;
        }
        return physical.handle(event.getKeyCode(),event.getAction(),event.getRepeatCount(),
                event.getMetaState(),event.isCanceled());
    }

    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        return remoteKey(event) || super.dispatchKeyEvent(event);
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (!focused) releaseInput();
    }

    private void releaseInput() {
        if (physical!=null) physical.release();
        if (desktop!=null) {
            desktop.cancelTouch();
            active.owner.event(RELEASE,0,0);
        }
    }

    private void leavePage() {
        stopSearch();
        if (fullscreen) setFull(false);
        if (dialog!=null) { dialog.dismiss(); dialog=null; }
        releaseInput();
        physical=null;
        if (active!=null) {
            active.focused=false;
            active.owner.quality(0);
            active.owner.rate(15);
            active=null;
        }
        if (overview) for (Session s:sessions) {
            s.preview=null;
            s.delay=null;
        }
        overview=false;
        lastBack=0;
        desktop=null;
        deviceTabs=null;
        toolbar=footer=exitFull=hint=quality=monitorButton=rateButton=latency=fullLatency=wheelButton=null;
        secret.setText("");
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(root.getWindowToken(),0);
        root.removeAllViews();
    }

    private void addDevice() {
        leavePage();
        home("");
    }

    private void disconnect(Session s,String msg) {
        if (s==pending) {
            pending=null;
            s.close();
            busy(false,msg);
            updatePairing();
            scan(false);
            return;
        }
        if (!sessions.remove(s)) return;
        boolean selected=active==s;
        boolean lastPage=sessions.isEmpty() && (selected || overview);
        if (selected || lastPage) leavePage();
        s.close();
        if (recent==s) recent=null;
        if (lastPage) {
            home(msg);
            return;
        }
        if (selected || overview) showOverview();
        else if (active!=null) refreshTabs();
        else updateReturnButton();
        Toast.makeText(this,s.id+" · "+msg,Toast.LENGTH_SHORT).show();
    }

    private void disconnectAll(String msg) {
        leavePage();
        if (pending!=null) pending.close();
        pending=recent=null;
        for (Session s:sessions) s.close();
        sessions.clear();
        if (!isFinishing() && !isDestroyed()) home(msg);
    }

    private void confirmDisconnectAll() {
        dialog=new AlertDialog.Builder(this)
                .setTitle("断开全部 "+sessions.size()+" 台电脑？")
                .setMessage("未配对的电脑重新连接时需要密码和确认。")
                .setNegativeButton("取消",null)
                .setPositiveButton("全部断开",(d,which)->disconnectAll("已断开全部连接"))
                .show();
    }

    private void showOverview() {
        if (sessions.isEmpty()) return;
        leavePage();
        overview=true;
        bars(false);
        LinearLayout page=line(true);
        page.setKeepScreenOn(true);
        root.addView(page,new FrameLayout.LayoutParams(MATCH,MATCH));
        LinearLayout top=line(false);
        pad(top,16,12);
        flex(top,text("设备总览 · "+sessions.size(),20,INK,true));
        if (sessions.size()>1)
            top.addView(action("全部断开",0xffb53744,0,13,this::confirmDisconnectAll));
        top.addView(action("＋ 添加",WHITE,BLUE,14,this::addDevice));
        page.addView(top);
        TextView help=text("点按画面切换设备，预览时不会发送键鼠操作",13,MUTED,false);
        pad(help,16,4);
        page.addView(help);
        ScrollView scroll=new ScrollView(this);
        page.addView(scroll,new LinearLayout.LayoutParams(MATCH,0,1));
        LinearLayout grid=line(true);
        pad(grid,8,4);
        scroll.addView(grid);
        int columns=Math.max(1,getResources().getConfiguration().screenWidthDp/300);
        columns=Math.min(columns,sessions.size());
        for (int i=0;i<sessions.size();i+=columns) {
            LinearLayout row=line(false);
            grid.addView(row);
            for (int j=0;j<columns;j++) {
                int index=i+j;
                View item=index<sessions.size()?previewCard(sessions.get(index)):new Space(this);
                LinearLayout.LayoutParams cell=new LinearLayout.LayoutParams(0,WRAP,1);
                cell.setMargins(dp(6),dp(6),dp(6),dp(6));
                row.addView(item,cell);
            }
        }
    }

    private View previewCard(Session s) {
        LinearLayout card=line(true);
        card.setBackground(box(DARK,14,0));
        pad(card,10,8);
        LinearLayout info=line(false);
        flex(info,text(s.id,16,WHITE,true));
        s.delay=text("",12,WHITE,true);
        info.addView(s.delay);
        displayLatency(s);
        card.addView(info);
        gap(card,8);
        s.preview=new ImageView(this) {
            protected void onMeasure(int w,int h) {
                int width=MeasureSpec.getSize(w);
                setMeasuredDimension(width,width*9/16);
            }
        };
        s.preview.setContentDescription("切换到 "+s.id);
        s.preview.setBackgroundColor(0xff0d1526);
        s.preview.setScaleType(ImageView.ScaleType.FIT_CENTER);
        s.preview.setImageBitmap(s.image);
        s.preview.setOnClickListener(v->remote(s));
        card.addView(s.preview,MATCH,WRAP);
        gap(card,6);
        LinearLayout bottom=line(false);
        flex(bottom,action(s.control?"进入控制":"仅观看",0xffc5dbff,0xff263958,14,()->remote(s)));
        bottom.addView(action("断开",0xffffa4ad,0,13,()->disconnect(s,"已断开连接")));
        card.addView(bottom);
        return card;
    }

    private void refreshTabs() {
        deviceTabs.removeAllViews();
        HorizontalScrollView strip=(HorizontalScrollView)deviceTabs.getParent();
        strip.setVisibility(sessions.size()>1?View.VISIBLE:View.GONE);
        for (Session s:sessions) {
            TextView tab=action(s.id,s==active?WHITE:0xffc5dbff,s==active?BLUE:0xff263958,13,()->remote(s));
            pad(tab,12,8);
            tab.setSelected(s==active);
            deviceTabs.addView(tab);
            deviceTabs.addView(new Space(this),dp(6),1);
            if (s==active) strip.post(()->strip.scrollTo(Math.max(0,tab.getRight()-strip.getWidth()+dp(10)),0));
        }
    }

    private static final String[] LEVELS={"流畅","均衡","高清"};
    private void remote(Session s) {
        if (s.closed || s==active) return;
        leavePage();
        active=recent=s;
        s.focused=true;
        DeskClient client=s.owner;
        boolean control=s.control;
        bars(true);
        LinearLayout page=line(true);
        root.addView(page,new FrameLayout.LayoutParams(MATCH,MATCH));
        LinearLayout header=line(true);
        toolbar=header;
        page.addView(header);
        LinearLayout top=line(false);
        header.addView(top);
        pad(top,10,5);
        LinearLayout info=line(true);
        info.addView(text(s.id+(control?"   控制":"   仅观看"),14,WHITE,true));
        gap(info,2);
        latency=text("",12,WHITE,true);
        info.addView(latency);
        flex(top,info);
        top.addView(action("总览",0xffc5dbff,0xff233756,13,this::showOverview));
        top.addView(new Space(this),dp(5),1);
        top.addView(action("＋ 添加",WHITE,BLUE,13,this::addDevice));
        top.addView(new Space(this),dp(5),1);
        top.addView(action("断开",WHITE,0xffcb4352,13,()->disconnect(s,"已断开连接")));
        HorizontalScrollView strip=new HorizontalScrollView(this);
        strip.setHorizontalScrollBarEnabled(false);
        header.addView(strip);
        deviceTabs=line(false);
        pad(deviceTabs,10,5);
        strip.addView(deviceTabs);
        refreshTabs();
        desktop=new DesktopView(this,client,control);
        if (s.image!=null) desktop.show(s.image,s.cursorX,s.cursorY);
        page.addView(desktop,new LinearLayout.LayoutParams(MATCH,0,1));
        if (control) {
            physical=new PhysicalKeyboard((vk,down)->client.event(down?KEYDOWN:KEYUP,vk,0));
            desktop.setFocusableInTouchMode(true);
            desktop.requestFocus();
        }
        hint=text(control?"轻点左击 · 长按右击 · 双指上下滚动 · 捏合缩放":"双指缩放和平移 · 电脑端仅允许观看",12,0xffa9bcdb,false);
        hint.setGravity(Gravity.CENTER);
        pad(hint,4,9);
        page.addView(hint);
        adjustHint();
        HorizontalScrollView tools=new HorizontalScrollView(this);
        footer=tools;
        tools.setHorizontalScrollBarEnabled(false);
        LinearLayout row=line(false);
        pad(row,6,6);
        tools.addView(row);
        tool(row,"全屏",()->setFull(true));
        if (control) {
            int mode=prefs.getInt("wheelMode",RemotePointer.AUTO);
            desktop.wheelSettings(mode,prefs.getBoolean("reverseSwipe",false));
            wheelButton=action(WHEEL_LABELS[mode],WHITE,0xff263958,13,()->wheelOptions(s));
            row.addView(wheelButton,WRAP,dp(42));
        }
        quality=action(LEVELS[s.qualityLevel],0xffc5dbff,0xff233756,13,()->{
            s.qualityLevel=(s.qualityLevel+1)%3;
            level=s.qualityLevel;
            prefs.edit().putInt("level",level).apply();
            quality.setText(LEVELS[level]);
            client.quality(level);
        });
        row.addView(quality,WRAP,dp(42));
        rateButton=action("",WHITE,0xff263958,13,()->{
            s.rate=s.rate==15?30:s.rate==30?60:15;
            client.rate(s.rate);
            updateTools(s);
        });
        row.addView(rateButton,WRAP,dp(42));
        monitorButton=action("",WHITE,0xff263958,13,()->{
            if (s.pendingMonitor>=0 || s.monitors<2) return;
            releaseInput();
            desktop.clearFrame();
            s.image=null;
            s.pendingMonitor=(s.monitor+1)%s.monitors;
            client.monitor(s.pendingMonitor);
            updateTools(s);
        });
        row.addView(monitorButton,WRAP,dp(42));
        updateTools(s);
        if (control) {
            tool(row,"软键盘",()->keyboard(s));
            tool(row,"↑ 滚轮",()->client.event(WHEEL,32768+240,0));
            tool(row,"↓ 滚轮",()->client.event(WHEEL,32768-240,0));
        }
        tool(row,"适应",desktop::fit);
        if (control) {
            tool(row,"回车",()->client.shortcut(13));
            tool(row,"退格",()->client.shortcut(8));
            tool(row,"Esc",()->client.shortcut(27));
            tool(row,"Tab",()->client.shortcut(9));
        }
        page.addView(tools);
        exitFull=action("退出全屏",WHITE,0xb0263958,12,()->setFull(false));
        exitFull.setVisibility(View.GONE);
        FrameLayout.LayoutParams exitParams=new FrameLayout.LayoutParams(WRAP,WRAP,Gravity.TOP|Gravity.END);
        exitParams.setMargins(dp(8),dp(8),dp(8),dp(8));
        root.addView(exitFull,exitParams);
        fullLatency=text("",12,WHITE,true);
        fullLatency.setBackground(box(0xd9142039,10,0));
        pad(fullLatency,10,7);
        fullLatency.setVisibility(View.GONE);
        FrameLayout.LayoutParams badge=new FrameLayout.LayoutParams(WRAP,WRAP,Gravity.TOP|Gravity.START);
        badge.setMargins(dp(8),dp(8),dp(8),dp(8));
        root.addView(fullLatency,badge);
        displayLatency(s);
        client.quality(s.qualityLevel);
        client.rate(s.rate);
    }

    private void updateTools(Session s) {
        rateButton.setVisibility(s.monitors>0?View.VISIBLE:View.GONE);
        rateButton.setText(s.rate+" FPS");
        monitorButton.setVisibility(s.monitors>1?View.VISIBLE:View.GONE);
        monitorButton.setEnabled(s.pendingMonitor<0);
        monitorButton.setText(s.pendingMonitor>=0?"切换中…":"切屏 "+(s.monitor+1)+"/"+s.monitors);
    }

    private void displayLatency(Session s) {
        int ms=s.ms;
        String value=ms<0?"—":ms==0?"<1":Integer.toString(ms);
        int color=ms<0?0xffb7c7dd:ms<100?0xff7de4bc:ms<250?0xffffd078:0xffff909d;
        String label="延迟 "+value+" ms";
        if (s.delay!=null) {
            s.delay.setText(label);
            s.delay.setTextColor(color);
        }
        if (active==s) {
            latency.setText(label);
            latency.setTextColor(color);
            fullLatency.setText(s.id+"   "+label);
            fullLatency.setTextColor(color);
        }
    }

    private void setFull(boolean on) {
        if (on==fullscreen) return;
        if (on) normalOrientation=getRequestedOrientation();
        fullscreen=on;
        releaseInput();
        toolbar.setVisibility(on?View.GONE:View.VISIBLE);
        footer.setVisibility(on?View.GONE:View.VISIBLE);
        exitFull.setVisibility(on?View.VISIBLE:View.GONE);
        fullLatency.setVisibility(on?View.VISIBLE:View.GONE);
        adjustHint();
        updateSystemBars();
        setRequestedOrientation(on?ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE:normalOrientation);
    }

    private void updateSystemBars() {
        int flags=View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY|View.SYSTEM_UI_FLAG_FULLSCREEN|
                View.SYSTEM_UI_FLAG_HIDE_NAVIGATION;
        getWindow().getDecorView().setSystemUiVisibility(fullscreen?flags:0);
    }

    private void tool(LinearLayout row,String s,Runnable r) {
        LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(WRAP,dp(42));
        params.setMargins(dp(3),0,dp(3),0);
        row.addView(action(s,WHITE,0xff263958,13,r),params);
    }

    private void adjustHint() {
        if (hint!=null) hint.setVisibility(fullscreen || getResources().getConfiguration().orientation==
                Configuration.ORIENTATION_LANDSCAPE?View.GONE:View.VISIBLE);
    }
    public void onConfigurationChanged(Configuration cfg) {
        super.onConfigurationChanged(cfg);
        adjustHint();
        if (overview) showOverview();
        if (fullscreen) updateSystemBars();
    }

    private void wheelOptions(Session target) {
        if (active!=target || !target.control) return;
        releaseInput();
        String[] choices={"自动 · 接鼠标时识别模拟滑动","兼容 · 上下拖动也按滚轮处理",
                "翻页 · 向当前窗口发送 PgUp / PgDn","原生 · 保留单指拖动"};
        CheckBox reverse=new CheckBox(this);
        reverse.setText("反转模拟滑动方向");
        reverse.setChecked(prefs.getBoolean("reverseSwipe",false));
        dialog=new AlertDialog.Builder(this).setTitle("鼠标滚轮")
                .setSingleChoiceItems(choices,prefs.getInt("wheelMode",RemotePointer.AUTO),null)
                .setView(reverse)
                .setNegativeButton("取消",null)
                .setPositiveButton("应用",(d,which)->{
                    if (active!=target) return;
                    int mode=((AlertDialog)d).getListView().getCheckedItemPosition();
                    if (mode<0 || mode>=WHEEL_LABELS.length) return;
                    prefs.edit().putInt("wheelMode",mode).putBoolean("reverseSwipe",reverse.isChecked()).apply();
                    desktop.wheelSettings(mode,reverse.isChecked());
                    wheelButton.setText(WHEEL_LABELS[mode]);
                }).show();
    }

    private void keyboard(Session target) {
        if (active!=target || !target.control) return;
        releaseInput();
        DeskClient client=target.owner;
        LinearLayout box=line(true);
        pad(box,16,14);
        EditText entry=input("输入英文、数字或符号", InputType.TYPE_CLASS_TEXT|
                InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS,48);
        entry.setImeOptions(EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING|EditorInfo.IME_ACTION_SEND);
        box.addView(field(entry));
        gap(box,8);
        TextView description=text("使用实体键盘请关闭此窗口，直接在远程画面打字。此处限 48 个半角字符，请将电脑切换到英文输入法。",12,MUTED,false);
        box.addView(description);
        gap(box,10);
        LinearLayout shortcuts=line(false);
        String[] names={"全选","复制","粘贴","撤销"};
        int[] codes={65,67,86,90};
        for (int i=0;i<4;i++) {
            int vk=codes[i];
            flex(shortcuts,action(names[i],BLUE,0xffedf4ff,13,()->client.shortcut(17,vk)));
        }
        box.addView(shortcuts);
        gap(box,8);
        LinearLayout special=line(false);
        String[] labels={"←","↑","↓","→","回车"};
        int[] vks={37,38,40,39,13};
        for (int i=0;i<vks.length;i++) {
            int vk=vks[i];
            TextView key=action(labels[i],BLUE,0xffedf4ff,14,()->client.shortcut(vk));
            pad(key,0,9);
            flex(special,key);
        }
        box.addView(special);
        gap(box,12);
        Runnable commit=()->{
            if (active!=target) return;
            String s=entry.getText().toString();
            if (!s.matches("[ -~]+")) {
                description.setText("当前支持英文、数字和半角符号");
                description.setTextColor(0xffc14050);
                return;
            }
            for (char c:s.toCharArray()) type(client,c);
            entry.setText("");
            dialog.dismiss();
        };
        entry.setOnEditorActionListener((v,id,event)->{
            if (id==EditorInfo.IME_ACTION_SEND) { commit.run(); return true; }
            return false;
        });
        box.addView(action("发送按键",WHITE,BLUE,15,commit));
        ScrollView panel=new ScrollView(this);
        panel.addView(box);
        dialog=new AlertDialog.Builder(this).setView(panel).create();
        dialog.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE|
                WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        dialog.show();
        entry.requestFocus();
    }

    private void type(DeskClient client,char c) {
        String plain="0123456789;=,-./"+"\u0060"+"[\\]' ";
        String shifted=")!@#$%^&*(:+<_>?~{|}\"";
        int[] vk={48,49,50,51,52,53,54,55,56,57,186,187,188,189,190,191,192,219,220,221,222,32};
        if (c>='A' && c<='Z') client.shortcut(16,(int)c);
        else if (c>='a' && c<='z') client.shortcut(Character.toUpperCase(c));
        else if (plain.indexOf(c)>=0) client.shortcut(vk[plain.indexOf(c)]);
        else if (shifted.indexOf(c)>=0) client.shortcut(16,vk[shifted.indexOf(c)]);
    }

    public void onBackPressed() {
        if (fullscreen) { setFull(false); return; }
        if (pending!=null) { cancelPending(); return; }
        if (sessions.isEmpty()) { super.onBackPressed(); return; }
        if (overview) {
            remote(recent!=null?recent:sessions.get(0));
            return;
        }
        if (active==null) { returnToSessions(); return; }
        if (sessions.size()>1) { showOverview(); return; }
        long now=SystemClock.elapsedRealtime();
        if (lastBack==0 || now-lastBack>2000) {
            lastBack=now;
            Toast.makeText(this,"再按一次返回键断开连接",Toast.LENGTH_SHORT).show();
        } else disconnect(active,"已断开连接");
    }

    @Override protected void onResume() {
        super.onResume();
        resumed=true;
    }
    protected void onPause() {
        resumed=false;
        releaseInput();
        super.onPause();
    }
    protected void onStart() {
        super.onStart();
        getSystemService(InputManager.class).registerInputDeviceListener(inputDevices,null);
        foreground=true;
        scan(true);
    }
    protected void onStop() {
        getSystemService(InputManager.class).unregisterInputDeviceListener(inputDevices);
        foreground=false;
        stopSearch();
        if (pending!=null || !sessions.isEmpty()) disconnectAll("切到后台，已断开全部连接");
        super.onStop();
    }
    protected void onDestroy() {
        stopSearch();
        if (pending!=null || !sessions.isEmpty()) disconnectAll("");
        super.onDestroy();
    }
}
