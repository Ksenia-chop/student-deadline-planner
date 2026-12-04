"""Умный трекер дедлайнов и анти-хвост планировщик студента.

Модуль читает учебные задачи из YAML, валидирует данные, считает
приоритеты, строит план на ближайшие семь дней и генерирует четыре
артефакта в каталог `dist/`.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

PROJECT_NAME = "student-deadline-planner"
PROJECT_VERSION = "1.0.0"

DEFAULT_INPUT = Path("data/deadlines.yaml")
DEFAULT_OUTPUT_DIR = Path("dist")
DEFAULT_DAILY_HOURS = 4.0
DEFAULT_HORIZON_DAYS = 7
BURNING_DAYS = 3

STATUS_OVERDUE = "OVERDUE"
STATUS_BURNING = "BURNING"
STATUS_PLANNED = "PLANNED"

TASK_STATUSES = frozenset({"todo", "done"})
REQUIRED_FIELDS = ("subject", "title", "due", "hours", "weight", "status")

WEEKDAYS_RU = (
    "понедельник",
    "вторник",
    "среда",
    "четверг",
    "пятница",
    "суббота",
    "воскресенье",
)

URGENCY_LABELS = {
    STATUS_OVERDUE: "ПРОСРОЧЕНО",
    STATUS_BURNING: "ГОРИТ",
    STATUS_PLANNED: "В ПЛАНЕ",
}

ARTIFACT_FILES = (
    "deadlines.ics",
    "manifest.json",
    "plan_summary.json",
    "study_plan.html",
)

HTML_STYLE = """
:root {
  --bg: #0b1224;
  --panel: #151f3a;
  --panel-soft: #1c2949;
  --line: #2a3a63;
  --text: #e9eefb;
  --muted: #9dadcf;
  --accent: #5b8cff;
  --ok: #35c48a;
  --warn: #ffb020;
  --danger: #ff5d6c;
  --radius: 16px;
}
* {
  box-sizi
