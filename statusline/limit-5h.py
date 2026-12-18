#!/usr/bin/python3 -I
"""ccstatusline custom-command widget: the 5-hour limit, only when Claude Code reports one.

Reads the Claude Code statusline JSON on stdin, and nothing else. With a number in
rate_limits.five_hour.used_percentage it prints the percent used and the time gone by in the
window:  5h: 42.0% 1h30m  (needs preserveColors: true on the widget). Without a usable reset time
it leaves the timer out.

With no such number it prints nothing, and ccstatusline then drops the widget and one of the
separators beside it. An account with no 5-hour limit never has one. Any other account has none
until a session's first response, and after a window resets until the next response.
ccstatusline's own session-usage and block-timer widgets can't do this: when the field is missing
they ask the usage API, which answers 0 for an account with no limit.

It always exits 0: ccstatusline shows a failed widget as "[Exit: 1]" in the line.
"""

# macOS: /usr/bin/python3 is Apple's 3.9, too old for this script, so re-run it under Homebrew's
# python. The same block heads every script with this shebang (tests/setup/test_python_preamble.py).
import sys
if sys.platform == "darwin" and sys.version_info < (3, 12):
    import os
    if "dotclaude-reexec" not in sys._xoptions:
        for _py in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
            if os.access(_py, os.X_OK):
                os.execv(_py, [_py, "-I", "-X", "dotclaude-reexec", *sys.argv])
    sys.exit(f"{sys.argv[0]}: needs python3 3.12 or newer (brew install python)")

import json, math, time

WINDOW = 5 * 3600
# ccstatusline's own brightBlue and brightBlack at colorLevel 2, as the weekly part beside it.
PERCENT, TIMER, END = '\x1b[38;5;111m', '\x1b[38;5;59m', '\x1b[39m'


def number(v):
    """v as a finite float, or None. JSON true is a Python int, and NaN parses as a float."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        v = float(v)
    except OverflowError:
        return None
    return v if math.isfinite(v) else None


def elapsed(resets_at, now):
    """The time gone by in the window that ends at resets_at, as 1h30m."""
    minutes = int(min(max(now - (resets_at - WINDOW), 0), WINDOW) // 60)
    h, m = divmod(minutes, 60)
    return ((f'{h}h' if h else '') + (f'{m}m' if m else '')) or '0m'


def render(data, now):
    """The widget's text for a parsed payload, or '' when it reports no 5-hour limit."""
    for key in ('rate_limits', 'five_hour'):
        data = data.get(key) if isinstance(data, dict) else None
    if not isinstance(data, dict):
        return ''
    used, resets_at = number(data.get('used_percentage')), number(data.get('resets_at'))
    if used is None:
        return ''
    # The space sits inside the color code, or ccstatusline trims it. It keeps the part off a
    # neighbour with no separator between them.
    text = f'{PERCENT} 5h: {min(max(used, 0), 100):.1f}%{END}'
    if resets_at is not None:
        text += f' {TIMER}{elapsed(resets_at, now)}{END}'
    return text


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, RecursionError):   # not JSON, not UTF-8, or nested too deep
        return
    text = render(data, time.time())
    if text:
        print(text)


if __name__ == '__main__':
    main()
