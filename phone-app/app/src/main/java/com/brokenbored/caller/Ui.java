package com.brokenbored.caller;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.RenderEffect;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** Joshua's glass: deep ink, warm light behind frosted panels, one gold
 *  accent, quiet type. Real blur where the phone supports it (Android 12+),
 *  layered translucency below that. No template, no borrowed branding. */
public final class Ui {
    public static final int INK = Color.rgb(7, 11, 14);
    public static final int TEXT = Color.rgb(242, 238, 231);
    public static final int MUTED = Color.argb(165, 242, 238, 231);
    public static final int GOLD = Color.rgb(216, 179, 106);
    public static final int TEAL = Color.rgb(94, 184, 172);
    public static final int RED = Color.rgb(196, 90, 82);

    private final Activity a;
    public Ui(Activity a) { this.a = a; }

    public int dp(int v) { return (int) (v * a.getResources().getDisplayMetrics().density + 0.5f); }

    /** Screen shell: gradient, two blurred lights, scrollable column. */
    public LinearLayout screen(FrameLayout[] rootOut) {
        FrameLayout root = new FrameLayout(a);
        GradientDrawable bg = new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{Color.rgb(13, 24, 28), INK, Color.rgb(16, 13, 10)});
        root.setBackground(bg);
        root.addView(orb(Color.argb(120, 216, 179, 106), 340), orbParams(-110, -90));
        root.addView(orb(Color.argb(95, 62, 140, 132), 400), orbParams(170, 430));
        root.addView(orb(Color.argb(55, 216, 179, 106), 220), orbParams(30, 760));
        ScrollView scroll = new ScrollView(a);
        scroll.setFillViewport(true);
        LinearLayout col = new LinearLayout(a);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(22), dp(46), dp(22), dp(36));
        scroll.addView(col, new ScrollView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(scroll, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        rootOut[0] = root;
        return col;
    }

    private FrameLayout.LayoutParams orbParams(int xDp, int yDp) {
        FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.leftMargin = dp(xDp); p.topMargin = dp(yDp);
        return p;
    }

    private View orb(int color, int sizeDp) {
        View v = new View(a);
        GradientDrawable d = new GradientDrawable();
        d.setShape(GradientDrawable.OVAL);
        d.setColors(new int[]{color, Color.TRANSPARENT});
        d.setGradientType(GradientDrawable.RADIAL_GRADIENT);
        d.setGradientRadius(dp(sizeDp) / 2f);
        v.setBackground(d);
        v.setLayoutParams(new FrameLayout.LayoutParams(dp(sizeDp), dp(sizeDp)));
        if (Build.VERSION.SDK_INT >= 31)
            v.setRenderEffect(RenderEffect.createBlurEffect(70, 70, Shader.TileMode.CLAMP));
        return v;
    }

    public GradientDrawable glass(int radiusDp, int fillAlpha) {
        GradientDrawable d = new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{Color.argb(fillAlpha + 14, 255, 252, 244), Color.argb(fillAlpha, 220, 232, 230)});
        d.setCornerRadius(dp(radiusDp));
        d.setStroke(Math.max(1, dp(1)), Color.argb(52, 255, 250, 238));
        return d;
    }

    public LinearLayout card(LinearLayout parent) {
        LinearLayout c = new LinearLayout(a);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setBackground(glass(28, 22));
        c.setPadding(dp(22), dp(20), dp(22), dp(20));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.bottomMargin = dp(16);
        parent.addView(c, p);
        return c;
    }

    public TextView text(LinearLayout parent, String s, float sp, int color, boolean light) {
        TextView t = new TextView(a);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setTypeface(Typeface.create(light ? "sans-serif-light" : "sans-serif", Typeface.NORMAL));
        t.setLineSpacing(dp(3), 1f);
        parent.addView(t, wrap());
        return t;
    }

    public TextView label(LinearLayout parent, String s) {
        TextView t = text(parent, s, 11, GOLD, false);
        t.setLetterSpacing(0.28f);
        t.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        space(t, 0, 8);
        return t;
    }

    public LinearLayout.LayoutParams wrap() {
        return new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
    }

    public void space(View v, int topDp, int bottomDp) {
        ViewGroup.LayoutParams p = v.getLayoutParams();
        if (p instanceof LinearLayout.LayoutParams) {
            ((LinearLayout.LayoutParams) p).topMargin = dp(topDp);
            ((LinearLayout.LayoutParams) p).bottomMargin = dp(bottomDp);
            v.setLayoutParams(p);
        }
    }

    public Button button(LinearLayout parent, String s, int kind, View.OnClickListener click) {
        // kind: 0 glass, 1 gold, 2 danger, 3 quiet
        Button b = new Button(a);
        b.setText(s);
        b.setAllCaps(false);
        b.setTextSize(16);
        b.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        b.setStateListAnimator(null);
        b.setPadding(dp(18), dp(14), dp(18), dp(14));
        if (kind == 1) {
            GradientDrawable d = new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                    new int[]{Color.rgb(232, 198, 132), Color.rgb(196, 154, 82)});
            d.setCornerRadius(dp(20));
            b.setBackground(d);
            b.setTextColor(Color.rgb(32, 24, 12));
        } else if (kind == 2) {
            GradientDrawable d = new GradientDrawable();
            d.setColor(Color.argb(215, 150, 58, 52));
            d.setCornerRadius(dp(20));
            d.setStroke(Math.max(1, dp(1)), Color.argb(90, 255, 200, 190));
            b.setBackground(d);
            b.setTextColor(TEXT);
        } else if (kind == 3) {
            b.setBackgroundColor(Color.TRANSPARENT);
            b.setTextColor(MUTED);
            b.setTextSize(14);
        } else {
            b.setBackground(glass(20, 30));
            b.setTextColor(TEXT);
        }
        b.setOnClickListener(click);
        LinearLayout.LayoutParams p = wrap();
        p.topMargin = dp(10);
        parent.addView(b, p);
        return b;
    }

    public EditText field(LinearLayout parent, String hint, boolean password, boolean numeric) {
        EditText e = new EditText(a);
        e.setHint(hint);
        e.setHintTextColor(Color.argb(120, 242, 238, 231));
        e.setTextColor(TEXT);
        e.setTextSize(16);
        e.setBackground(glass(16, 16));
        e.setPadding(dp(16), dp(13), dp(16), dp(13));
        e.setSingleLine(!hint.toLowerCase().contains("paste"));
        if (password) e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        else if (numeric) e.setInputType(InputType.TYPE_CLASS_NUMBER);
        LinearLayout.LayoutParams p = wrap();
        p.topMargin = dp(10);
        parent.addView(e, p);
        return e;
    }

    public LinearLayout row(LinearLayout parent) {
        LinearLayout r = new LinearLayout(a);
        r.setOrientation(LinearLayout.HORIZONTAL);
        r.setGravity(Gravity.CENTER_VERTICAL);
        parent.addView(r, wrap());
        return r;
    }

    public View dot(LinearLayout parent, int color) {
        View v = new View(a);
        GradientDrawable d = new GradientDrawable();
        d.setShape(GradientDrawable.OVAL);
        d.setColor(color);
        v.setBackground(d);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(dp(10), dp(10));
        p.rightMargin = dp(10);
        parent.addView(v, p);
        return v;
    }
}
