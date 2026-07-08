# kitten-search

Interactive scrollback search script for the [Kitty](https://sw.kovidgoyal.net/kitty/) terminal.

> **Not a kitten.** This is a plain Python script launched via kitty's `launch` action.
> It receives the scrollback buffer through `stdin` and renders the search UI using `curses`.
> A proper kitten would use kitty's Python API (`kittens.tui`) and be invoked with `kitten /path/to/script.py`.

## Features

- Fullscreen overlay with live search-as-you-type
- Match counter `[current/total]` in the status bar
- Current match highlighted in **yellow**, others in **cyan**
- Arrow-key navigation between matches; viewport follows the active match
- On `Enter` — closes overlay and scrolls the parent window to the selected match
- Pure Python stdlib — no extra dependencies

## Install

Add **two lines** to `~/.config/kitty/kitty.conf`:

```
allow_remote_control yes
map kitty_mod+f launch --type=overlay --stdin-source=@screen_scrollback --stdin-add-formatting python3 /path/to/kitten-search/search.py
```

Then reload config: `ctrl+shift+F2` (or restart Kitty).

> `allow_remote_control yes` is required so the script can scroll the parent
> window via `kitten @ scroll-window` after selecting a match.
> Use `allow_remote_control socket-only` for a safer setting.

> `--stdin-source=@screen_scrollback` injects the scrollback buffer into stdin.
> `--stdin-add-formatting` preserves ANSI escape codes so the script can strip
> them cleanly. `--type=overlay` renders the search fullscreen over the current window.

## Keyboard shortcuts

| Key | Action |
|-----|--------|
| Any character | Append to search query |
| `Backspace` | Delete last character from query |
| `Ctrl+U` | Clear the entire query |
| `↓` / `n` / `Tab` | Jump to next match |
| `↑` / `p` / `Shift+Tab` | Jump to previous match |
| `Page Down` / `Page Up` | Scroll viewport without changing active match |
| `Enter` | Close overlay and scroll parent window to active match |
| `Esc` / `Ctrl+C` | Close overlay without changing parent window scroll |

## Notes

- Search is **case-insensitive plain-text** (no regex). Special characters like `.` and `*` are treated literally.
- Content is rendered without original ANSI colours to guarantee correct highlight placement. Original colours are stripped; match highlighting is applied on top.
- The jump-to-match uses Kitty's `scroll-window` remote control. It requires `allow_remote_control yes` (or `allow_remote_control socket-only`) in `kitty.conf` if you want the parent window to actually scroll on `Enter`. The search UI itself works without remote control.

## Troubleshooting

**Search doesn't appear in `kitten quick-access-terminal`**

After adding or changing the keybinding in `kitty.conf`, a config reload (`ctrl+shift+F2`) is not enough — the quick-access terminal session keeps running with the old config. Fully restart the quick-access terminal (close and reopen it) for the new binding to take effect.
