package io.github.migl06.foliowarden;

import android.app.Activity;
import android.appwidget.AppWidgetManager;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.CompoundButton;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * What one widget shows: which depot, which figures. The home screen opens it for a widget that is being added (cancelling adds none)
 * or was touched for long. Opened by the app without a number it lists the widgets, because before Android 12 there is no other way back here.
 * While the app has a password it names no depot, like the widgets.
 */
public class WidgetSettings extends Activity {
    private static final int BACKGROUND = 0xFF020617, CARD = 0xFF0F172A, EDGE = 0xFF1E293B, WHITE = 0xFFF8FAFC, GREY = 0xFF94A3B8, SKY = 0xFF38BDF8, AMBER = 0xFFFBBF24;
    private static final int[] FIGURES = {WidgetChoice.VALUE, WidgetChoice.TODAY, WidgetChoice.TOTAL, WidgetChoice.POSITIONS};

    private int id;
    private WidgetDraw.Kind kind;      // null: the list
    private WidgetChoice choice;
    private Texts t;
    private LinearLayout content, bar;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        id = getIntent().getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID);
        kind = DepotWidget.kindOf(this, id);
        setResult(RESULT_CANCELED, new Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id));      // leaving in any way adds no widget
        if (kind == null && id != AppWidgetManager.INVALID_APPWIDGET_ID) { finish(); return; }
        if (kind != null) {
            choice = WidgetChoice.of(this, kind, id);
            if (saved != null) {
                choice.depot = saved.getString("depot");
                choice.shown = saved.getInt("shown", choice.shown);
            }
        }
        LinearLayout root = column();
        root.setBackgroundColor(BACKGROUND);
        ScrollView scroll = new ScrollView(this);
        content = column();
        content.setPadding(dp(16), dp(16), dp(16), dp(16));
        scroll.addView(content);
        root.addView(scroll, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        bar = new LinearLayout(this);
        bar.setGravity(Gravity.END);
        bar.setPadding(dp(16), dp(8), dp(16), dp(12));
        root.addView(bar);
        setContentView(root);
        WindowCompat.getInsetsController(getWindow(), root).setAppearanceLightStatusBars(false);
        WindowCompat.getInsetsController(getWindow(), root).setAppearanceLightNavigationBars(false);
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, all) -> {
            Insets i = all.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            v.setPadding(i.left, i.top, i.right, i.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
    }

    /** Every time it comes to the front: the password may be new, a widget may be gone. */
    @Override
    protected void onResume() {
        super.onResume();
        if (content == null) return;
        if (kind != null && DepotWidget.kindOf(this, id) == null) { finish(); return; }
        MainActivity.keepSecret(this);
        show();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        if (choice == null) return;
        out.putString("depot", choice.depot);
        out.putInt("shown", choice.shown);
    }

    /* ---------------------------------------------------------------- content */

    private void show() {
        t = new Texts(this);
        content.removeAllViews();
        bar.removeAllViews();
        TextView title = text(t.get("widgets", R.string.native_widgets), 22, WHITE, true);
        if (kind != null) title.setText(label(id));
        ViewCompat.setAccessibilityHeading(title, true);
        content.addView(title);
        boolean locked = AppLock.of(this).on();
        if (locked) content.addView(spaced(text(t.get("widget_locked", R.string.native_widget_locked), 15, GREY, false), 12));
        if (kind == null) {
            if (!locked) list();
            return;
        }
        if (!locked) choices();
        bar.addView(button(t.get("cancel", R.string.native_cancel), false, v -> finish()));
        bar.addView(button(t.get("widget_save", R.string.native_widget_save), true, v -> save()));
    }

    private String label(int widget) { return AppWidgetManager.getInstance(this).getAppWidgetInfo(widget).loadLabel(getPackageManager()); }

    private String named(WidgetDepot d) {
        String word = d.simulation ? t.get("simulation", R.string.native_simulation) : t.get("real", R.string.native_real);
        return d.name.isEmpty() ? word : d.name + " · " + word;
    }

    private void list() {
        List<WidgetDepot> all = WidgetDepot.all(WidgetData.read(this));
        LinearLayout card = card();
        for (int w : DepotWidget.ids(this)) {
            WidgetDraw.Kind k = DepotWidget.kindOf(this, w);
            if (k == null) continue;
            LinearLayout row = column();
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setMinimumHeight(dp(60));
            row.addView(text(label(w), 16, WHITE, false));
            if (k != WidgetDraw.Kind.OVERVIEW) {
                WidgetChoice c = WidgetChoice.of(this, k, w);
                WidgetDepot d = WidgetDepot.find(all, c.depot == null ? WidgetDepot.REAL : c.depot);
                row.addView(text(d == null ? t.get("depot_gone", R.string.native_depot_gone) : named(d), 13, d != null && d.simulation ? AMBER : GREY, false));
            }
            row.setOnClickListener(v -> startActivity(new Intent(this, WidgetSettings.class).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, w)));
            card.addView(row);
        }
        if (card.getChildCount() > 0) content.addView(spaced(card, 16));
        else content.addView(spaced(text(t.get("widget_none", R.string.native_widget_none), 15, GREY, false), 12));
    }

    private void choices() {
        if (kind != WidgetDraw.Kind.OVERVIEW) {
            section(t.get("widget_depot", R.string.native_widget_depot));
            LinearLayout card = card();
            String now = choice.depot == null ? WidgetDepot.REAL : choice.depot;
            List<WidgetDepot> all = WidgetDepot.all(WidgetData.read(this));
            List<RadioButton> group = new ArrayList<>();
            if (WidgetDepot.find(all, WidgetDepot.REAL) == null) depot(card, group, WidgetDepot.REAL, t.get("real", R.string.native_real), WHITE, now);
            for (WidgetDepot d : all) depot(card, group, d.id, named(d), d.simulation ? AMBER : WHITE, now);
            if (!now.equals(WidgetDepot.REAL) && WidgetDepot.find(all, now) == null) depot(card, group, now, t.get("depot_gone", R.string.native_depot_gone), GREY, now);
            content.addView(spaced(card, 8));
        }
        section(t.get("widget_figures", R.string.native_widget_figures));
        LinearLayout card = card();
        List<CheckBox> boxes = new ArrayList<>();
        for (int figure : FIGURES) {
            if ((kind.offers & figure) == 0) continue;
            CheckBox box = option(new CheckBox(this), figureName(figure), WHITE);
            box.setTag(figure);
            box.setChecked(choice.has(figure));
            box.setOnCheckedChangeListener((b, on) -> {
                choice.shown = on ? choice.shown | figure : choice.shown & ~figure;
                limit(boxes);
            });
            boxes.add(box);
            card.addView(box);
        }
        limit(boxes);
        content.addView(spaced(card, 8));
        if (kind.most < boxes.size()) content.addView(spaced(text(t.get("widget_two", R.string.native_widget_two), 13, GREY, false), 8));
    }

    private void depot(LinearLayout card, List<RadioButton> group, String depot, String name, int color, String now) {
        RadioButton b = option(new RadioButton(this), name, color);
        b.setTag(depot);
        b.setChecked(depot.equals(now));
        b.setOnClickListener(v -> {
            choice.depot = depot;
            for (RadioButton other : group) other.setChecked(other == b);
        });
        group.add(b);
        card.addView(b);
    }

    /** At least one stays, and never more than the widget has room for. */
    private void limit(List<CheckBox> boxes) {
        int n = Integer.bitCount(choice.shown);
        for (CheckBox b : boxes) {
            b.setEnabled(b.isChecked() ? n > 1 : n < kind.most);
            b.setAlpha(b.isEnabled() || b.isChecked() ? 1 : .45f);
        }
    }

    private String figureName(int figure) {
        String s = figure == WidgetChoice.VALUE ? t.get("value", R.string.native_value) : figure == WidgetChoice.TODAY ? t.get("today", R.string.native_today)
                : figure == WidgetChoice.TOTAL ? t.get("total", R.string.native_total) : t.get("positions", R.string.native_positions);
        return s.substring(0, 1) + s.substring(1).toLowerCase(Locale.forLanguageTag(t.get("locale", R.string.native_locale)));
    }

    private void save() {
        if (!AppLock.of(this).on()) {
            choice.view = WidgetChoice.of(this, kind, id).view;      // it may have been turned meanwhile
            choice.save(this, id);
        }
        DepotWidget.render(this, id, false);
        DepotWidget.schedule(this);
        setResult(RESULT_OK, new Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id));
        finish();
    }

    /* ---------------------------------------------------------------- views */

    private int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private LinearLayout column() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    private LinearLayout card() {
        LinearLayout l = column();
        l.setBackground(shape(CARD, EDGE));
        l.setPadding(dp(12), dp(4), dp(12), dp(4));
        return l;
    }

    private GradientDrawable shape(int fill, int edge) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        g.setStroke(dp(1), edge);
        g.setCornerRadius(dp(14));
        return g;
    }

    private TextView text(String s, float sp, int color, boolean bold) {
        TextView v = new TextView(this);
        v.setText(s);
        v.setTextSize(sp);
        v.setTextColor(color);
        if (bold) v.setTypeface(Typeface.DEFAULT_BOLD);
        return v;
    }

    private <V extends View> V spaced(V v, int above) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.topMargin = dp(above);
        v.setLayoutParams(p);
        return v;
    }

    private void section(String s) {
        TextView v = text(s, 14, GREY, true);
        ViewCompat.setAccessibilityHeading(v, true);
        content.addView(spaced(v, 20));
    }

    private <B extends CompoundButton> B option(B b, String name, int color) {
        b.setText(name);
        b.setTextSize(16);
        b.setTextColor(color);
        b.setMinHeight(dp(52));
        b.setPadding(dp(10), dp(6), 0, dp(6));
        b.setButtonTintList(ColorStateList.valueOf(SKY));
        b.setLayoutParams(new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        return b;
    }

    private TextView button(String s, boolean main, View.OnClickListener click) {
        TextView v = new Button(this);
        v.setText(s);
        v.setAllCaps(false);
        v.setTextSize(16);
        v.setTypeface(Typeface.DEFAULT_BOLD);
        v.setTextColor(main ? BACKGROUND : WHITE);
        v.setBackground(shape(main ? SKY : Color.TRANSPARENT, main ? SKY : EDGE));
        v.setMinHeight(dp(48));
        v.setPadding(dp(22), dp(10), dp(22), dp(10));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.setMarginStart(dp(10));
        v.setLayoutParams(p);
        v.setOnClickListener(click);
        return v;
    }
}
