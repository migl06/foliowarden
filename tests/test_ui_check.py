"""tools/ui_check.py finds the faults of a phone layout, and leaves alone what is meant to look that way."""
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ui_check  # noqa: E402

STYLE = ("<style>body{margin:0;font:14px/20px sans-serif}button{font:inherit;border:0;padding:0;background:none}"
         ".a{position:absolute;top:10px}.fine{font-size:10px}</style>")



class Report(unittest.TestCase):
    def test_nothing_is_no_finding(self):
        self.assertEqual(ui_check.report([]), ["0 findings"])
        self.assertEqual(ui_check.report([(("de", "360", "pc"), [])]), ["0 findings"])

    def test_one_line_for_one_fault_with_count_sizes_and_views(self):
        lines = ui_check.report([(("de", "360", "pc"), [("Cut off", '"12 €"', "Depot", "real/dashboard")]),
                                 (("de", "412", "pc"), [("Cut off", '"97 €"', "Depot", "sim/dashboard")])])
        self.assertEqual(lines[0], 'Cut off: "12 €" in “Depot”  ×2  [de · 360, 412 · real/dashboard, sim/dashboard]')
        self.assertEqual(lines[-1], "1 findings")
        self.assertIn("  real/dashboard: Cut off 1", lines)

    def test_rows_of_a_long_list_share_a_line(self):
        rows = [("Small button", f'"package-{chr(97 + i)}" 268×32', "Licences", "real/settings") for i in range(ui_check.MANY + 1)]
        lines = ui_check.report([(("de", "360", "pc"), rows)])
        self.assertEqual(lines[-1], "1 findings")
        self.assertIn(f"and {ui_check.MANY - 2} more 268×32", lines[0])
        self.assertEqual(ui_check.report([(("de", "360", "pc"), rows[:ui_check.MANY])])[-1], f"{ui_check.MANY} findings")


    def test_the_same_button_in_two_places_is_two_faults(self):
        rows = [("Small button", '"All" 47×32', where, "real/positions") for where in ("positions", "add a card")]
        self.assertEqual(ui_check.report([(("de", "360", "pc"), rows)])[-1], "2 findings")


class Choice(unittest.TestCase):
    def test_views_by_name_beginning_or_pattern(self):
        wanted = ui_check.Wanted(["real/trades", "*/stock*"])
        self.assertTrue(wanted("real/trades.3"))
        self.assertTrue(wanted("local/real/stock.fullscreen"))
        self.assertFalse(wanted("sim/dashboard"))
        self.assertTrue(ui_check.Wanted(None)("anything"))

    def test_parts_of_the_tour_that_cannot_hold_the_view_are_left_out(self):
        wanted = ui_check.Wanted(["real/watchlist.note"])
        self.assertTrue(wanted.may("real/watchlist"))
        self.assertFalse(wanted.may("sim/watchlist"))
        self.assertTrue(ui_check.Wanted(["*/stock"]).may("sim/watchlist"))

    def test_only_phone_and_one_language(self):
        jobs = ui_check.jobs_for(["de"], True)
        self.assertEqual({j[1] for j in jobs}, {"360", "412", "360@130"})
        self.assertEqual({j[2] for j in jobs}, {"pc", "local"})
        self.assertIn(("de", "wide", "pc"), ui_check.jobs_for(["de"], False))
        self.assertEqual(ui_check.jobs_for(["de"], True, ["360@130"]), [("de", "360@130", "pc"), ("de", "360@130", "local")])
        self.assertEqual(ui_check.jobs_for(["de"], False, ["wide"]), [("de", "wide", "pc")])

    def test_an_unknown_size_is_refused(self):
        for args in (["--size", "999"], ["--size", ""], ["--phone", "--size", "wide"]):
            with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(io.StringIO()):
                ui_check.main(args)
            self.assertEqual(stop.exception.code, 2)


class Layout(unittest.TestCase):
    """Small pages with one fault each, and the allowed case beside it."""

    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise unittest.SkipTest("Playwright is not installed")
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch()
        except Exception as e:
            cls.playwright.stop()
            raise unittest.SkipTest(f"no Chromium: {str(e).splitlines()[0]}")
        cls.page = cls.browser.new_page(viewport={"width": 360, "height": 780})

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def look(self, html, size="360", prepare=None):
        self.page.set_content(STYLE + html)
        if prepare:
            self.page.evaluate(prepare)
        found, _ = ui_check.look(self.page, size)
        return sorted({(kind, what) for kind, what, _ in found})

    def kinds(self, html, **kw):
        return sorted({kind for kind, _ in self.look(html, **kw)})

    def test_an_empty_page(self):
        self.assertEqual(self.look(""), [])
        self.assertEqual(self.look("<div>   </div><button style='display:none'>x</button><input>"), [])

    def test_overlapping_lines(self):
        self.assertEqual(self.look("<span class=a>Depot</span><span class=a style='left:10px'>Value</span>"),
                         [("Overlap", '"Depot" / "Value"')])
        self.assertEqual(self.look("<span class=a>Depot</span><span class=a style='left:200px'>Value</span>"), [])
        # tight lines of one block do not count
        self.assertEqual(self.look("<div style='line-height:14px;width:60px'>one two three four five six</div>"), [])

    def test_overlapping_labels_in_a_chart(self):
        svg = "<svg width=200 height=50><text x=10 y=20 font-size=12>January</text><text x={} y=20 font-size=12>February</text></svg>"
        self.assertEqual(self.kinds(svg.format(30)), ["Overlap"])
        self.assertEqual(self.kinds(svg.format(120)), [])

    def test_what_lies_over_the_page_on_purpose(self):
        tooltip = ("<p>Text of the page below</p><div class=a style='top:14px;background:#223;box-shadow:0 2px 8px #000;color:#fff'>"
                   "<div>Monday</div><div>12 €</div></div>")
        self.assertEqual(self.look(tooltip), [])
        dialog = "<p>Text of the page below</p><dialog style='margin:0;top:14px'>Question</dialog>"
        self.assertEqual(self.look(dialog, prepare="() => document.querySelector('dialog').showModal()"), [])

    def test_an_ornament_behind_the_words(self):
        page = "<span class=a {}>Quote</span><span class=a style='left:10px'>words</span>"
        self.assertEqual(self.look(page.format("aria-hidden=true style='pointer-events:none;user-select:none'")), [])
        self.assertEqual(self.kinds(page.format("aria-hidden=true")), ["Overlap"])

    def test_cut_off(self):
        box = "<div style='width:50px;white-space:nowrap;overflow:{};{}'>{}</div>"
        self.assertEqual(self.kinds(box.format("hidden", "", "Portfolio overview")), ["Cut off"])
        self.assertEqual(self.kinds(box.format("hidden", "text-overflow:ellipsis", "Portfolio overview")), [])
        self.assertEqual(self.look(box.format("hidden", "text-overflow:ellipsis", "1.234.567,89 €")),
                         [("Shortened number", '"1.234.567,89 €"')])
        # in a flex box there is no "…"
        self.assertEqual(self.kinds(box.format("hidden", "display:flex;text-overflow:ellipsis", "Portfolio overview")), ["Cut off"])
        self.assertEqual(self.kinds(box.format("auto", "", "Portfolio overview")), [])
        self.assertEqual(self.kinds("<div style='height:0;overflow:hidden'>A folded away card</div>"), [])
        clamp = "<div style='width:80px;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:1;overflow:hidden'>{}</div>"
        self.assertEqual(self.kinds(clamp.format("a long description of a plugin")), [])

    def test_an_amount_in_any_currency_is_not_shortened(self):
        box = "<div style='width:50px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>{}</div>"
        for text in ("Value 1.234.567 ¥", "Value CHF 1’234’567.89", "Wert 1.234.567,89 kr", "₹12,34,567 in all", "¥1,234,567"):
            self.assertEqual(self.kinds(box.format(text)), ["Shortened number"], text)
        for text in ("Blue chips of the DAX 40 index", "Krypto 24 Stunden lang", "No amount at all in here"):
            self.assertEqual(self.kinds(box.format(text)), [], text)

    def test_text_beside_its_card(self):
        card = "<div style='margin-left:20px;width:80px;{}'><div>{}</div></div>"
        frame = "border:1px solid #888;border-radius:8px"
        self.assertEqual(self.look(card.format(frame, "CHF\u00a014’045.69")), [("Outside its box", '"CHF 14’045.69"')])
        self.assertEqual(self.kinds(card.format("border-radius:8px;background:#ccc", "CHF\u00a014’045.69")), ["Outside its box"])
        self.assertEqual(self.look(card.format(frame, "14 CHF")), [])
        self.assertEqual(self.look(card.format("", "CHF\u00a014’045.69")), [])
        self.assertEqual(self.look(card.format(frame + ";overflow-x:auto", "CHF\u00a014’045.69")), [])

    def test_a_chart_learns_how_large_the_texts_are(self):
        with open(os.path.join(ROOT, "frontend", "src", "textScale.js"), encoding="utf-8") as f:
            code = f.read().split("\n", 1)[1].replace("export ", "")   # without React: only what it is asked for
        self.page.set_content("<p>Text</p>")
        self.page.evaluate("(code) => { window.scale = new Function('useSyncExternalStore', code + '; return useTextScale')((listen, now) => { listen(() => {}); return now(); }); scale(); }", code)
        self.assertEqual(self.page.evaluate("() => scale()"), 1)
        self.page.evaluate(ui_check.ZOOM, 1.3)
        self.page.wait_for_function("() => scale() === 1.3")
        self.page.evaluate(ui_check.UNZOOM)
        self.page.wait_for_function("() => scale() === 1")

    def test_a_box_for_scrolling_down_is_not_pushed_sideways(self):
        box = "<div class='{}' style='width:80px;overflow:auto;white-space:nowrap'>Close the large chart</div>"
        self.assertEqual(self.kinds(box.format("overflow-y-auto")), ["Cut off"])
        self.assertEqual(self.kinds(box.format("overflow-x-auto")), [])

    def test_fields(self):
        self.assertEqual(self.kinds("<input style='width:60px' placeholder='Search for a name or a ticker'>"), ["Cut off"])
        self.assertEqual(self.kinds("<input style='width:300px' placeholder='Search'><input type=checkbox>"), [])
        self.assertEqual(self.kinds("<input style='width:60px;text-overflow:ellipsis' placeholder='Search for a name or a ticker'>"), [])
        # the padding counts once: 84 px are left for the words
        padded = "<input style='box-sizing:border-box;width:200px;border:1px solid;padding:0 84px 0 30px;text-overflow:ellipsis' value='{}'>"
        self.assertEqual(self.kinds(padded.format("1.234 €")), [])
        self.assertEqual(self.kinds(padded.format("1.234.567,89 €")), ["Shortened number"])
        self.assertEqual(self.kinds("<input style='width:12px;text-overflow:ellipsis' value='World index'>"), ["Cut off"])
        self.assertEqual(self.kinds("<input style='width:60px;text-overflow:ellipsis' value='1.234.567,89 €'>"), ["Shortened number"])

    def test_under_the_fixed_bars(self):
        bar = "<nav style='position:fixed;left:0;right:0;{}:0;height:50px;background:#000;color:#fff'>Bar</nav>"
        rows = "".join(f"<div>row {i}</div>" for i in range(60))
        self.assertIn(("Under bottom bar", '"row 59"'), self.look(rows + bar.format("bottom")))
        self.assertEqual(self.look(rows + "<div style='height:60px'></div>" + bar.format("bottom")), [])
        self.assertIn(("Under header", '"row 0"'), self.look(rows + bar.format("top")))
        self.assertEqual(self.look("<div style='height:60px'></div>" + rows + bar.format("top")), [])

    def test_small_buttons(self):
        button = "<button style='width:{}px;height:{}px'>x</button>"
        self.assertEqual(self.look(button.format(30, 44)), [("Small button", '"x" 30×44')])
        self.assertEqual(self.look(button.format(44, 44)), [])
        self.assertEqual(self.look("<p>Read <button>more</button> about it.</p>"), [])
        self.assertEqual(self.kinds("<div>Name <button style='background:#ccc'>Edit</button></div>"), ["Small button"])
        self.assertEqual(self.look(f"<label style='display:block;height:44px'>Name {button.format(20, 20)}</label>"), [])
        link = "<a href='/x' style='{}'>Sources</a>"
        self.assertEqual(self.kinds(link.format("display:block;height:20px")), ["Small button"])
        self.assertEqual(self.look(link.format("display:block;height:44px")), [])
        self.assertEqual(self.look("<p>See the " + link.format("") + " below.</p>"), [])
        stretched = ("<style>.s::after{content:'';position:absolute;inset:0}</style>"
                     "<div style='position:relative;width:200px;height:80px'><button class=s>open</button></div>")
        self.assertEqual(self.look(stretched), [])

    def test_small_text_and_android_text_zoom(self):
        small = "<div style='font-size:{}px'>fine print</div>"
        self.assertEqual(self.look(small.format(10)), [("Small text", '"fine print" 10px')])
        self.assertEqual(self.look(small.format(11)), [])
        self.assertEqual(self.look(small.format(10), size="360@130"), [])
        # the page is left as it was
        self.look("<div class=fine>fine print</div>", size="360@130")
        self.assertIsNone(self.page.evaluate("() => document.querySelector('div').getAttribute('style') || null"))
        # the text grows, the box does not
        self.assertEqual(self.kinds("<div style='width:70px;white-space:nowrap;overflow:hidden'>Overview</div>"), [])
        self.assertEqual(self.kinds("<div style='width:70px;white-space:nowrap;overflow:hidden'>Overview</div>", size="360@130"),
                         ["Cut off"])
        scaled = "<svg width=100 height=20 viewBox='0 0 200 40'><text x=0 y=30 font-size=14>axis</text></svg>"
        self.assertEqual(self.look(scaled), [("Small text", '"axis" 7px')])


if __name__ == "__main__":
    unittest.main()
