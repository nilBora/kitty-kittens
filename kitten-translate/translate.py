"""
kitten-translate: quick translation of selected text for Kitty terminal (en -> uk).

Launched via kitty's `launch` action (not `kitten`), which pipes the
current selection through stdin using --stdin-source=@selection.

kitty.conf:
  map ctrl+space>t launch --type=overlay --stdin-source=@selection \
      python3 /path/to/kitten-translate/translate.py

Usage: select text, press ctrl+space then t. An overlay opens with the
original text on the left and the Ukrainian translation on the right.

Testing without the UI:
  echo "Hello world" | python3 translate.py --plain
"""

import curses
import json
import os
import re
import subprocess
import sys
import textwrap
import threading
import traceback
import urllib.parse
import urllib.request

if os.environ.get('TERM', '').startswith('xterm-kitty'):
    os.environ['TERM'] = 'xterm-256color'

SOURCE_LANG = 'en'
TARGET_LANG = 'uk'
CHUNK_LIMIT = 1500   # max chars per request to the translate endpoint
HTTP_TIMEOUT = 10

_ANSI_RE = re.compile(r'\x1b(?:\[[0-9;]*[A-Za-z]|\][^\x07\x1b]*\x07|[@-Z\\-_])')


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub('', text)


def _normalize(raw: str) -> str:
    raw = raw.replace('\r\n', '\n').replace('\r', '\n')
    return _strip_ansi(raw).strip('\n')


# ── translation ───────────────────────────────────────────────────────────────

def _split_chunks(text: str, limit: int = CHUNK_LIMIT) -> list[str]:
    """Split text into <= limit chunks, preferring paragraph/sentence bounds."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current = ''
    # split at paragraph breaks first, then sentence ends, then hard cut
    parts = re.split(r'(\n\n+|(?<=[.!?])\s+)', text)
    for part in parts:
        if len(current) + len(part) <= limit:
            current += part
            continue
        if current:
            chunks.append(current)
            current = ''
        while len(part) > limit:
            chunks.append(part[:limit])
            part = part[limit:]
        current = part
    if current:
        chunks.append(current)
    return chunks


def _translate_chunk(text: str) -> str:
    """Translate one chunk via the free Google Translate web endpoint."""
    params = urllib.parse.urlencode({
        'client': 'gtx',
        'sl': SOURCE_LANG,
        'tl': TARGET_LANG,
        'dt': 't',
        'q': text,
    })
    url = f'https://translate.googleapis.com/translate_a/single?{params}'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    segments = data[0] or []
    return ''.join(seg[0] for seg in segments if seg and seg[0])


def translate(text: str) -> str:
    return ''.join(_translate_chunk(chunk) for chunk in _split_chunks(text))


# ── color pairs ───────────────────────────────────────────────────────────────
_C_HEAD = 1   # header: white on blue
_C_HINT = 2   # hints bar: black on white
_C_DIM  = 3   # divider / pending status
_C_OK   = 4   # "copied" badge: black on green
_C_ERR  = 5   # error text: white on red


def _init_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(_C_HEAD, curses.COLOR_WHITE, curses.COLOR_BLUE)
    curses.init_pair(_C_HINT, curses.COLOR_BLACK, curses.COLOR_WHITE)
    curses.init_pair(_C_DIM,  curses.COLOR_CYAN,  -1)
    curses.init_pair(_C_OK,   curses.COLOR_BLACK, curses.COLOR_GREEN)
    curses.init_pair(_C_ERR,  curses.COLOR_WHITE, curses.COLOR_RED)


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


def _wrap(text: str, width: int) -> list[str]:
    width = max(1, width)
    out: list[str] = []
    for line in text.split('\n'):
        if not line:
            out.append('')
        else:
            out.extend(textwrap.wrap(
                line, width, break_long_words=True, replace_whitespace=False,
            ) or [''])
    return out


class _State:
    """Translation result shared between the worker thread and the UI."""

    def __init__(self) -> None:
        self.translation: str = ''
        self.error: str = ''
        self.done = False

    def run(self, text: str) -> None:
        try:
            self.translation = translate(text)
        except Exception as exc:
            self.error = f'Помилка перекладу: {exc}'
        finally:
            self.done = True


def _draw(stdscr, original: str, state: _State, off: int, flash: str) -> int:
    """Draw the two-pane view. Returns max scroll offset for current size."""
    stdscr.erase()
    rows, cols = stdscr.getmaxyx()
    vh = max(1, rows - 2)

    if state.error:
        right_text, right_attr = state.error, curses.color_pair(_C_ERR)
    elif not state.done:
        right_text, right_attr = 'Перекладаю…', curses.color_pair(_C_DIM)
    else:
        right_text, right_attr = state.translation, 0

    side_by_side = cols >= 80
    if side_by_side:
        left_w = (cols - 3) // 2
        left = _wrap(original, left_w)
        right = _wrap(right_text, cols - left_w - 3)
        total = max(len(left), len(right))
        max_off = max(0, total - vh)
        off = min(off, max_off)
        for rel in range(vh):
            row, i = rel + 1, off + rel
            if i < len(left):
                _put(stdscr, row, 0, left[i])
            _put(stdscr, row, left_w + 1, '│', curses.color_pair(_C_DIM))
            if i < len(right):
                _put(stdscr, row, left_w + 3, right[i], right_attr)
    else:
        left = _wrap(original, cols - 1)
        right = _wrap(right_text, cols - 1)
        combined = ([(l, 0) for l in left]
                    + [('─' * (cols - 1), curses.color_pair(_C_DIM))]
                    + [(r, right_attr) for r in right])
        max_off = max(0, len(combined) - vh)
        off = min(off, max_off)
        for rel in range(min(vh, len(combined) - off)):
            line, attr = combined[off + rel]
            _put(stdscr, rel + 1, 0, line, attr)

    header = f' EN → UK · kitten-translate '
    _put(stdscr, 0, 0, header.ljust(cols - 1), curses.color_pair(_C_HEAD) | curses.A_BOLD)
    if max_off > 0:
        pos = f' {off + 1}–{min(off + vh, max_off + vh)} '
        _put(stdscr, 0, max(0, cols - len(pos) - 1), pos, curses.color_pair(_C_HEAD))

    hints = ' ↑↓ PgUp/PgDn: scroll  y: copy translation  q/Esc/Enter: close '
    _put(stdscr, rows - 1, 0, hints.ljust(cols - 1), curses.color_pair(_C_HINT))
    if flash:
        _put(stdscr, rows - 1, max(0, cols - len(flash) - 2),
             f' {flash} ', curses.color_pair(_C_OK) | curses.A_BOLD)

    stdscr.refresh()
    return max_off


def _copy_to_clipboard(text: str) -> bool:
    try:
        subprocess.run(['pbcopy'], input=text.encode('utf-8'), timeout=3, check=True)
        return True
    except Exception:
        return False


def _run_ui(stdscr, original: str, state: _State) -> None:
    _init_colors()
    curses.curs_set(0)
    stdscr.keypad(True)

    off, flash = 0, ''
    while True:
        max_off = _draw(stdscr, original, state, off, flash)
        off = min(off, max_off)
        # poll while the translation is still in flight so it appears on arrival
        stdscr.timeout(100 if not state.done else -1)
        try:
            k = stdscr.get_wch()
        except curses.error:
            continue   # timeout tick — redraw with fresh state

        flash = ''
        rows, _ = stdscr.getmaxyx()
        vh = max(1, rows - 2)

        if isinstance(k, str):
            if k in ('\x1b', 'q', '\n', '\r'):
                return
            elif k in ('y', 'c'):
                if state.done and not state.error:
                    flash = ('Скопійовано' if _copy_to_clipboard(state.translation)
                             else 'Помилка копіювання')
        else:
            if k == curses.KEY_UP:
                off = max(0, off - 1)
            elif k == curses.KEY_DOWN:
                off = min(max_off, off + 1)
            elif k == curses.KEY_PPAGE:
                off = max(0, off - vh)
            elif k == curses.KEY_NPAGE:
                off = min(max_off, off + vh)


def _wait_any_key(stdscr, message: str) -> None:
    _init_colors()
    curses.curs_set(0)
    stdscr.keypad(True)
    stdscr.erase()
    _put(stdscr, 0, 0, ' kitten-translate ', curses.color_pair(_C_HEAD) | curses.A_BOLD)
    _put(stdscr, 2, 1, message, curses.color_pair(_C_DIM))
    _put(stdscr, 4, 1, 'Натисніть будь-яку клавішу…')
    stdscr.refresh()
    stdscr.get_wch()


def _main() -> None:
    try:
        raw = sys.stdin.buffer.read().decode('utf-8', errors='replace')
        text = _normalize(raw)

        if '--plain' in sys.argv[1:]:
            print(translate(text) if text.strip() else '')
            return

        # Reconnect stdin -> /dev/tty so curses can read the keyboard
        tty = os.open('/dev/tty', os.O_RDWR)
        os.dup2(tty, 0)
        os.close(tty)

        if not text.strip():
            curses.wrapper(_wait_any_key, 'Нічого не виділено — виділіть текст і спробуйте ще раз.')
            return

        state = _State()
        threading.Thread(target=state.run, args=(text,), daemon=True).start()
        curses.wrapper(_run_ui, text, state)

    except Exception:
        with open('/tmp/kitten-translate-error.log', 'w') as f:
            traceback.print_exc(file=f)
        raise


if __name__ == '__main__':
    _main()
