package cn.sunnydesk.mobile;

/** Classify once per gesture so pinch noise doesn't turn into wheel events. */
final class TwoFinger {
    enum Mode { WAIT, SCROLL, TRANSFORM }
    Mode mode=Mode.WAIT;
    private float x0,y0,y1,span0,anchor,threshold,step;

    void begin(float x,float firstY,float secondY,float span,float slop,float density,boolean control) {
        x0=x;
        y0=firstY;
        y1=secondY;
        span0=span;
        threshold=Math.max(slop,7*density);
        step=Math.max(2*threshold,30*density);
        mode=control?Mode.WAIT:Mode.TRANSFORM;
    }

    int update(float x,float firstY,float secondY,float span) {
        float y=(firstY+secondY)/2;
        if (mode==Mode.WAIT) {
            float a=firstY-y0,b=secondY-y1;
            float dy=Math.abs((a+b)/2),dx=Math.abs(x-x0);
            float scaleDistance=Math.abs(span-span0);
            if (dy>=threshold && dy>dx*1.15f && a*b>0 && scaleDistance<Math.max(threshold,dy*.7f)) {
                mode=Mode.SCROLL;
                anchor=y;
                return a<0?120:-120;
            }
            if (scaleDistance>=threshold || dx>=threshold || dy>=threshold*2) mode=Mode.TRANSFORM;
        } else if (mode==Mode.SCROLL) {
            int notches=(int)((anchor-y)/step);
            anchor-=notches*step;
            return 120*Math.max(-8,Math.min(8,notches));
        }
        return 0;
    }
}
