import copy
import json
import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_PATH = REPO_ROOT / "fixtures" / "idm_popups_captured.json"
SOURCE_PATH = REPO_ROOT / "src" / "IDMWatcher.cs"
TOOLS_DIR = REPO_ROOT / "tools"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import check_csharp5  # noqa: E402


DIALOG_CLASS = "#32770"
IE_SERVER_CLASS = "Internet Explorer_Server"
TITLE_PREFIX = "Internet Download Manager"
REMINDER_TEXT = "days left to use Internet Download Manager"
EXPIRED_TEXT_A = "Trial period is over"
EXPIRED_TEXT_B = "has not been registered for 30 days"
REMINDER_NO_BUTTON_ID = 7
EXPIRED_OK_BUTTON_ID = 2
EXPIRED_OK_FALLBACK_BUTTON_ID = 1


def ascii_upper(value):
    """Emulate StringComparison.OrdinalIgnoreCase ASCII-only folding."""
    if value is None:
        return ""
    chars = []
    for ch in value:
        code = ord(ch)
        if 97 <= code <= 122:
            chars.append(chr(code - 32))
        else:
            chars.append(ch)
    return "".join(chars)


def ordinal_contains_ignore_case(haystack, needle):
    if haystack is None or needle is None:
        return False
    return ascii_upper(needle) in ascii_upper(haystack)


def is_idm_process(process_name):
    if not process_name:
        return False
    return ascii_upper(process_name[:3]) == "IDM"


def find_button_by_id(children, button_id):
    for child in children:
        if child.get("controlClass") == "Button" and child.get("id") == button_id:
            return child
    return None


def has_static_containing(children, needle):
    for child in children:
        if (
            child.get("controlClass") == "Static"
            and ordinal_contains_ignore_case(child.get("text"), needle)
        ):
            return True
    return False


def evaluate(window):
    """Python reference mirror of IDMWatcher.PopupRuleEngine.Evaluate."""
    if not window or not is_idm_process(window.get("process")):
        return "IGNORE", None

    if window.get("windowClass") != DIALOG_CLASS:
        return "IGNORE", None

    children = window.get("children")
    if children is None:
        return "IGNORE", None

    title = window.get("title")
    if not title:
        for child in children:
            if child.get("controlClass") == IE_SERVER_CLASS:
                return "PRICING_MODAL", None
        return "IGNORE", None

    if not title.startswith(TITLE_PREFIX):
        return "IGNORE", None

    if has_static_containing(children, REMINDER_TEXT):
        no_btn = find_button_by_id(children, REMINDER_NO_BUTTON_ID)
        if no_btn is not None:
            return "TRIAL_REMINDER", no_btn["id"]

    if has_static_containing(children, EXPIRED_TEXT_A) or has_static_containing(
        children, EXPIRED_TEXT_B
    ):
        ok_btn = find_button_by_id(children, EXPIRED_OK_BUTTON_ID)
        if ok_btn is None:
            ok_btn = find_button_by_id(children, EXPIRED_OK_FALLBACK_BUTTON_ID)
        if ok_btn is not None:
            return "EXPIRED_ALERT", ok_btn["id"]

    return "IGNORE", None


def planned_action(window, mode="close", dry_run=False):
    kind, button_id = evaluate(window)
    if kind == "IGNORE":
        return {"kind": "IGNORE", "op": "NOOP", "wParam": None}
    if dry_run:
        return {"kind": kind, "op": "DRY_RUN", "wParam": button_id}
    if mode == "hide":
        return {"kind": kind, "op": "SHOW_WINDOW_HIDE", "wParam": None}
    if kind == "PRICING_MODAL":
        return {"kind": kind, "op": "WM_CLOSE_WITH_CANCEL_FALLBACK", "wParam": 2}
    if kind == "TRIAL_REMINDER":
        return {"kind": kind, "op": "WM_COMMAND", "wParam": button_id}
    if kind == "EXPIRED_ALERT":
        return {"kind": kind, "op": "WM_COMMAND", "wParam": button_id}
    raise AssertionError("Unexpected popup kind: " + kind)


def load_captured_fixtures():
    with open(FIXTURE_PATH, "r", encoding="utf-8-sig") as f:
        return json.load(f)


class TestCapturedFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = load_captured_fixtures()

    def test_inventory_has_all_three_captured_popups(self):
        self.assertEqual(len(self.fixtures), 3)
        results = [evaluate(entry) for entry in self.fixtures]
        self.assertEqual(
            results,
            [
                ("PRICING_MODAL", None),
                ("TRIAL_REMINDER", 7),
                ("EXPIRED_ALERT", 2),
            ],
        )

    def test_fixture_0_pricing_modal(self):
        self.assertEqual(evaluate(self.fixtures[0]), ("PRICING_MODAL", None))

    def test_fixture_1_trial_reminder(self):
        self.assertEqual(evaluate(self.fixtures[1]), ("TRIAL_REMINDER", 7))

    def test_fixture_2_expired_alert(self):
        self.assertEqual(evaluate(self.fixtures[2]), ("EXPIRED_ALERT", 2))

    def test_pricing_modal_late_initializing_ie_server(self):
        modal = copy.deepcopy(self.fixtures[0])
        ie_children = [
            c for c in modal["children"] if c["controlClass"] == IE_SERVER_CLASS
        ]
        self.assertEqual(len(ie_children), 1)

        modal["children"] = [
            c for c in modal["children"] if c["controlClass"] != IE_SERVER_CLASS
        ]
        self.assertEqual(evaluate(modal), ("IGNORE", None))

        modal["children"].append(ie_children[0])
        self.assertEqual(evaluate(modal), ("PRICING_MODAL", None))


class TestCapturedExpiredAlert(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_alert = load_captured_fixtures()[2]

    def test_unchanged_captured_alert(self):
        self.assertEqual(evaluate(self.base_alert), ("EXPIRED_ALERT", 2))

    def test_only_trial_period_is_over_phrase(self):
        alert = copy.deepcopy(self.base_alert)
        for child in alert["children"]:
            if child["id"] == 65535:
                child["text"] = "Trial period is over."
        self.assertEqual(evaluate(alert), ("EXPIRED_ALERT", 2))

    def test_only_30_days_phrase(self):
        alert = copy.deepcopy(self.base_alert)
        for child in alert["children"]:
            if child["id"] == 65535:
                child["text"] = "IDM has not been registered for 30 days."
        self.assertEqual(evaluate(alert), ("EXPIRED_ALERT", 2))

    def test_other_version_title_matches(self):
        alert = copy.deepcopy(self.base_alert)
        alert["title"] = "Internet Download Manager 7.1"
        self.assertEqual(evaluate(alert), ("EXPIRED_ALERT", 2))

    def test_button_id_1_fallback_matches(self):
        alert = copy.deepcopy(self.base_alert)
        for child in alert["children"]:
            if child["controlClass"] == "Button":
                child["id"] = 1
        self.assertEqual(evaluate(alert), ("EXPIRED_ALERT", 1))

    def test_button_id_2_takes_priority_over_id_1(self):
        alert = copy.deepcopy(self.base_alert)
        alert["children"].insert(
            0,
            {"id": 1, "controlClass": "Button", "text": "OK", "enabled": True},
        )
        self.assertEqual(evaluate(alert), ("EXPIRED_ALERT", 2))

    def test_wrong_button_id_3_returns_ignore(self):
        alert = copy.deepcopy(self.base_alert)
        for child in alert["children"]:
            if child["controlClass"] == "Button":
                child["id"] = 3
        self.assertEqual(evaluate(alert), ("IGNORE", None))

    def test_missing_button_returns_ignore(self):
        alert = copy.deepcopy(self.base_alert)
        alert["children"] = [
            c for c in alert["children"] if c["controlClass"] != "Button"
        ]
        self.assertEqual(evaluate(alert), ("IGNORE", None))

    def test_non_idm_process_returns_ignore(self):
        alert = copy.deepcopy(self.base_alert)
        alert["process"] = "notepad"
        self.assertEqual(evaluate(alert), ("IGNORE", None))

    def test_empty_icon_static_20_does_not_interfere(self):
        icon_statics = [
            c
            for c in self.base_alert["children"]
            if c["controlClass"] == "Static" and c["id"] == 20 and c["text"] == ""
        ]
        self.assertEqual(len(icon_statics), 1)
        alert_without_icon = copy.deepcopy(self.base_alert)
        alert_without_icon["children"] = [
            c for c in alert_without_icon["children"] if c["id"] != 20
        ]
        self.assertEqual(evaluate(self.base_alert), ("EXPIRED_ALERT", 2))
        self.assertEqual(evaluate(alert_without_icon), ("EXPIRED_ALERT", 2))


class TestOrdinalCasing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = load_captured_fixtures()

    def test_title_prefix_is_case_sensitive(self):
        alert = copy.deepcopy(self.fixtures[2])
        alert["title"] = "internet download manager"
        self.assertEqual(evaluate(alert), ("IGNORE", None))

    def test_window_class_must_be_exact(self):
        modal = copy.deepcopy(self.fixtures[0])
        modal["windowClass"] = " #32770"
        self.assertEqual(evaluate(modal), ("IGNORE", None))

    def test_static_text_ascii_case_insensitive(self):
        alert = copy.deepcopy(self.fixtures[2])
        for child in alert["children"]:
            if child["id"] == 65535:
                child["text"] = "TRIAL PERIOD IS OVER"
        self.assertEqual(evaluate(alert), ("EXPIRED_ALERT", 2))

    def test_turkish_dotted_i_in_static_text_does_not_match(self):
        alert = copy.deepcopy(self.fixtures[2])
        for child in alert["children"]:
            if child["id"] == 65535:
                child["text"] = "TR\u0130AL PER\u0130OD \u0130S OVER"
        self.assertEqual(evaluate(alert), ("IGNORE", None))

    def test_turkish_dotted_i_in_process_name_does_not_match(self):
        self.assertTrue(is_idm_process("idman"))
        self.assertFalse(is_idm_process("\u0130DMan"))


class TestNegatives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = load_captured_fixtures()

    def test_idm_main_window_ignored(self):
        main_win = {
            "process": "IDMan",
            "title": "Internet Download Manager 6.43",
            "windowClass": "#32770",
            "children": [
                {"id": 1001, "controlClass": "SysListView32", "text": ""},
                {"id": 1002, "controlClass": "ToolbarWindow32", "text": ""},
            ],
        }
        self.assertEqual(evaluate(main_win), ("IGNORE", None))

    def test_download_progress_dialog_ignored(self):
        progress = {
            "process": "IDMan",
            "title": "42% file.zip",
            "windowClass": "#32770",
            "children": [
                {"id": 65535, "controlClass": "Static", "text": "Downloading..."},
                {"id": 101, "controlClass": "Button", "text": "Pause"},
                {"id": 2, "controlClass": "Button", "text": "Cancel"},
            ],
        }
        self.assertEqual(evaluate(progress), ("IGNORE", None))

    def test_reminder_under_notepad_ignored(self):
        win = copy.deepcopy(self.fixtures[1])
        win["process"] = "notepad"
        self.assertEqual(evaluate(win), ("IGNORE", None))

    def test_pricing_modal_with_ieframe_class_ignored(self):
        win = copy.deepcopy(self.fixtures[0])
        win["windowClass"] = "IEFrame"
        self.assertEqual(evaluate(win), ("IGNORE", None))

    def test_pricing_modal_with_non_empty_title_ignored(self):
        win = copy.deepcopy(self.fixtures[0])
        win["title"] = "Internet Download Manager"
        self.assertEqual(evaluate(win), ("IGNORE", None))

    def test_reminder_without_button_7_ignored(self):
        win = copy.deepcopy(self.fixtures[1])
        win["children"] = [c for c in win["children"] if c["id"] != 7]
        self.assertEqual(evaluate(win), ("IGNORE", None))

    def test_idm_titled_dialog_with_unrelated_static_ignored(self):
        win = {
            "process": "IDMan",
            "title": "Internet Download Manager Options",
            "windowClass": "#32770",
            "children": [
                {"id": 65535, "controlClass": "Static", "text": "Proxy settings"},
                {"id": 1, "controlClass": "Button", "text": "OK"},
                {"id": 2, "controlClass": "Button", "text": "Cancel"},
            ],
        }
        self.assertEqual(evaluate(win), ("IGNORE", None))


class TestProcessMatching(unittest.TestCase):
    def test_matching_process_names(self):
        for name in ("IDMan", "idman", "IDMIntegrator64"):
            with self.subTest(name=name):
                self.assertTrue(is_idm_process(name))

    def test_non_matching_process_names(self):
        for name in ("notepad", "", None, "\u0130DMan"):
            with self.subTest(name=name):
                self.assertFalse(is_idm_process(name))


class TestActionPlanning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = load_captured_fixtures()

    def test_close_mode_actions(self):
        self.assertEqual(
            planned_action(self.fixtures[0], mode="close", dry_run=False),
            {"kind": "PRICING_MODAL", "op": "WM_CLOSE_WITH_CANCEL_FALLBACK", "wParam": 2},
        )
        self.assertEqual(
            planned_action(self.fixtures[1], mode="close", dry_run=False),
            {"kind": "TRIAL_REMINDER", "op": "WM_COMMAND", "wParam": 7},
        )
        self.assertEqual(
            planned_action(self.fixtures[2], mode="close", dry_run=False),
            {"kind": "EXPIRED_ALERT", "op": "WM_COMMAND", "wParam": 2},
        )

        fallback_alert = copy.deepcopy(self.fixtures[2])
        for child in fallback_alert["children"]:
            if child["controlClass"] == "Button":
                child["id"] = 1
        self.assertEqual(
            planned_action(fallback_alert, mode="close", dry_run=False),
            {"kind": "EXPIRED_ALERT", "op": "WM_COMMAND", "wParam": 1},
        )

    def test_hide_mode_actions(self):
        for entry, expected_kind in zip(
            self.fixtures, ("PRICING_MODAL", "TRIAL_REMINDER", "EXPIRED_ALERT")
        ):
            with self.subTest(kind=expected_kind):
                self.assertEqual(
                    planned_action(entry, mode="hide", dry_run=False),
                    {"kind": expected_kind, "op": "SHOW_WINDOW_HIDE", "wParam": None},
                )

    def test_dry_run_actions(self):
        self.assertEqual(
            planned_action(self.fixtures[0], mode="close", dry_run=True),
            {"kind": "PRICING_MODAL", "op": "DRY_RUN", "wParam": None},
        )
        self.assertEqual(
            planned_action(self.fixtures[1], mode="close", dry_run=True),
            {"kind": "TRIAL_REMINDER", "op": "DRY_RUN", "wParam": 7},
        )
        self.assertEqual(
            planned_action(self.fixtures[2], mode="hide", dry_run=True),
            {"kind": "EXPIRED_ALERT", "op": "DRY_RUN", "wParam": 2},
        )


class TestCSharpSourceIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE_PATH.read_text(encoding="utf-8")
        cls.stripped, _ = check_csharp5.strip_code(cls.source)

    def test_required_tokens_present(self):
        required_tokens = [
            "class PopupRuleEngine",
            "class WinEventWatcher",
            r"Local\\IDMWatcher_SingleInstance",
            "SetWinEventHook",
            "UnhookWinEvent",
            "EVENT_OBJECT_SHOW",
            "EVENT_OBJECT_NAMECHANGE",
            "WINEVENT_OUTOFCONTEXT",
            "GetAncestor",
            "GA_ROOT",
            "EnumWindows",
            "EnumChildWindows",
            "Application.Run",
            "--mode=",
            "close",
            "hide",
            "--dry-run",
            "IDMWatcher.log",
            "Path.GetTempPath",
            "PostMessage",
            "ShowWindow",
            "WM_CLOSE",
            "WM_COMMAND",
            "SW_HIDE",
            "CharSet.Unicode",
            "#32770",
            "Internet Explorer_Server",
            "Internet Download Manager",
            "days left to use Internet Download Manager",
            "Trial period is over",
            "has not been registered for 30 days",
            "PRICING_MODAL",
            "TRIAL_REMINDER",
            "EXPIRED_ALERT",
            "IGNORE",
        ]
        for token in required_tokens:
            with self.subTest(token=token):
                self.assertIn(token, self.source)

    def test_win32_and_rule_constants(self):
        expected_patterns = [
            r"EVENT_OBJECT_SHOW\s*=\s*0x8002\b",
            r"EVENT_OBJECT_NAMECHANGE\s*=\s*0x800C\b",
            r"GA_ROOT\s*=\s*2\b",
            r"WM_CLOSE\s*=\s*0x0010\b",
            r"WM_COMMAND\s*=\s*0x0111\b",
            r"CooldownMs\s*=\s*500\b",
            r"ExpiredOkButtonId\s*=\s*2\b",
            r"ExpiredOkFallbackButtonId\s*=\s*1\b",
        ]
        for pattern in expected_patterns:
            with self.subTest(pattern=pattern):
                self.assertRegex(self.source, pattern)

    def test_static_win_event_delegate_field(self):
        self.assertRegex(
            self.source,
            r"static\s+(readonly\s+)?NativeMethods\.WinEventDelegate\s+\w+",
        )

    def test_ordinal_and_turkish_locale_hygiene(self):
        forbidden = [
            r"\.To(?:Lower|Upper)(?:Invariant)?\s*\(",
            r"\bCurrentCulture\b",
            r"\bInvariantCultureIgnoreCase\b",
        ]
        for pattern in forbidden:
            with self.subTest(pattern=pattern):
                self.assertNotRegex(self.stripped, pattern)

        source_lines = self.source.splitlines()
        stripped_lines = self.stripped.splitlines()
        for lineno, (orig_line, blank_line) in enumerate(
            zip(source_lines, stripped_lines), start=1
        ):
            for call in (".StartsWith(", ".EndsWith(", "string.Equals("):
                if call in blank_line:
                    self.assertIn(
                        "StringComparison.Ordinal",
                        orig_line,
                        "Line {0} uses {1} without StringComparison.Ordinal: {2}".format(
                            lineno, call, orig_line.strip()
                        ),
                    )

        self.assertRegex(
            self.source,
            r'\.StartsWith\(\s*"IDM"\s*,\s*StringComparison\.OrdinalIgnoreCase\s*\)',
        )

    def test_no_hardcoded_idm_version(self):
        self.assertNotRegex(self.source, r"\b6\.\d{2}\b")

    def test_balanced_delimiters(self):
        pairs = {"{": "}", "[": "]", "(": ")"}
        closing = {v: k for k, v in pairs.items()}
        stack = []
        for ch in self.stripped:
            if ch in pairs:
                stack.append(ch)
            elif ch in closing:
                self.assertTrue(stack, "Unmatched closing delimiter '{0}'".format(ch))
                top = stack.pop()
                self.assertEqual(
                    top,
                    closing[ch],
                    "Mismatched delimiter '{0}' vs '{1}'".format(top, ch),
                )
        self.assertEqual(stack, [], "Unclosed delimiters remaining: {0}".format(stack))

    def test_csharp5_syntax_gate_passes(self):
        self.assertEqual(check_csharp5.check_source(self.source), [])


class TestCSharp5Checker(unittest.TestCase):
    def test_flags_forbidden_constructs_in_code(self):
        sample = "\n".join(
            [
                'string a = $"x{y}";',
                "int.TryParse(s, out var x);",
                "var b = obj?.Prop;",
                "Func<int, int> f = x => x;",
                "string n = nameof(x);",
            ]
        )
        hits = check_csharp5.check_source(sample)
        names = [h[1] for h in hits]
        lines = [h[0] for h in hits]
        self.assertEqual(
            names,
            [
                "interpolated string",
                "out var",
                "null-conditional member access",
                "lambda or expression-bodied member",
                "nameof",
            ],
        )
        self.assertEqual(lines, [1, 2, 3, 4, 5])

    def test_ignores_forbidden_tokens_in_comments_and_strings(self):
        sample = "\n".join(
            [
                '// $"x{y}" out var x a?.b x => x nameof(x)',
                '/* $"x{y}" out var x a?.b x => x nameof(x) */',
                'string s1 = "$\"x{y}\" out var x a?.b x => x nameof(x)";',
                'string s2 = @"$""x{y}"" out var x a?.b x => x nameof(x)";',
            ]
        )
        self.assertEqual(check_csharp5.check_source(sample), [])

    def test_reports_exact_line_numbers_across_multiline_comments(self):
        sample = "\n".join(
            [
                "/* line 1",
                "   line 2 => ignored",
                "   line 3 */",
                "int ok = 1;",
                "var bad = a?.b;",
            ]
        )
        hits = check_csharp5.check_source(sample)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][0], 5)
        self.assertEqual(hits[0][1], "null-conditional member access")


if __name__ == "__main__":
    unittest.main()
