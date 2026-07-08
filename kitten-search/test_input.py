"""
Diagnostic kitten — tests whether keyboard input reaches the overlay process at all.

kitty.conf (temporary test):
  map kitty_mod+g kitten /path/to/kitten-search/test_input.py

Expected: overlay opens, you type, press Enter → overlay closes.
If you cannot type: PTY/kitty overlay issue, NOT a code issue.
"""


def main(args: list[str]) -> str:
    try:
        answer = input('Keyboard test — type anything, press Enter: ')
        return f'OK:{answer}'
    except Exception as e:
        return f'ERR:{e}'


def handle_result(args: list[str], answer: str, target_window_id: int, boss) -> None:
    pass  # result visible in kitty debug log if needed
