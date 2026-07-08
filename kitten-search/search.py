"""
kitten-search: interactive scrollback search for Kitty terminal.

Launched via kitty's `launch` action (not `kitten`), which pipes the
scrollback buffer through stdin using --stdin-source=@screen_scrollback.

kitty.conf:
  allow_remote_control yes
  map kitty_mod+f launch --type=overlay --stdin-source=@screen_scrollback \
      --stdin-add-formatting python3 /path/to/kitten-search/search.py
"""

import curses
import os
import re
import subprocess
import sys
import traceback
from typing import Optional

if os.environ.get('TERM', '').startswith('xterm-kitty'):
    os.environ['TERM'] = 'xterm-256color'

_ANSI_RE = re.compile(r'\x1b(?:\[[0-9;]*[A-Za-z]|\][^\x07\x1b]*\x07|[@-Z\\-_])')


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub('', text)


def _parse_lines(raw: str) -> tuple[list[str], list[str]]:
    raw = raw.replace('\r\n', '\n').replace('\r', '\n')
    lines = raw.split('\n')
    while lines and not lines[-1].strip():
        lines.pop()
    return lines, [_strip_ansi(l) for l in lines]


def _find_matches(plain_lines: list[str], query: str) -> list[tuple[int, int, int]]:
    if not query:
        return []
    needle = query.lower()
    nlen   = len(needle)
    out: list[tuple[int, int, int]] = []
    for i, line in enumerate(plain_lines):
        h = line.lower()
        start = 0
        while (pos := h.find(needle, start)) != -1:
            out.append((i, pos, pos + nlen))
            start = pos + max(1, nlen)
    return out


def _center(line_idx: int, vh: int, n: int) -> int:
    return max(0, min(line_idx - vh // 2, max(0, n - vh)))


# ── color pairs ───────────────────────────────────────────────────────────────
_C_CUR  = 1   # current match: black on yellow
_C_OTH  = 2   # other match: black on cyan
_C_OK   = 3   # match count badge: black on green
_C_MISS = 4   # no-match badge: white on red
_C_HINT = 5   # hints bar: black on white
_C_DEF  = 6   # idle badge: white on blue


def _init_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(_C_CUR,  curses.COLOR_BLACK, curses.COLOR_YELLOW)
    curses.init_pair(_C_OTH,  curses.COLOR_BLACK, curses.COLOR_CYAN)
    curses.init_pair(_C_OK,   curses.COLOR_BLACK, curses.COLOR_GREEN)
    curses.init_pair(_C_MISS, curses.COLOR_WHITE, curses.COLOR_RED)
    curses.init_pair(_C_HINT, curses.COLOR_BLACK, curses.COLOR_WHITE)
    curses.init_pair(_C_DEF,  curses.COLOR_WHITE, curses.COLOR_BLUE)


def _put(w, row: int, col: int, text: str, attr: int = 0) -> None:
    rows, cols = w.getmaxyx()
    if row >= rows or col >= cols - 1 or not text:
        return
    text = text[: cols - 1 - col]
    try:
        if attr:
            w.addstr(row, col, text, attr)
        else:
            w.addstr(row, col, text)
    except curses.error:
        pass


def _draw_search(
    stdscr,
    plain_lines: list[str],
    query: str,
    matches: list[tuple[int, int, int]],
    current: int,
    scroll_off: int,
) -> None:
    stdscr.erase()
    rows, cols = stdscr.getmaxyx()
    vh = max(1, rows - 2)

    # ── status bar (row 0) ────────────────────────────────────────────────────
    total = len(matches)
    if total == 0 and query:
        badge, battr = ' 0 matches ', curses.color_pair(_C_MISS) | curses.A_BOLD
    elif total > 0:
        badge, battr = f' {current + 1}/{total} ', curses.color_pair(_C_OK) | curses.A_BOLD
    else:
        badge, battr = ' search scrollback ', curses.color_pair(_C_DEF)

    prefix = 'Search: '
    field  = f'{prefix}{query}█'
    _put(stdscr, 0, 0, field, curses.A_BOLD)
    bx = min(len(field) + 2, max(0, cols - len(badge) - 1))
    _put(stdscr, 0, bx, badge, battr)

    # ── content (rows 1 … vh) ────────────────────────────────────────────────
    if not plain_lines:
        _put(stdscr, 1, 0, '[scrollback is empty — run some commands first]')
    else:
        end_line = scroll_off + vh
        mmap: dict[int, list[tuple[int, int, bool]]] = {}
        for idx, (li, s, e) in enumerate(matches):
            if scroll_off <= li < end_line:
                mmap.setdefault(li, []).append((s, e, idx == current))

        for rel in range(min(vh, len(plain_lines) - scroll_off)):
            ai  = scroll_off + rel
            row = rel + 1
            ln  = plain_lines[ai]
            if ai not in mmap:
                _put(stdscr, row, 0, ln)
            else:
                col = pos = 0
                for s, e, is_cur in sorted(mmap[ai]):
                    if pos < s:
                        seg = ln[pos:s]
                        _put(stdscr, row, col, seg)
                        col += len(seg)
                    chunk = ln[s:e]
                    attr  = (curses.color_pair(_C_CUR) | curses.A_BOLD
                             if is_cur else curses.color_pair(_C_OTH))
                    _put(stdscr, row, col, chunk, attr)
                    col += len(chunk)
                    pos  = e
                if pos < len(ln):
                    _put(stdscr, row, col, ln[pos:])

    # ── hints bar (last row) ─────────────────────────────────────────────────
    hints = (' ↑↓ navigate  Tab/S-Tab: next/prev match'
             '  Enter: jump  Esc: close  Ctrl+U: clear ')
    _put(stdscr, rows - 1, 0, hints, curses.color_pair(_C_HINT))

    try:
        stdscr.move(0, min(len(prefix) + len(query), cols - 1))
    except curses.error:
        pass
    stdscr.refresh()


def _get_wch(stdscr):
    try:
        return stdscr.get_wch()
    except AttributeError:
        raw = stdscr.getch()
        return chr(raw) if 0 <= raw <= 0x10FFFF else raw
    except curses.error:
        return None


def _run_ui(stdscr, plain_lines: list[str]) -> Optional[int]:
    """Run the TUI. Returns selected line_idx, or None on cancel."""
    _init_colors()
    curses.curs_set(1)
    stdscr.keypad(True)

    rows, cols = stdscr.getmaxyx()
    vh  = max(1, rows - 2)
    off = max(0, len(plain_lines) - vh)   # start at bottom of scrollback
    query   = ''
    matches: list[tuple[int, int, int]] = []
    current = -1

    _draw_search(stdscr, plain_lines, query, matches, current, off)

    while True:
        k = _get_wch(stdscr)
        if k is None:
            continue

        rows, cols = stdscr.getmaxyx()
        vh = max(1, rows - 2)
        old_query = query

        if isinstance(k, str):
            if k == '\x1b':
                return None
            elif k in ('\n', '\r', '\x0a', '\x0d'):
                return matches[current][0] if current >= 0 else None
            elif k in ('\x7f', '\x08'):
                query = query[:-1]
            elif k == '\x15':
                query = ''
            elif k == '\t':
                if matches:
                    current = (current + 1) % len(matches)
                    off = _center(matches[current][0], vh, len(plain_lines))
            elif k.isprintable():
                query += k
        else:
            if k == 27:
                return None
            elif k in (curses.KEY_ENTER, 10, 13):
                return matches[current][0] if current >= 0 else None
            elif k in (curses.KEY_BACKSPACE, 127, 8):
                query = query[:-1]
            elif k == curses.KEY_UP:
                if matches:
                    current = (current - 1) % len(matches)
                    off = _center(matches[current][0], vh, len(plain_lines))
            elif k == curses.KEY_DOWN:
                if matches:
                    current = (current + 1) % len(matches)
                    off = _center(matches[current][0], vh, len(plain_lines))
            elif k == curses.KEY_BTAB:
                if matches:
                    current = (current - 1) % len(matches)
                    off = _center(matches[current][0], vh, len(plain_lines))
            elif k == curses.KEY_PPAGE:
                off = max(0, off - vh)
            elif k == curses.KEY_NPAGE:
                off = min(max(0, len(plain_lines) - vh), off + vh)

        if query != old_query:
            matches = _find_matches(plain_lines, query)
            current = 0 if matches else -1
            if current >= 0:
                off = _center(matches[0][0], vh, len(plain_lines))

        _draw_search(stdscr, plain_lines, query, matches, current, off)


def _try_scroll(offset: int) -> None:
    """Scroll the parent window to the selected match after curses exits."""
    for match in ('recent:1', 'recent:0'):
        try:
            r = subprocess.run(
                ['kitten', '@', 'scroll-window', f'--match={match}', 'end'],
                capture_output=True, timeout=3,
            )
            if r.returncode == 0:
                subprocess.run(
                    ['kitten', '@', 'scroll-window', f'--match={match}', f'+{offset}'],
                    capture_output=True, timeout=3,
                )
                return
        except Exception:
            pass


def _main() -> None:
    try:
        # 1. Read scrollback from stdin (kitty injects it via --stdin-source)
        raw_bytes = sys.stdin.buffer.read()

        # 2. Reconnect stdin → /dev/tty so curses can read the keyboard
        tty = os.open('/dev/tty', os.O_RDWR)
        os.dup2(tty, 0)
        os.close(tty)

        raw = raw_bytes.decode('utf-8', errors='replace')
        _, plain_lines = _parse_lines(raw) if raw.strip() else ([], [])

        result: list[Optional[int]] = [None]

        def _curses_main(stdscr) -> None:
            result[0] = _run_ui(stdscr, plain_lines)

        curses.wrapper(_curses_main)

        line_idx = result[0]
        if line_idx is not None:
            offset = len(plain_lines) - line_idx
            if offset > 0:
                _try_scroll(offset)

    except Exception:
        with open('/tmp/kitten-search-error.log', 'w') as f:
            traceback.print_exc(file=f)
        raise


if __name__ == '__main__':
    _main()
