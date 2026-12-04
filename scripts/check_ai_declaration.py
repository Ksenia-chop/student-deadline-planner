"""Проверка декларации использования ИИ в AI_MODELS.md.

Скрипт падает с кодом 1, если:
  * не найдена строка "Статус: ИСПОЛЬЗОВАЛ" или "Статус: НЕ ИСПОЛЬЗОВАЛ";
  * в файле остался текст "ЗАПОЛНИТЬ";
  * таблица моделей отсутствует, пуста или содержит пустые ячейки.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

DECLARATION_FILE = Path("AI_MODELS.md")
STATUS_PATTERN = re.compile(
    r"^Статус:\s*(НЕ ИСПОЛЬЗОВАЛ|ИСПОЛЬЗОВАЛ)\s*$",
    re.MULTILINE,
)
PLACEHOLDER = "ЗАПОЛНИТЬ"
SEPARATOR_CELL = re.compile(r"^:?-{3,}:?$")
MIN_COLUMNS = 4
EMPTY_CELLS = {"", "-", "--", "—", "–", "...", "…"}


def split_row(line: str) -> list[str]:
    """Делит строку markdown-таблицы на ячейки."""
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def is_separator(cells: list[str]) -> bool:
    """Строка-разделитель таблицы вида | --- | :--- |."""
    return bool(cells) and all(SEPARATOR_CELL.match(cell) for cell in cells)


def is_empty_cell(cell: str) -> bool:
    """Пустая или декоративная ячейка таблицы."""
    return cell.strip() in EMPTY_CELLS


def collect_table_rows(text: str) -> list[list[str]]:
    """Возвращает строки данных таблицы моделей без строки заголовка."""
    rows: list[list[str]] = []
    header_seen = False
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = split_row(line)
        if is_separator(cells):
            continue
        if not header_seen:
            header_seen = True
            continue
        rows.append(cells)
    return rows


def check_status(text: str) -> list[str]:
    """Проверяет наличие корректной строки статуса."""
    match = STATUS_PATTERN.search(text)
    if match is None:
        return ["не найдена строка вида 'Статус: ИСПОЛЬЗОВАЛ'"]
    print(f"  статус декларации: {match.group(1)}")
    return []


def check_placeholder(text: str) -> list[str]:
    """Проверяет, что шаблонный текст удалён."""
    if PLACEHOLDER in text:
        return [f"в файле остался шаблонный текст '{PLACEHOLDER}'"]
    return []


def check_table(text: str) -> list[str]:
    """Проверяет, что таблица моделей заполнена."""
    problems: list[str] = []
    rows = collect_table_rows(text)
    if not rows:
        return ["таблица моделей не найдена или не содержит строк с данными"]
    print(f"  строк с моделями: {len(rows)}")
    for index, cells in enumerate(rows, start=1):
        if len(cells) < MIN_COLUMNS:
            problems.append(
                f"строка таблицы #{index}: колонок {len(cells)}, "
                f"а нужно минимум {MIN_COLUMNS}"
            )
            continue
        if any(is_empty_cell(cell) for cell in cells):
            problems.append(f"строка таблицы #{index}: есть пустые ячейки")
    return problems


def main() -> int:
    """Точка входа: печатает результат и возвращает код выхода."""
    print("Проверка декларации ИИ: AI_MODELS.md")
    if not DECLARATION_FILE.is_file():
        print(f"FAIL: файл {DECLARATION_FILE} не найден")
        return 1
    text = DECLARATION_FILE.read_text(encoding="utf-8")

    problems: list[str] = []
    problems.extend(check_status(text))
    problems.extend(check_placeholder(text))
    problems.extend(check_table(text))

    if problems:
        print("FAIL: декларация заполнена некорректно")
        for item in problems:
            print(f"  - {item}")
        return 1
    print("PASS: декларация ИИ заполнена корректно")
    return 0


if __name__ == "__main__":
    sys.exit(main())
