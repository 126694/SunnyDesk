package cn.sunnydesk.mobile;

/** Coordinates and wheel state for one displayed desktop. */
final class RemotePointer {
    static final int AUTO=0, COMPAT=1, PAGE=2, NATIVE=3;
    private double remainder;
    private long lastScroll;
    private boolean candidate, scrolling, automatic;
    private float anchor;

    // Some tablets translate a wheel into a short single-pointer swipe. Decide
    // before sending the first mouse-down, and never switch a drag into a scroll.
    void begin(int mode,boolean mousePresent,boolean buttonDown,boolean stylus) {
        scrolling=false;
        automatic=mode==AUTO;
        candidate=!stylus && mode!=NATIVE && (!automatic || (mousePresent && !buttonDown));
    }

    boolean scrolling() { return scrolling; }

    int swipe(float dx,float dy,float slop,float step,boolean buttonDown) {
        if (!candidate) return 0;
        if (!scrolling) {
            if (automatic && buttonDown) { candidate=false; return 0; }
            if (Math.hypot(dx,dy)<=slop) return 0;
            if (Math.abs(dy)<1.4f*Math.abs(dx)) { candidate=false; return 0; }
            scrolling=true;
            anchor=dy;
            return dy>0?120:-120;
        }
        int notches=(int)((dy-anchor)/step);
        anchor+=notches*step;
        return Math.max(-10,Math.min(10,notches))*120;
    }

    void cancel() {
        candidate=scrolling=false;
        resetWheel();
    }

    static int coordinate(float position,float origin,float size) {
        int value=Math.round(65535f*(position-origin)/Math.max(1,size-1));
        return Math.min(65535,Math.max(0,value));
    }

    void resetWheel() { remainder=0; }

    int wheel(float ticks,long time) {
        if (!Float.isFinite(ticks) || ticks==0) return 0;
        // High-resolution wheels may split one notch across several events.
        if (time-lastScroll>500 || ticks*remainder<0) resetWheel();
        lastScroll=time;
        double total=remainder+ticks;
        double whole=Math.floor(Math.abs(total)+1e-6);
        remainder=total-Math.copySign(whole,total);
        if (Math.abs(remainder)<1e-6) resetWheel();
        return (int)Math.copySign(Math.min(10,whole)*120,total);
    }
}
