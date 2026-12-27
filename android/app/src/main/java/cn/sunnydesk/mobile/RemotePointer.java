package cn.sunnydesk.mobile;

/** Coordinates and wheel state for one displayed desktop. */
final class RemotePointer {
    private double remainder;
    private long lastScroll;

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
