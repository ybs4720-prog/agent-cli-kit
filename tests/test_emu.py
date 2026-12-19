import io, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import emu

XML = """<?xml version='1.0' encoding='UTF-8'?>
<hierarchy rotation="0">
 <node class="android.widget.FrameLayout" text="" content-desc="" clickable="false" bounds="[0,0][1080,2400]">
  <node class="android.widget.TextView" text="Network &amp; internet" content-desc="" clickable="false" bounds="[100,200][500,300]"/>
  <node class="android.widget.Button" text="" content-desc="Search settings" clickable="true" bounds="[0,100][1080,180]"/>
  <node class="android.widget.Button" text="Share" content-desc="" clickable="true" bounds="[10,500][210,600]"/>
  <node class="android.widget.Button" text="Share to story" content-desc="" clickable="true" bounds="[10,700][210,800]"/>
  <node class="android.widget.Button" text="Next" content-desc="" clickable="true" bounds="[800,2200][1000,2300]"/>
  <node class="android.widget.ImageView" text="" content-desc="" clickable="true" bounds="[0,0][10,10]"/>
 </node>
</hierarchy>"""


class EmuPure(unittest.TestCase):
    def setUp(self):
        self.nodes = emu.parse_nodes(XML)

    def test_parse_keeps_only_labelled_nodes(self):
        self.assertEqual([n["label"] for n in self.nodes],
                         ["Network & internet", "Search settings", "Share", "Share to story", "Next"])

    def test_centre_point_and_clickable(self):
        n = self.nodes[0]
        self.assertEqual(n["xy"], (300, 250))
        self.assertFalse(n["click"])
        self.assertEqual(self.nodes[1]["cls"], "Button")

    def test_exact_match_beats_substring(self):
        ns, exact = emu.match(self.nodes, "share")
        self.assertTrue(exact)
        self.assertEqual([n["label"] for n in ns], ["Share"])

    def test_substring_match_can_be_ambiguous(self):
        ns, exact = emu.match(self.nodes, "shar")
        self.assertFalse(exact)
        self.assertEqual(len(ns), 2)

    def test_no_match(self):
        self.assertEqual(emu.match(self.nodes, "missing"), ([], False))

    def test_guard(self):
        self.assertEqual(emu.guarded("Share to story"), "share")
        self.assertEqual(emu.guarded("게시"), "게시")
        self.assertIsNone(emu.guarded("Next"))
        self.assertEqual(emu.guarded("Wipe data", ["wipe"]), "wipe")

    def test_bad_xml_raises(self):
        with self.assertRaises(emu.ET.ParseError):
            emu.parse_nodes("ERROR: could not get idle state.")


class EmuTapFlow(unittest.TestCase):
    """Runs the real `tap` command path with adb replaced by a recorder."""

    def run_tap(self, *argv):
        calls = []

        def fake_adb(*a, **kw):
            calls.append(a)
            if a[:2] == ("exec-out", "cat"):
                return XML.encode()
            if a == ("devices",):
                return "List of devices attached\nemulator-5554\tdevice"
            if a[:2] == ("shell", "getprop"):
                return "1"
            return ""

        old_adb, old_argv, old_out = emu.adb, sys.argv, sys.stdout
        emu.adb, sys.argv, sys.stdout = fake_adb, ["emu.py", "tap", *argv], io.StringIO()
        try:
            code = 0
            try:
                emu.main()
            except SystemExit as e:
                code = e.code
            return code, sys.stdout.getvalue(), [c for c in calls if c[:2] == ("shell", "input")]
        finally:
            emu.adb, sys.argv, sys.stdout = old_adb, old_argv, old_out

    def test_safe_label_is_tapped_at_centre(self):
        code, text, taps = self.run_tap("Next")
        self.assertEqual(code, 0)
        self.assertEqual(taps, [("shell", "input", "tap", "900", "2250")])

    def test_guarded_label_is_plan_only(self):
        code, text, taps = self.run_tap("Share")
        self.assertEqual(code, 3)
        self.assertIn("PLAN ONLY", text)
        self.assertEqual(taps, [])

    def test_guarded_label_with_confirm(self):
        code, text, taps = self.run_tap("Share", "--confirm")
        self.assertEqual(code, 0)
        self.assertEqual(taps, [("shell", "input", "tap", "110", "550")])

    def test_ambiguous_exits_2_without_tapping(self):
        code, text, taps = self.run_tap("shar")
        self.assertEqual(code, 2)
        self.assertEqual(taps, [])

    def test_missing_label_exits_1(self):
        code, text, taps = self.run_tap("nothing here")
        self.assertEqual(code, 1)
        self.assertIn("fix:", text)
        self.assertEqual(taps, [])


if __name__ == "__main__":
    unittest.main()
