#!/usr/bin/env python3
"""Static C# 5.0 syntax sanity checker.

Flags C# 6+ constructs outside comments and string/char literals, plus
interpolated string openers ($", $@", @$") in code state.
"""

import re
import sys

FORBIDDEN_PATTERNS = (
    ("null-conditional member access", re.compile(r"\?\.")),
    ("null-conditional element access", re.compile(r"\?\[")),
    ("lambda or expression-bodied member", re.compile(r"=>")),
    ("nameof", re.compile(r"\bnameof\s*\(")),
    ("out var", re.compile(r"\bout\s+var\b")),
    ("using var or using static", re.compile(r"\busing\s+(?:var|static)\b")),
    ("target-typed new()", re.compile(r"\bnew\s*\(\s*\)")),
    ("record", re.compile(r"\brecord\b")),
    ("exception filter", re.compile(r"\)\s*when\s*\(")),
    ("auto-property initializer", re.compile(r"\{\s*get;\s*(?:(?:private\s+)?set;\s*)?\}\s*=")),
    ("throw expression", re.compile(r"\?\?\s*throw\b")),
    ("default literal", re.compile(r"\bdefault\s*[;,)]")),
    ("digit separator", re.compile(r"\b\d+_\d")),
    ("binary literal", re.compile(r"\b0[bB][01]")),
    ("pattern matching is not/is var", re.compile(r"\bis\s+(?:not|var)\b")),
    ("System.Text.Json", re.compile(r"System\.Text\.Json")),
)


def strip_code(text):
    """Return (blanked_code, violations) for C# source text.

    Comments and string/char literal contents are replaced with spaces while
    preserving newlines so line numbers remain exact.
    """
    n = len(text)
    out = []
    violations = []
    i = 0
    line = 1

    STATE_CODE = 0
    STATE_LINE_COMMENT = 1
    STATE_BLOCK_COMMENT = 2
    STATE_STRING = 3
    STATE_VERBATIM_STRING = 4
    STATE_CHAR = 5

    state = STATE_CODE

    while i < n:
        ch = text[i]

        if state == STATE_CODE:
            if ch == "/" and i + 1 < n and text[i + 1] == "/":
                out.append("  ")
                i += 2
                state = STATE_LINE_COMMENT
                continue
            if ch == "/" and i + 1 < n and text[i + 1] == "*":
                out.append("  ")
                i += 2
                state = STATE_BLOCK_COMMENT
                continue
            if text.startswith('$@"', i) or text.startswith('@$"', i):
                violations.append((line, "interpolated string"))
                out.append(' @"')
                i += 3
                state = STATE_VERBATIM_STRING
                continue
            if text.startswith('$"', i):
                violations.append((line, "interpolated string"))
                out.append(' "')
                i += 2
                state = STATE_STRING
                continue
            if text.startswith('@"', i):
                out.append('@"')
                i += 2
                state = STATE_VERBATIM_STRING
                continue
            if ch == '"':
                out.append('"')
                i += 1
                state = STATE_STRING
                continue
            if ch == "'":
                out.append("'")
                i += 1
                state = STATE_CHAR
                continue
            out.append(ch)
            if ch == "\n":
                line += 1
            i += 1

        elif state == STATE_LINE_COMMENT:
            if ch == "\n":
                out.append("\n")
                line += 1
                state = STATE_CODE
            else:
                out.append(" ")
            i += 1

        elif state == STATE_BLOCK_COMMENT:
            if ch == "*" and i + 1 < n and text[i + 1] == "/":
                out.append("  ")
                i += 2
                state = STATE_CODE
            else:
                if ch == "\n":
                    out.append("\n")
                    line += 1
                else:
                    out.append(" ")
                i += 1

        elif state == STATE_STRING:
            if ch == "\\":
                if i + 1 < n:
                    if text[i + 1] == "\n":
                        out.append(" \n")
                        line += 1
                    else:
                        out.append("  ")
                    i += 2
                else:
                    out.append(" ")
                    i += 1
            elif ch == '"':
                out.append('"')
                i += 1
                state = STATE_CODE
            else:
                if ch == "\n":
                    out.append("\n")
                    line += 1
                else:
                    out.append(" ")
                i += 1

        elif state == STATE_VERBATIM_STRING:
            if ch == '"':
                if i + 1 < n and text[i + 1] == '"':
                    out.append("  ")
                    i += 2
                else:
                    out.append('"')
                    i += 1
                    state = STATE_CODE
            else:
                if ch == "\n":
                    out.append("\n")
                    line += 1
                else:
                    out.append(" ")
                i += 1

        elif state == STATE_CHAR:
            if ch == "\\":
                if i + 1 < n:
                    if text[i + 1] == "\n":
                        out.append(" \n")
                        line += 1
                    else:
                        out.append("  ")
                    i += 2
                else:
                    out.append(" ")
                    i += 1
            elif ch == "'":
                out.append("'")
                i += 1
                state = STATE_CODE
            else:
                if ch == "\n":
                    out.append("\n")
                    line += 1
                else:
                    out.append(" ")
                i += 1

    return "".join(out), violations


def check_source(text):
    """Return list of (line_num, construct_name, source_line_snippet)."""
    lines = text.splitlines()
    blanked, lexer_violations = strip_code(text)
    hits = []

    for line_num, name in lexer_violations:
        snippet = lines[line_num - 1].strip() if 1 <= line_num <= len(lines) else ""
        hits.append((line_num, name, snippet))

    for name, pattern in FORBIDDEN_PATTERNS:
        for m in pattern.finditer(blanked):
            line_num = blanked.count("\n", 0, m.start()) + 1
            snippet = lines[line_num - 1].strip() if 1 <= line_num <= len(lines) else ""
            hits.append((line_num, name, snippet))

    hits.sort(key=lambda item: (item[0], item[1]))
    return hits


def main(argv):
    if not argv:
        sys.stderr.write("Usage: check_csharp5.py <file.cs>...\n")
        return 2

    failed = False
    for path in argv:
        with open(path, "r", encoding="utf-8-sig") as f:
            source = f.read()
        for line_num, name, snippet in check_source(source):
            sys.stderr.write(
                "{0}:{1}: forbidden C# 6+ construct '{2}': {3}\n".format(
                    path, line_num, name, snippet
                )
            )
            failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
