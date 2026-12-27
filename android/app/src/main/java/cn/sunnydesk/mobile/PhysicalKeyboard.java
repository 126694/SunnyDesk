package cn.sunnydesk.mobile;

import java.util.HashSet;
import java.util.Set;
import static android.view.KeyEvent.*;

/** One remote desktop's keyboard state. Map key positions, leaving text composition to Windows. */
final class PhysicalKeyboard {
    interface Output { void send(int vk,boolean down); }
    private final Output output;
    private final Set<Integer> pressed=new HashSet<>();
    private final Set<Integer> inferred=new HashSet<>();

    PhysicalKeyboard(Output output) { this.output=output; }

    static int virtualKey(int code) {
        if (code>=KEYCODE_A && code<=KEYCODE_Z) return 0x41+code-KEYCODE_A;
        if (code>=KEYCODE_0 && code<=KEYCODE_9) return 0x30+code-KEYCODE_0;
        if (code>=KEYCODE_F1 && code<=KEYCODE_F12) return 0x70+code-KEYCODE_F1;
        if (code>=KEYCODE_NUMPAD_0 && code<=KEYCODE_NUMPAD_9) return 0x60+code-KEYCODE_NUMPAD_0;
        switch (code) {
            case KEYCODE_DEL: return 0x08;
            case KEYCODE_TAB: return 0x09;
            case KEYCODE_ENTER: case KEYCODE_NUMPAD_ENTER: return 0x0D;
            case KEYCODE_BREAK: return 0x13;
            case KEYCODE_CAPS_LOCK: return 0x14;
            case KEYCODE_ESCAPE: return 0x1B;
            case KEYCODE_SPACE: return 0x20;
            case KEYCODE_PAGE_UP: return 0x21;
            case KEYCODE_PAGE_DOWN: return 0x22;
            case KEYCODE_MOVE_END: return 0x23;
            case KEYCODE_MOVE_HOME: return 0x24;
            case KEYCODE_DPAD_LEFT: return 0x25;
            case KEYCODE_DPAD_UP: return 0x26;
            case KEYCODE_DPAD_RIGHT: return 0x27;
            case KEYCODE_DPAD_DOWN: return 0x28;
            case KEYCODE_INSERT: return 0x2D;
            case KEYCODE_FORWARD_DEL: return 0x2E;
            case KEYCODE_META_LEFT: return 0x5B;
            case KEYCODE_META_RIGHT: return 0x5C;
            case KEYCODE_NUMPAD_MULTIPLY: return 0x6A;
            case KEYCODE_NUMPAD_ADD: return 0x6B;
            case KEYCODE_NUMPAD_SUBTRACT: return 0x6D;
            case KEYCODE_NUMPAD_DOT: return 0x6E;
            case KEYCODE_NUMPAD_DIVIDE: return 0x6F;
            case KEYCODE_NUM_LOCK: return 0x90;
            case KEYCODE_SCROLL_LOCK: return 0x91;
            case KEYCODE_SHIFT_LEFT: return 0xA0;
            case KEYCODE_SHIFT_RIGHT: return 0xA1;
            case KEYCODE_CTRL_LEFT: return 0xA2;
            case KEYCODE_CTRL_RIGHT: return 0xA3;
            case KEYCODE_ALT_LEFT: return 0xA4;
            case KEYCODE_ALT_RIGHT: return 0xA5;
            case KEYCODE_SEMICOLON: return 0xBA;
            case KEYCODE_EQUALS: case KEYCODE_NUMPAD_EQUALS: return 0xBB;
            case KEYCODE_COMMA: return 0xBC;
            case KEYCODE_MINUS: return 0xBD;
            case KEYCODE_PERIOD: return 0xBE;
            case KEYCODE_SLASH: return 0xBF;
            case KEYCODE_GRAVE: return 0xC0;
            case KEYCODE_LEFT_BRACKET: return 0xDB;
            case KEYCODE_BACKSLASH: return 0xDC;
            case KEYCODE_RIGHT_BRACKET: return 0xDD;
            case KEYCODE_APOSTROPHE: return 0xDE;
            default: return 0; // Android navigation, volume, brightness and vendor keys stay local.
        }
    }

    private static boolean modifier(int vk) {
        return (vk>=0xA0 && vk<=0xA5) || vk==0x5B || vk==0x5C;
    }

    // Some keyboards report modifiers only in the character's meta state.
    private void infer(int meta,int any,int left,int right,int vk) {
        int key=0;
        if (!pressed.contains(vk) && !pressed.contains(vk+1) && (meta&(any|left|right))!=0)
            key=(meta&right)!=0?vk+1:vk;
        if (key!=vk && inferred.remove(vk)) output.send(vk,false);
        if (key!=vk+1 && inferred.remove(vk+1)) output.send(vk+1,false);
        if (key!=0 && inferred.add(key)) output.send(key,true);
    }

    private void releaseInferred() {
        for (int vk:inferred) output.send(vk,false);
        inferred.clear();
    }

    boolean handle(int code,int action,int repeat,int meta,boolean canceled) {
        int vk=virtualKey(code);
        if (vk==0 || (action!=ACTION_DOWN && action!=ACTION_UP)) return false;
        if (action==ACTION_UP || canceled) {
            if (pressed.remove(vk) || inferred.remove(vk)) output.send(vk,false);
            if (!modifier(vk)) releaseInferred();
            return true;
        }
        // Do not resume a long press from another window, monitor or session.
        if (repeat>0 && !pressed.contains(vk)) return true;
        if (modifier(vk)) {
            if (pressed.add(vk) && !inferred.remove(vk)) output.send(vk,true);
            return true;
        }
        if (!pressed.add(vk) && (vk==0x14 || vk==0x90 || vk==0x91)) return true;
        infer(meta,META_CTRL_ON,META_CTRL_LEFT_ON,META_CTRL_RIGHT_ON,0xA2);
        infer(meta,META_ALT_ON,META_ALT_LEFT_ON,META_ALT_RIGHT_ON,0xA4);
        infer(meta,META_SHIFT_ON,META_SHIFT_LEFT_ON,META_SHIFT_RIGHT_ON,0xA0);
        infer(meta,META_META_ON,META_META_LEFT_ON,META_META_RIGHT_ON,0x5B);
        output.send(vk,true);
        return true;
    }

    void release() {
        for (int vk:pressed) if (!modifier(vk)) output.send(vk,false);
        for (int vk:pressed) if (modifier(vk)) output.send(vk,false);
        pressed.clear();
        releaseInferred();
    }
}
