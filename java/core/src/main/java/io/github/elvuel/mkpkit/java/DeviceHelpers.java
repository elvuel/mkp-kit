package io.github.elvuel.mkpkit.java;

import java.util.ArrayList;
import java.util.List;

public final class DeviceHelpers {
    private DeviceHelpers() {
    }

    public static List<KpadOption> buildTextTapOptions(String text, KpadOption base) {
        List<KpadOption> options = new ArrayList<>();
        for (char ch : text.toCharArray()) {
            options.add(cloneKpadBase(base).withKeys(Keycodes.expandKpadInputKey(String.valueOf(ch))).withAutoRelease());
        }
        return options;
    }

    public static void keyTap(SFSerialPort sfport, String key, KpadOption base) throws Exception {
        sfport.keypad(cloneKpadBase(base).withKeys(Keycodes.expandKpadInputKey(key)).withAutoRelease());
    }

    public static void typeText(SFSerialPort sfport, String text, KpadOption base) throws Exception {
        for (KpadOption option : buildTextTapOptions(text, base)) {
            sfport.keypad(option);
        }
    }

    public static void keyPresses(SFSerialPort sfport, List<String> keys, int sleepMs, KpadOption base) throws Exception {
        for (int index = 0; index < keys.size(); index++) {
            keyTap(sfport, keys.get(index), base);
            if (sleepMs > 0 && index + 1 < keys.size()) {
                Thread.sleep(sleepMs);
            }
        }
    }

    public static void keyDown(SFSerialPort sfport, String key, KpadOption base) throws Exception {
        sfport.keypad(cloneKpadBase(base).keyDown(key));
    }

    public static void keyUp(SFSerialPort sfport, String key, KpadOption base) throws Exception {
        KpadOption.KeyUpPlan plan = cloneKpadBase(base).keyUp(key);
        if (plan.release() != null) {
            sfport.keypad(plan.release());
        }
        if (plan.remain() != null) {
            sfport.keypad(plan.remain());
        }
    }

    public static void keypadRelease(SFSerialPort sfport, KpadOption base) throws Exception {
        sfport.keypad(cloneKpadBase(base).withKey("NONE").withHold());
    }

    public static void keypadReleaseAll(SFSerialPort sfport, KpadOption base) throws Exception {
        int delay = base == null ? 0 : base.delay();
        sfport.keypad(cloneKpadBase(base).withRelease(0).withDelay(delay));
        KpadPressedState.reset();
    }

    public static void mouseReleaseAll(SFSerialPort sfport, M10Option base) throws Exception {
        M10Option option = cloneM10Base(base);
        option.setButton(0).setX(0).setY(0).withSyncIgnoreOutput(true);
        sfport.mouse10(option);
    }

    /* Move relative to (relX, relY), split into steps paced by intervalMs. */
    public static void mouseMove(SFSerialPort sfport, Integer button, int relX, int relY,
            double intervalMs, M10Option base) throws Exception {
        if (relX == 0 && relY == 0) {
            return;
        }
        int steps = Math.max(1, (Math.abs(relX) + Math.abs(relY)) / 8);
        double per = intervalMs / steps;
        M10Option option = cloneM10Base(base).withAsync(true);
        if (button != null) {
            option.setButton(button);
        }
        int[] sx = splitAxis(relX, steps);
        int[] sy = splitAxis(relY, steps);
        for (int i = 0; i < steps; i++) {
            sfport.mouse10(option.setX(sx[i]).setY(sy[i]));
            if (per > 0) {
                Thread.sleep(Math.round(per));
            }
        }
    }

    /* Move relative to (relX, relY) along a profile's shaped path: step displacements follow
       the profile's speed template and each step's delay follows its Fitts-law move time.

       A null profile falls back to a plain mouseMove, so a registry-resolved profile that may
       be absent can be passed without branching. */
    public static void mouseMoveProfile(SFSerialPort sfport, Integer button, int relX, int relY,
            Models.MotionProfile profile) throws Exception {
        if (profile == null) {
            mouseMove(sfport, button, relX, relY, 0, null);
            return;
        }
        for (Models.MotionStep step : MotionProfiles.steps(profile, relX, relY)) {
            if (step.dx() == 0 && step.dy() == 0) {
                continue;
            }
            M10Option option = new M10Option().withAsync(true).setX(step.dx()).setY(step.dy());
            if (button != null) {
                option.setButton(button);
            }
            sfport.mouse10(option);
            if (step.delayMs() > 0) {
                Thread.sleep(Math.round(step.delayMs()));
            }
        }
    }

    /* splitAxis spreads total over steps, giving the remainder to the leading steps. */
    private static int[] splitAxis(int total, int steps) {
        int base = Math.floorDiv(total, steps);
        int rem = total - base * steps;
        int[] out = new int[steps];
        for (int i = 0; i < steps; i++) {
            out[i] = base + (i < Math.abs(rem) ? (rem >= 0 ? 1 : -1) : 0);
        }
        return out;
    }

    private static KpadOption cloneKpadBase(KpadOption base) {
        return base == null ? new KpadOption() : base.copy();
    }

    private static M10Option cloneM10Base(M10Option base) {
        return base == null ? new M10Option() : base.copy();
    }
}
