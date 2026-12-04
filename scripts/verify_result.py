"""Проверка артефактов Project CI, скачанных в каталог received/.

Проверяется:
  * наличие и корректность manifest.json (project, files, task_count);
  * отсутствие заглушки TEMPLATE_DEMO_REPLACE_ME;
  * существование всех заявленных файлов;
  * что deadlines.ics начинается с BEGIN:VCALENDAR и заканчивается
    на END:VCALENDAR;
  * что study_plan.html не пустой и похож на HTML-документ.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

PROJECT_NAME = "student-deadline-planner"
PLACEHOLDER = "TEMPLATE_DEMO_REPLACE_ME"
MANIFEST_NAME = "manifest.json"
REQUIRED_FILES = ("study_plan.html", "deadlines.ics", "plan_summary.json")
MIN_HTML_BYTES = 200


def read_manifest(path: Path) -> tuple[dict[str, Any] | None, list[str]]:
    """Читает manifest.json и возвращает данные либо список ошибок."""
    if not path.is_file():
        return None, [f"не найден файл {MANIFEST_NAME} по пути {path}"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return None, [f"{MANIFEST_NAME} содержит некорректный JSON: {exc}"]
    if not isinstance(data, dict):
        return None, [f"{MANIFEST_NAME} должен быть JSON-объектом"]
    return data, []


def check_manifest_fields(data: dict[str, Any]) -> list[str]:
    """Проверяет обязательные поля манифеста."""
    problems: list[str] = []

    project = data.get("project")
    if project == PLACEHOLDER:
        problems.append(f"в манифесте осталась заглушка {PLACEHOLDER}")
    elif project != PROJECT_NAME:
        problems.append(f"project должен быть '{PROJECT_NAME}', а не {project!r}")

    files = data.get("files")
    if not isinstance(files, list) or not files:
        problems.append("поле 'files' должно быть непустым списком")
    else:
        missing = [name for name in REQUIRED_FILES if name not in files]
        for name in missing:
            problems.append(f"в 'files' не заявлен обязательный файл {name}")

    task_count = data.get("task_count")
    if isinstance(task_count, bool) or not isinstance(task_count, int):
        problems.append("поле 'task_count' должно быть целым числом")
    elif task_count < 1:
        problems.append("поле 'task_count' должно быть больше нуля")

    return problems


def check_declared_files(root: Path, files: list[str]) -> list[str]:
    """Проверяет, что все заявленные файлы реально существуют."""
    problems: list[str] = []
    for name in files:
        if not isinstance(name, str) or not name:
            problems.append(f"некорректное имя файла в 'files': {name!r}")
            continue
        path = root / name
        if not path.is_file():
            problems.append(f"заявленный файл отсутствует: {name}")
            continue
        if path.stat().st_size == 0:
            problems.append(f"заявленный файл пуст: {name}")
    return problems


def check_calendar(path: Path) -> list[str]:
    """Проверяет структуру файла iCalendar."""
    if not path.is_file():
        return [f"не найден файл {path.name}"]
    text = path.read_text(encoding="utf-8", errors="replace")
    problems: list[str] = []
    if not text.startswith("BEGIN:VCALENDAR"):
        problems.append("deadlines.ics должен начинаться с BEGIN:VCALENDAR")
    if not text.rstrip().endswith("END:VCALENDAR"):
        problems.append("deadlines.ics должен заканчиваться на END:VCALENDAR")
    if "BEGIN:VEVENT" not in text:
        problems.append("deadlines.ics не содержит ни одного события")
    return problems


def check_html(path: Path) -> list[str]:
    """Проверяет, что HTML-дашборд не пустой."""
    if not path.is_file():
        return [f"не найден файл {path.name}"]
    size = path.stat().st_size
    if size < MIN_HTML_BYTES:
        return [f"study_plan.html слишком маленький: {size} байт"]
    text = path.read_text(encoding="utf-8", errors="replace")
    problems: list[str] = []
    if "<html" not in text.lower():
        problems.append("study_plan.html не похож на HTML-документ")
    return problems


def main(argv: list[str] | None = None) -> int:
    """Точка входа: печатает отчёт и возвращает код выхода."""
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]) if args else Path("received")
    print(f"Проверка артефактов Project CI: {root.resolve()}")

    if not root.is_dir():
        print(f"FAIL: каталог {root} не найден")
        return 1

    data, problems = read_manifest(root / MANIFEST_NAME)
    if data is not None:
        problems.extend(check_manifest_fields(data))
        files = data.get("files")
        if isinstance(files, list):
            problems.extend(check_declared_files(root, files))
        print(f"  project: {data.get('project')}")
        print(f"  task_count: {data.get('task_count')}")

    problems.extend(check_calendar(root / "deadlines.ics"))
    problems.extend(check_html(root / "study_plan.html"))

    if problems:
        print(f"FAIL: найдено ошибок — {len(problems)}")
        for item in problems:
            print(f"  - {item}")
        return 1
    print("PASS: артефакты корректны и пригодны к использованию")
    return 0


if __name__ == "__main__":
    sys.exit(main())
