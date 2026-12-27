package cn.sunnydesk.mobile;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import static android.view.KeyEvent.*;

/** Plain JVM test. Positive values represent Windows key-down, negative values key-up. */
public final class KeyboardTest {
    private final List<Integer> events=new ArrayList<>();
    private final PhysicalKeyboard keys=new PhysicalKeyboard((vk,down)->events.add(down?vk:-vk));

    private void expect(Integer... expected) {
        if (!events.equals(Arrays.asList(expected))) throw new AssertionError(events);
        events.clear();
    }
    private void down(int code,int meta) {
        if (!keys.handle(code,ACTION_DOWN,0,meta,false)) throw new AssertionError(code);
    }
    private void up(int code) {
        if (!keys.handle(code,ACTION_UP,0,0,false)) throw new AssertionError(code);
    }
    private void tap(int code,int vk) {
        down(code,0);
        up(code);
        expect(vk,-vk);
    }
    private void run() {
        for (int i=0;i<26;i++) tap(KEYCODE_A+i,65+i);
        for (int i=0;i<10;i++) {
            tap(KEYCODE_0+i,48+i);
            tap(KEYCODE_NUMPAD_0+i,96+i);
        }
        for (int i=0;i<12;i++) tap(KEYCODE_F1+i,112+i);
        int[] punctuation={KEYCODE_SEMICOLON,KEYCODE_EQUALS,KEYCODE_COMMA,KEYCODE_MINUS,
                KEYCODE_PERIOD,KEYCODE_SLASH,KEYCODE_GRAVE,KEYCODE_LEFT_BRACKET,
                KEYCODE_BACKSLASH,KEYCODE_RIGHT_BRACKET,KEYCODE_APOSTROPHE};
        for (int i=0;i<punctuation.length;i++) tap(punctuation[i],i<7?186+i:219+i-7);
        tap(KEYCODE_ESCAPE,27);
        tap(KEYCODE_TAB,9);
        tap(KEYCODE_ENTER,13);
        tap(KEYCODE_SPACE,32);
        tap(KEYCODE_FORWARD_DEL,46);
        tap(KEYCODE_MOVE_HOME,36);
        tap(KEYCODE_MOVE_END,35);
        tap(KEYCODE_PAGE_UP,33);
        tap(KEYCODE_PAGE_DOWN,34);
        tap(KEYCODE_DPAD_LEFT,37);
        tap(KEYCODE_DPAD_UP,38);
        tap(KEYCODE_DPAD_RIGHT,39);
        tap(KEYCODE_DPAD_DOWN,40);

        down(KEYCODE_CTRL_RIGHT,META_CTRL_ON);
        down(KEYCODE_SHIFT_LEFT,META_CTRL_ON|META_SHIFT_ON);
        down(KEYCODE_Z,META_CTRL_ON|META_SHIFT_ON);
        up(KEYCODE_Z);
        up(KEYCODE_SHIFT_LEFT);
        up(KEYCODE_CTRL_RIGHT);
        expect(163,160,90,-90,-160,-163);
        down(KEYCODE_1,META_SHIFT_RIGHT_ON);
        keys.handle(KEYCODE_1,ACTION_DOWN,1,META_SHIFT_RIGHT_ON,false);
        up(KEYCODE_1);
        expect(161,49,49,-49,-161);
        down(KEYCODE_V,META_CTRL_ON);
        up(KEYCODE_V);
        up(KEYCODE_CTRL_LEFT);
        expect(162,86,-86,-162);

        down(KEYCODE_DEL,0);
        keys.handle(KEYCODE_DEL,ACTION_DOWN,1,0,false);
        keys.handle(KEYCODE_DEL,ACTION_UP,0,0,true);
        expect(8,8,-8);
        down(KEYCODE_CAPS_LOCK,0);
        keys.handle(KEYCODE_CAPS_LOCK,ACTION_DOWN,1,META_CAPS_LOCK_ON,false);
        up(KEYCODE_CAPS_LOCK);
        expect(20,-20);
        down(KEYCODE_ALT_LEFT,0);
        down(KEYCODE_DPAD_LEFT,META_ALT_ON);
        keys.release();
        keys.release();
        expect(164,37,-37,-164);
        keys.handle(KEYCODE_DPAD_LEFT,ACTION_DOWN,2,META_ALT_ON,false);
        up(KEYCODE_DPAD_LEFT);
        up(KEYCODE_ALT_LEFT);
        for (int code:new int[]{KEYCODE_BACK,KEYCODE_HOME,KEYCODE_VOLUME_UP,KEYCODE_POWER,
                KEYCODE_FUNCTION,KEYCODE_BRIGHTNESS_DOWN,KEYCODE_UNKNOWN}) {
            if (keys.handle(code,ACTION_DOWN,0,0,false)) throw new AssertionError(code);
        }
        expect();
    }
    public static void main(String[] args) {
        new KeyboardTest().run();
        System.out.println("Keyboard tests passed");
    }
}
