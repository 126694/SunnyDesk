package cn.sunnydesk.mobile;

import android.content.Context;
import android.graphics.*;
import android.view.View;

/** Vector illustration for the connection panel. */
final class DevicesArt extends View {
    private final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
    DevicesArt(Context c) { super(c); }

    private void box(Canvas c,int color,float x,float y,float w,float h,float r) {
        p.setColor(color);
        c.drawRoundRect(x,y,x+w,y+h,r,r,p);
    }

    protected void onDraw(Canvas c) {
        c.scale(getWidth()/116f,getHeight()/88f);
        p.setColor(0xffc3d8fe);
        c.drawOval(4,71,113,82,p);
        box(c,0xff86abef,43,49,12,22,2);
        box(c,0xff6394ef,30,68,38,5,2.5f);
        box(c,0xff749ff2,6,9,86,53,7);
        box(c,0xffffffff,8,11,82,49,5);
        p.setShader(new LinearGradient(12,15,89,55,0xffa5d9ff,0xff3971ed,Shader.TileMode.CLAMP));
        box(c,0xffffffff,12,15,74,41,3);
        p.setShader(null);
        p.setColor(Color.WHITE);
        p.setStrokeWidth(3);
        p.setStrokeCap(Paint.Cap.ROUND);
        c.drawLines(new float[]{32,31,55,31,55,31,49,25,61,41,38,41,38,41,44,47},p);
        box(c,0xff3668d8,75,26,32,52,6);
        box(c,0xffffffff,77,28,28,48,4);
        box(c,0xff5686fa,79,30,24,39,3);
        box(c,0xffffffff,85,39,12,12,3);
        box(c,0xffb8d2ff,84,56,14,2,1);
        box(c,0xffb8d2ff,86,61,10,2,1);
        box(c,0xff86abef,88,71,6,2,1);
    }
}
