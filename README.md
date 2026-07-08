# Kitty terminal overlay scripts

A small collection of Python overlay utilities for the [Kitty](https://sw.kovidgoyal.net/kitty/) terminal.

## Scripts

| Script | Description |
|---|---|
| [`kitten-search`](kitten-search/) | Interactive scrollback search with live search-as-you-type highlighting. `Enter` closes the overlay and scrolls the parent window to the selected match (via `kitten @ scroll-window` remote control). |
| [`kitten-translate`](kitten-translate/) | Translates the current selection (en → uk) in a two-pane overlay — original on the left, Ukrainian translation on the right — using the free Google Translate web endpoint. `y` copies the translation to the clipboard. |

`kitten-search/` also contains `test_input.py`, a tiny diagnostic kitten for checking whether keyboard input reaches an overlay process at all.

## How they work

These are not "kittens" in the strict sense — they are plain Python scripts launched via kitty's `launch` action with `--type=overlay`, receiving their input through stdin (`--stdin-source=@screen_scrollback` for search, `@selection` for translate). Each script then reconnects stdin to `/dev/tty` and renders its UI with `curses`.

Pure Python stdlib, no external dependencies. Requires Python 3.9+.

## Install

Add a `map ... launch ...` line to your `kitty.conf` for each script you want — see each script's README for the exact line and key bindings:

- [kitten-search README](kitten-search/README.md)
- [kitten-translate README](kitten-translate/README.md) (in Ukrainian)

`allow_remote_control yes` is only needed for kitten-search's jump-to-match; everything else works without it.

## Debugging

Tracebacks are written to `/tmp/kitten-search-error.log` and `/tmp/kitten-translate-error.log`. kitten-translate can also be tested without the UI:

```
echo "Hello world" | python3 kitten-translate/translate.py --plain
```
