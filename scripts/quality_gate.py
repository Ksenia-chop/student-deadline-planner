"""Единый контроль качества проекта student-deadline-planner.

Скрипт последовательно запускает пять независимых проверок, печатает
понятный лог (что проверяется, какой командой, PASS/FAIL, диагностику),
сохраняет JSON-отчёт в reports/quality.json и возвращает код 1, если
провалилась хотя бы одна проверка.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

PROJECT_NAME = "student-deadline-planner"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = PROJECT_ROOT / "reports" / "quality.json"
TAIL_CHARS = 4000
SEPARATOR = "=" * 78


@dataclass(frozen=True)
class Check:
    """Описание одной проверки качества."""

    name: str
    description: str
    command: tuple[str, ...]


CHECKS: tuple[Check, ...] = (
    Check(
        name="lint",
        description="Линтер ruff check без автоисправлений",
        command=(sys.executable, "-m", "ruff", "check", "."),
    ),
    Check(
        name="format",
        description="Проверка форматирования ruff format --check",
        command=(sys.executable, "-m", "ruff", "format", "--check", "."),
    ),
    Check(
        name="tests",
        description="Юнит-тесты pytest из tests/test_planner.py",
        command=(sys.executable, "-m", "pytest", "-v"),
    ),
    Check(
        name="hygiene",
        description="Гигиена репозитория: секреты, мусор, файлы > 5 МБ",
        command=(sys.executable, "scripts/repo_hygiene.py"),
    ),
    Check(
        name="ai_declaration",
        description="Декларация использования ИИ в AI_MODELS.md",
        command=(sys.executable, "scripts/check_ai_declaration.py"),
    ),
)


def tail(text: str, limit: int = TAIL_CHARS) -> str:
    """Обрезает длинный вывод, оставляя хвост."""
    if len(text) <= limit:
        return text
    return "...\n" + text[-limit:]


def run_check(check: Check) -> dict[str, object]:
    """Запускает одну проверку и возвращает её результат."""
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            list(check.command),
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        duration = round(time.perf_counter() - started, 2)
        return {
            "name": check.name,
            "description": check.description,
            "command": " ".join(check.command),
            "status": "FAIL",
            "exit_code": -1,
            "duration_seconds": duration,
            "stdout_tail": "",
            "stderr_tail": f"не удалось запустить команду: {exc}",
        }

    duration = round(time.perf_counter() - started, 2)
    status = "PASS" if completed.returncode == 0 else "FAIL"
    return {
        "name": check.name,
        "description": check.description,
        "command": " ".join(check.command),
        "status": status,
        "exit_code": completed.returncode,
        "duration_seconds": duration,
        "stdout_tail": tail(completed.stdout or ""),
        "stderr_tail": tail(completed.stderr or ""),
    }


def build_report(results: Sequence[dict[str, object]]) -> dict[str, object]:
    """Собирает JSON-отчёт по всем проверкам."""
    failed = [item for item in results if item["status"] == "FAIL"]
    return {
        "project": PROJECT_NAME,
        "generated_at": datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "status": "failed" if failed else "passed",
        "summary": {
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed": len(failed),
        },
        "checks": list(results),
    }


def print_result(result: dict[str, object], index: int, total: int) -> None:
    """Печатает лог одной проверки."""
    print(SEPARATOR)
    print(f"[{index}/{total}] {result['name']} — {result['description']}")
    print(f"$ {result['command']}")
    stdout_tail = str(result["stdout_tail"]).strip()
    if stdout_tail:
        print(stdout_tail)
    stderr_tail = str(result["stderr_tail"]).strip()
    if stderr_tail:
        print("--- stderr ---")
        print(stderr_tail)
    verdict = result["status"]
    code = result["exit_code"]
    seconds = result["duration_seconds"]
    print(f"RESULT: {verdict} (exit code {code}, {seconds} c)")


def write_report(report: dict[str, object]) -> None:
    """Сохраняет отчёт в reports/quality.json."""
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    REPORT_PATH.write_text(text + "\n", encoding="utf-8")


def main() -> int:
    """Точка входа: прогоняет все проверки и возвращает код выхода."""
    total = len(CHECKS)
    print(SEPARATOR)
    print(f"QUALITY GATE: {PROJECT_NAME}")
    print(f"Проверок в наборе: {total}")
    print(f"Рабочий каталог: {PROJECT_ROOT}")
    print(SEPARATOR)

    results: list[dict[str, object]] = []
    for index, check in enumerate(CHECKS, start=1):
        result = run_check(check)
        print_result(result, index, total)
        results.append(result)

    report = build_report(results)
    write_report(report)

    summary = report["summary"]
    print(SEPARATOR)
    print("ИТОГ")
    for item in results:
        print(f"  {item['status']:<4} {item['name']:<15} {item['command']}")
    print(f"Отчёт: {REPORT_PATH}")
    print(
        f"Пройдено {summary['passed']} из {summary['total']}, "
        f"провалено {summary['failed']}"
    )
    if summary["failed"]:
        print("STATUS: FAIL — quality gate не пройден")
        return 1
    print("STATUS: PASS — все проверки пройдены")
    return 0


if __name__ == "__main__":
    sys.exit(main())
