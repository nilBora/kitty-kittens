# kitten-translate

Швидкий переклад виділеного тексту прямо в терміналі [kitty](https://sw.kovidgoyal.net/kitty/) (en → uk).

Виділяєш текст → натискаєш `ctrl+space` потім `t` → відкривається overlay з двома колонками: оригінал ліворуч, український переклад праворуч.

## Як це працює

Скрипт запускається через `launch` дію kitty, яка передає поточне виділення в stdin через `--stdin-source=@selection`. Переклад робиться через безкоштовний web-endpoint Google Translate (`client=gtx`) — без API-ключа. Тільки stdlib Python, без зовнішніх залежностей.

## Встановлення

Додай у `kitty.conf`:

```
map ctrl+space>t launch --type=overlay --stdin-source=@selection \
    python3 /path/to/kitten-translate/translate.py
```

Перезавантаж конфіг (`ctrl+shift+f5`).

## Клавіші в overlay

| Клавіша | Дія |
|---|---|
| `↑` / `↓` / `PgUp` / `PgDn` | скрол (синхронний для обох колонок) |
| `y` / `c` | скопіювати переклад у буфер обміну |
| `q` / `Esc` / `Enter` | закрити |

Якщо вікно вужче 80 колонок, колонки складаються вертикально (оригінал зверху, переклад знизу).

## Тестування без UI

```
echo "Hello world" | python3 translate.py --plain
```

## Помилки

Трейсбеки пишуться в `/tmp/kitten-translate-error.log`.
