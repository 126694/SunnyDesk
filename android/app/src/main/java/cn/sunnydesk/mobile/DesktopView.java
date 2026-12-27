package cn.sunnydesk.mobile;

import android.content.Context;
import android.graphics.*;
import android.view.*;
import static cn.sunnydesk.mobile.DeskClient.*;

/** The same transform is used for drawing and for inverse mapping every touch. */
final class DesktopView extends View {
    private final DeskClient link;
    private final boolean control;
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    private final RectF desktop=new RectF();
    private final RemotePointer pointer=new RemotePointer();
    private int wheelMode;
    private boolean mouseAttached,reverseSwipe;
    private final float dp,slop;
    private Bitmap frame;
    private int cursorX,cursorY;
    private float zoom=1, offsetX,offsetY;
    private float startX,startY,lastSpan,lastX,lastY;
    private boolean pressing,dragging,multi;
    private final TwoFinger gesture=new TwoFinger();
    private boolean threeFingers;
    private final Runnable longPress=()->rightClick();

    DesktopView(Context context,DeskClient link,boolean allowed) {
        super(context);
        this.link=link;
        control=allowed;
        dp=getResources().getDisplayMetrics().density;
        slop=ViewConfiguration.get(context).getScaledTouchSlop();
        setBackgroundColor(0xff0d1526);
        setContentDescription("电脑桌面");
        setKeepScreenOn(true);
        refreshMouse();
    }

    void refreshMouse() {
        mouseAttached=false;
        for (int id:InputDevice.getDeviceIds()) {
            InputDevice device=InputDevice.getDevice(id);
            if (device!=null && !device.isVirtual() && (device.supportsSource(InputDevice.SOURCE_MOUSE)
                    || device.supportsSource(InputDevice.SOURCE_TOUCHPAD))) {
                mouseAttached=true;
                break;
            }
        }
    }

    void wheelSettings(int mode,boolean reverse) {
        cancelTouch();
        wheelMode=mode;
        reverseSwipe=reverse;
    }

    void show(Bitmap image,int x,int y) {
        frame=image;
        cursorX=x;
        cursorY=y;
        layoutFrame();
        invalidate();
    }

    void clearFrame() {
        cancelTouch();
        frame=null;
        fit();
    }

    void fit() {
        zoom=1;
        offsetX=offsetY=0;
        layoutFrame();
        invalidate();
    }

    protected void onSizeChanged(int w,int h,int oldW,int oldH) { cancelTouch(); fit(); }

    private void layoutFrame() {
        if (frame==null) return;
        float scale=zoom*Math.min((float)getWidth()/frame.getWidth(),(float)getHeight()/frame.getHeight());
        float w=frame.getWidth()*scale, h=frame.getHeight()*scale;
        float edgeX=Math.max(0,(w-getWidth())/2),edgeY=Math.max(0,(h-getHeight())/2);
        offsetX=Math.min(edgeX,Math.max(-edgeX,offsetX));
        offsetY=Math.min(edgeY,Math.max(-edgeY,offsetY));
        float x=(getWidth()-w)/2+offsetX,y=(getHeight()-h)/2+offsetY;
        desktop.set(x,y,x+w,y+h);
    }

    protected void onDraw(Canvas canvas) {
        if (frame==null) {
            paint.setColor(0xffc1cde1);
            paint.setTextAlign(Paint.Align.CENTER);
            paint.setTextSize(14*dp);
            canvas.drawText("正在接收电脑画面…",getWidth()/2f,getHeight()/2f,paint);
            return;
        }
        canvas.drawBitmap(frame,null,desktop,paint);
        if (cursorX<65535 && cursorY<65535) {
            float x=desktop.left+cursorX*desktop.width()/65534f;
            float y=desktop.top+cursorY*desktop.height()/65534f;
            paint.setColor(0xddffffff);
            canvas.drawCircle(x,y,5.5f*dp,paint);
            paint.setColor(0xff2562e6);
            canvas.drawCircle(x,y,3.8f*dp,paint);
        }
    }

    private int remoteX(float x) { return RemotePointer.coordinate(x,desktop.left,desktop.width()); }
    private int remoteY(float y) { return RemotePointer.coordinate(y,desktop.top,desktop.height()); }

    private void move(float x,float y) {
        link.event(MOVE,remoteX(x),remoteY(y));
    }

    private void scroll(float x,float y,int delta) {
        if (delta==0 || !control || frame==null || !hasWindowFocus()) return;
        link.scrollAt(remoteX(x),remoteY(y),delta,wheelMode==RemotePointer.PAGE);
    }

    @Override public boolean onGenericMotionEvent(MotionEvent e) {
        if (e.getActionMasked()!=MotionEvent.ACTION_SCROLL) return super.onGenericMotionEvent(e);
        float x=e.getX(),y=e.getY();
        if (!control || frame==null || !hasWindowFocus() || !desktop.contains(x,y)) {
            pointer.resetWheel();
            return super.onGenericMotionEvent(e);
        }
        float ticks=e.getAxisValue(MotionEvent.AXIS_VSCROLL);
        if (ticks==0 && e.isFromSource(InputDevice.SOURCE_CLASS_POINTER) &&
                e.getAxisValue(MotionEvent.AXIS_HSCROLL)==0)
            ticks=e.getAxisValue(MotionEvent.AXIS_SCROLL);
        if (ticks==0) return super.onGenericMotionEvent(e);
        scroll(x,y,pointer.wheel(ticks,e.getEventTime()));
        return true;
    }

    private void rightClick() {
        if (pressing && !multi && !dragging) {
            pressing=false;
            move(startX,startY);
            link.event(DOWN,2,0);
            link.event(UP,2,0);
            performHapticFeedback(HapticFeedbackConstants.LONG_PRESS);
        }
    }

    private boolean scrollSwipe(float x,float y,boolean buttonDown) {
        int delta=pointer.swipe(x-startX,y-startY,slop,Math.max(2*slop,40*dp),buttonDown);
        if (!pointer.scrolling()) return false;
        removeCallbacks(longPress);
        // A wheel-down gesture moves the content upwards. Keep the Windows
        // pointer at the initial target throughout the swipe.
        scroll(startX,startY,reverseSwipe?-delta:delta);
        return true;
    }

    void cancelTouch() {
        pointer.cancel();
        removeCallbacks(longPress);
        if (dragging) link.event(UP,1,0);
        pressing=dragging=multi=threeFingers=false;
    }

    private void pinch(MotionEvent e,boolean begin) {
        float x=(e.getX(0)+e.getX(1))/2, y=(e.getY(0)+e.getY(1))/2;
        float span=Math.max(1,(float)Math.hypot(e.getX(1)-e.getX(0),e.getY(1)-e.getY(0)));
        if (begin) {
            gesture.begin(x,e.getY(0),e.getY(1),span,slop,dp,control);
        } else {
            boolean pending=gesture.mode==TwoFinger.Mode.WAIT;
            int wheel=gesture.update(x,e.getY(0),e.getY(1),span);
            if (gesture.mode==TwoFinger.Mode.SCROLL) {
                if (pending && desktop.contains(lastX,lastY)) move(lastX,lastY);
                if (wheel!=0) link.event(WHEEL,32768+wheel,0);
                return;
            }
            if (gesture.mode==TwoFinger.Mode.WAIT) return;
            float next=Math.max(1,Math.min(6,zoom*span/lastSpan));
            offsetX=x-getWidth()/2f-(lastX-getWidth()/2f-offsetX)*next/zoom;
            offsetY=y-getHeight()/2f-(lastY-getHeight()/2f-offsetY)*next/zoom;
            zoom=next;
            layoutFrame();
            invalidate();
        }
        lastSpan=span;
        lastX=x;
        lastY=y;
    }

    public boolean onTouchEvent(MotionEvent e) {
        if (frame==null) return true;
        float x=e.getX(),y=e.getY();
        boolean buttonDown=(e.getButtonState()&MotionEvent.BUTTON_PRIMARY)!=0;
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                cancelTouch();
                if (control && desktop.contains(x,y)) {
                    startX=x;
                    startY=y;
                    int tool=e.getToolType(0);
                    boolean mouse=mouseAttached || tool==MotionEvent.TOOL_TYPE_MOUSE ||
                            e.isFromSource(InputDevice.SOURCE_MOUSE) || e.getDeviceId()<=0;
                    pointer.begin(wheelMode,mouse,buttonDown,
                            tool==MotionEvent.TOOL_TYPE_STYLUS || tool==MotionEvent.TOOL_TYPE_ERASER);
                    pressing=true;
                    postDelayed(longPress,ViewConfiguration.getLongPressTimeout());
                }
                break;
            case MotionEvent.ACTION_POINTER_DOWN:
                cancelTouch();
                multi=true;
                if (e.getPointerCount()==2) pinch(e,true);
                else {
                    threeFingers=true;
                    lastX=x;
                    lastY=y;
                }
                break;
            case MotionEvent.ACTION_MOVE:
                if (threeFingers) {
                    if (e.getPointerCount()==3) {
                        offsetX+=x-lastX;
                        offsetY+=y-lastY;
                        lastX=x;
                        lastY=y;
                        layoutFrame();
                        invalidate();
                    }
                } else if (multi && e.getPointerCount()==2) pinch(e,false);
                else if (pressing && !multi) {
                    if (!dragging && scrollSwipe(x,y,buttonDown)) break;
                    if (!dragging && Math.hypot(x-startX,y-startY)>slop) {
                        removeCallbacks(longPress);
                        move(startX,startY);
                        link.event(DOWN,1,0);
                        dragging=true;
                    }
                    if (dragging) move(x,y);
                }
                break;
            case MotionEvent.ACTION_UP:
                if (pressing && !multi && !dragging && !pointer.scrolling() && !scrollSwipe(x,y,buttonDown)) {
                    move(x,y);
                    link.event(DOWN,1,0);
                    link.event(UP,1,0);
                }
                cancelTouch();
                break;
            case MotionEvent.ACTION_CANCEL: cancelTouch(); break;
        }
        return true;
    }
}
