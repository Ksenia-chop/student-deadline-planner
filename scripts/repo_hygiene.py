"""Гигиена репозитория: секреты, мусор и слишком большие файлы.

Скрипт смотрит только на файлы, реально попавшие в git
(``git ls-files -z``), и падает с кодом 1, если найдены:
  * файлы окружения и секретов (.env, ключи, сертификаты);
  * служебные папки (.venv, __pycache__, .pytest_cache);
  * файлы размером больше 5 МБ.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024
MAX_REPORTED = 10

BANNED_DIRS = frozenset(
    {
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "node_modules",
    }
)
BANNED_NAMES = frozenset(
    {
        ".env",
        ".env.local",
        ".env.production",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "credentials.json",
        "secrets.yaml",
        "secrets.yml",
    }
)
BANNED_SUFFIXES = frozenset(
    {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".pyc", ".pyo"}
)


def list_tracked_files(root: Path) -> list[str]:
    """Возвращает список файлов, отслеживаемых git."""
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git ls-files завершился с ошибкой: {message}")
    raw = result.stdout.decode("utf-8", errors="replace")
    return [item for item in raw.split("\0") if item]


def check_path(relative: str, root: Path) -> list[str]:
    """Проверяет один путь на секреты, мусор и размер."""
    path = PurePosixPath(relative)
    problems: list[str] = []

    banned_dirs = sorted(set(path.parts[:-1]) & BANNED_DIRS)
    if banned_dirs:
        return [f"{relative}: служебная папка '{banned_dirs[0]}'"]

    name = path.name
    if name in BANNED_NAMES or name.startswith(".env"):
        return [f"{relative}: файл с секретами или настройками окружения"]

    if path.suffix.lower() in BANNED_SUFFIXES:
        return [f"{relative}: ключ, сертификат или скомпилированный файл"]

    full_path = root / relative
    try:
        size = full_path.stat().st_size
    except OSError:
        return [f"{relative}: файл недоступен для чтения"]

    if size > MAX_FILE_SIZE_BYTES:
        megabytes = size / (1024 * 1024)
        limit = MAX_FILE_SIZE_BYTES / (1024 * 1024)
        problems.append(f"{relative}: {megabytes:.2f} МБ > {limit:.0f} МБ")
    return problems


def collect_problems(files: Sequence[str], root: Path) -> list[str]:
    """Прогоняет все файлы через проверки."""
    problems: list[str] = []
    for relative in files:
        problems.extend(check_path(relative, root))
    return problems


def main() -> int:
    """Точка входа: печатает отчёт и возвращает код выхода."""
    print("Проверка гигиены репозитория: git ls-files")
    try:
        files = list_tracked_files(PROJECT_ROOT)
    except RuntimeError as exc:
        print(f"FAIL: {exc}")
        return 1

    print(f"  файлов под контролем git: {len(files)}")
    problems = collect_problems(files, PROJECT_ROOT)
    if problems:
        print(f"FAIL: найдено проблем — {len(problems)}")
        for item in problems[:MAX_REPORTED]:
            print(f"  - {item}")
        if len(problems) > MAX_REPORTED:
            print(f"  ... и ещё {len(problems) - MAX_REPORTED}")
        return 1
    print("PASS: секретов, мусора и больших файлов не найдено")
    return 0


if __name__ == "__main__":
    sys.exit(main())
