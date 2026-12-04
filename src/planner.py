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
from datetime import date, datetime, timedelta, timezone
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
  box-sizing: border-box;
}
body {
  margin: 0;
  padding: 0 0 48px;
  font-family: "Segoe UI", "Inter", system-ui, sans-serif;
  background: radial-gradient(circle at 20% 0%, #1c2b52, var(--bg) 55%);
  color: var(--text);
  line-height: 1.5;
}
.hero {
  padding: 48px 24px 24px;
  max-width: 1120px;
  margin: 0 auto;
}
.eyebrow {
  margin: 0 0 8px;
  font-size: 12px;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  color: var(--accent);
}
h1 {
  margin: 0 0 8px;
  font-size: clamp(28px, 4vw, 42px);
}
.subtitle {
  margin: 0;
  color: var(--muted);
  max-width: 720px;
}
.meta {
  margin: 16px 0 0;
  font-size: 14px;
  color: var(--muted);
}
main {
  max-width: 1120px;
  margin: 0 auto;
  padding: 0 24px;
}
.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 14px;
  margin: 24px 0;
}
.stat {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.stat__label {
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--muted);
}
.stat__value {
  font-size: 30px;
  font-weight: 700;
}
.stat__hint {
  font-size: 12px;
  color: var(--muted);
}
.panel {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 20px 22px;
  margin-bottom: 24px;
}
.panel h2 {
  margin: 0 0 16px;
  font-size: 20px;
}
.progress {
  height: 14px;
  border-radius: 999px;
  background: #0c1730;
  overflow: hidden;
  border: 1px solid var(--line);
}
.progress__bar {
  height: 100%;
  background: linear-gradient(90deg, var(--ok), var(--accent));
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 14px;
}
.card {
  background: var(--panel-soft);
  border: 1px solid var(--line);
  border-left: 5px solid var(--accent);
  border-radius: 14px;
  padding: 16px;
}
.card--overdue {
  border-left-color: var(--danger);
}
.card--burning {
  border-left-color: var(--warn);
}
.card--planned {
  border-left-color: var(--ok);
}
.card__top {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
}
.card__top h3 {
  margin: 0;
  font-size: 16px;
}
.card__title {
  margin: 10px 0 6px;
  font-weight: 600;
}
.card__meta {
  margin: 0;
  font-size: 13px;
  color: var(--muted);
}
.badge {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  padding: 4px 8px;
  border-radius: 999px;
  white-space: nowrap;
}
.badge--overdue {
  background: rgba(255, 93, 108, 0.18);
  color: var(--danger);
}
.badge--burning {
  background: rgba(255, 176, 32, 0.18);
  color: var(--warn);
}
.badge--planned {
  background: rgba(53, 196, 138, 0.18);
  color: var(--ok);
}
.meter {
  margin-top: 12px;
  height: 8px;
  border-radius: 999px;
  background: #0c1730;
  overflow: hidden;
}
.meter__bar {
  height: 100%;
  background: var(--accent);
}
.days {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 14px;
}
.day {
  background: var(--panel-soft);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 14px;
}
.day__head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 10px;
}
.day__date {
  font-weight: 700;
}
.day__load {
  font-size: 12px;
  color: var(--muted);
}
.slots {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.slot {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
  padding: 8px 10px;
  border-radius: 10px;
  background: #122040;
  border-left: 3px solid var(--accent);
}
.slot--empty {
  color: var(--muted);
  border-left-color: var(--line);
  justify-content: center;
}
.slot b {
  white-space: nowrap;
}
.footer {
  max-width: 1120px;
  margin: 32px auto 0;
  padding: 0 24px;
  color: var(--muted);
  font-size: 13px;
}
@media (max-width: 600px) {
  .hero {
    padding-top: 32px;
  }
  h1 {
    font-size: 26px;
  }
}
"""


class PlannerError(ValueError):
    """Ошибка валидации входных данных или параметров расчёта."""


@dataclass
class Task:
    """Учебная задача студента с рассчитанными полями."""

    subject: str
    title: str
    due: date
    hours: float
    weight: float
    status: str = "todo"
    days_left: int = 0
    priority: float = 0.0
    urgency: str = STATUS_PLANNED

    @property
    def is_done(self) -> bool:
        """Задача уже закрыта и не участвует в планировании."""
        return self.status == "done"

    @property
    def key(self) -> str:
        """Стабильный UID для события календаря."""
        raw = f"{self.subject}|{self.title}|{self.due.isoformat()}"
        digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
        day = self.due.strftime("%Y%m%d")
        return f"{day}-{digest}@student-deadline-planner"


def _as_text(value: Any, field: str, index: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PlannerError(f"Задача #{index}: поле '{field}' не заполнено")
    return value.strip()


def _as_date(value: Any, field: str, index: int) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            return datetime.strptime(text, "%Y-%m-%d").date()
        except ValueError as exc:
            message = f"Задача #{index}: дата '{text}' не в формате YYYY-MM-DD"
            raise PlannerError(message) from exc
    raise PlannerError(f"Задача #{index}: поле '{field}' должно быть датой")


def _as_number(value: Any, field: str, index: int) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise PlannerError(f"Задача #{index}: поле '{field}' должно быть числом")
    return float(value)


def parse_tasks(payload: Any) -> list[Task]:
    """Преобразует разобранный YAML в список задач с валидацией."""
    if payload is None:
        raise PlannerError("Файл дедлайнов пуст: ожидается ключ 'tasks'")
    if isinstance(payload, dict):
        if "tasks" not in payload:
            raise PlannerError("В YAML отсутствует обязательный ключ 'tasks'")
        raw_tasks = payload["tasks"]
    elif isinstance(payload, list):
        raw_tasks = payload
    else:
        raise PlannerError("Корень YAML должен быть словарём с ключом 'tasks'")
    if not isinstance(raw_tasks, list):
        raise PlannerError("Ключ 'tasks' должен содержать список задач")
    if not raw_tasks:
        raise PlannerError("Список задач пуст: добавьте хотя бы одну задачу")

    tasks: list[Task] = []
    for index, raw in enumerate(raw_tasks, start=1):
        if not isinstance(raw, dict):
            raise PlannerError(f"Задача #{index}: ожидается словарь с полями")
        missing = [name for name in REQUIRED_FIELDS if name not in raw]
        if missing:
            fields = ", ".join(missing)
            raise PlannerError(f"Задача #{index}: нет полей: {fields}")
        status = _as_text(raw["status"], "status", index).lower()
        if status not in TASK_STATUSES:
            raise PlannerError(f"Задача #{index}: неизвестный статус '{status}'")
        hours = _as_number(raw["hours"], "hours", index)
        if hours <= 0:
            raise PlannerError(f"Задача #{index}: hours должно быть больше 0")
        weight = _as_number(raw["weight"], "weight", index)
        if weight <= 0:
            raise PlannerError(f"Задача #{index}: weight должно быть больше 0")
        tasks.append(
            Task(
                subject=_as_text(raw["subject"], "subject", index),
                title=_as_text(raw["title"], "title", index),
                due=_as_date(raw["due"], "due", index),
                hours=hours,
                weight=weight,
                status=status,
            )
        )
    return tasks


def load_tasks(path: str | Path) -> list[Task]:
    """Читает YAML-файл с дедлайнами и возвращает валидные задачи."""
    file_path = Path(path)
    if not file_path.is_file():
        raise PlannerError(f"Файл дедлайнов не найден: {file_path}")
    text = file_path.read_text(encoding="utf-8")
    if not text.strip():
        raise PlannerError(f"Файл дедлайнов пуст: {file_path}")
    try:
        payload = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise PlannerError(f"Некорректный YAML в {file_path}") from exc
    return parse_tasks(payload)


def urgency_factor(days_left: int) -> float:
    """Множитель срочности: чем меньше дней, тем он выше."""
    if days_left < 0:
        return 100.0 + abs(days_left) * 2.0
    return 10.0 / (days_left + 1)


def priority_score(weight: float, hours: float, days_left: int) -> float:
    """Приоритет задачи: срочность x трудоёмкость x вес дисциплины."""
    effort = 1.0 + hours / 8.0
    importance = 1.0 + weight / 10.0
    score = urgency_factor(days_left) * effort * importance * 10.0
    return round(score, 2)


def urgency_label(days_left: int) -> str:
    """Статус срочности по числу оставшихся дней."""
    if days_left < 0:
        return STATUS_OVERDUE
    if days_left <= BURNING_DAYS:
        return STATUS_BURNING
    return STATUS_PLANNED


def evaluate_task(task: Task, reference: date) -> Task:
    """Заполняет расчётные поля задачи относительно опорной даты."""
    task.days_left = (task.due - reference).days
    task.urgency = urgency_label(task.days_left)
    task.priority = priority_score(task.weight, task.hours, task.days_left)
    return task


def rank_tasks(tasks: Sequence[Task], reference: date) -> list[Task]:
    """Считает приоритеты и возвращает активные задачи по убыванию."""
    active: list[Task] = []
    for task in tasks:
        evaluate_task(task, reference)
        if not task.is_done:
            active.append(task)
    active.sort(key=lambda item: (-item.priority, item.due, item.title))
    return active


def build_week_plan(
    tasks: Sequence[Task],
    reference: date,
    daily_hours: float = DEFAULT_DAILY_HOURS,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
) -> list[dict[str, Any]]:
    """Распределяет часы активных задач по дням с дневным лимитом."""
    if daily_hours <= 0:
        raise PlannerError("Лимит часов в день должен быть больше 0")
    if horizon_days <= 0:
        raise PlannerError("Горизонт планирования должен быть больше 0")

    days: list[dict[str, Any]] = []
    for offset in range(horizon_days):
        day = reference + timedelta(days=offset)
        days.append(
            {
                "date": day.isoformat(),
                "weekday": WEEKDAYS_RU[day.weekday()],
                "capacity_hours": round(daily_hours, 2),
                "allocated_hours": 0.0,
                "free_hours": round(daily_hours, 2),
                "tasks": [],
            }
        )

    remaining = [task.hours for task in tasks]
    for position, task in enumerate(tasks):
        left = remaining[position]
        for day in days:
            if left <= 1e-9:
                break
            free = float(day["free_hours"])
            if free <= 1e-9:
                continue
            chunk = min(round(min(left, free), 2), free)
            if chunk <= 0:
                continue
            day["tasks"].append(
                {
                    "subject": task.subject,
                    "title": task.title,
                    "hours": chunk,
                    "urgency": task.urgency,
                    "due": task.due.isoformat(),
                }
            )
            allocated = float(day["allocated_hours"]) + chunk
            day["allocated_hours"] = round(allocated, 2)
            capacity = float(day["capacity_hours"])
            day["free_hours"] = round(capacity - allocated, 2)
            left = round(left - chunk, 2)
        remaining[position] = left
    return days


def task_to_dict(task: Task) -> dict[str, Any]:
    """Сериализует задачу для JSON-сводки."""
    return {
        "subject": task.subject,
        "title": task.title,
        "due": task.due.isoformat(),
        "hours": task.hours,
        "weight": task.weight,
        "status": task.status,
        "urgency": task.urgency,
        "days_left": task.days_left,
        "priority": task.priority,
    }


def _as_utc(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _utc_iso(moment: datetime) -> str:
    return _as_utc(moment).isoformat(timespec="seconds").replace("+00:00", "Z")


def build_summary(
    tasks: Sequence[Task],
    active: Sequence[Task],
    week_plan: Sequence[dict[str, Any]],
    reference: date,
    daily_hours: float,
    generated_at: datetime,
) -> dict[str, Any]:
    """Собирает структурированную сводку расчётов."""
    counts = {STATUS_OVERDUE: 0, STATUS_BURNING: 0, STATUS_PLANNED: 0}
    for task in active:
        counts[task.urgency] += 1
    total_hours = round(sum(task.hours for task in active), 2)
    scheduled = round(sum(day["allocated_hours"] for day in week_plan), 2)
    unscheduled = round(max(total_hours - scheduled, 0.0), 2)
    done_count = sum(1 for task in tasks if task.is_done)
    completion = 0.0
    if tasks:
        completion = round(done_count / len(tasks) * 100, 1)
    return {
        "project": PROJECT_NAME,
        "version": PROJECT_VERSION,
        "generated_at": _utc_iso(generated_at),
        "reference_date": reference.isoformat(),
        "daily_hours_limit": daily_hours,
        "planning_horizon_days": len(week_plan),
        "task_count": len(tasks),
        "active_task_count": len(active),
        "done_task_count": done_count,
        "completion_percent": completion,
        "total_hours_remaining": total_hours,
        "scheduled_hours": scheduled,
        "unscheduled_hours": unscheduled,
        "status_counts": counts,
        "tasks": [task_to_dict(task) for task in active],
        "week_plan": list(week_plan),
    }


def _escape_ics_text(value: str) -> str:
    text = value.replace("\\", "\\\\")
    text = text.replace(";", "\\;").replace(",", "\\,")
    return text.replace("\r\n", "\\n").replace("\n", "\\n")


def _fold_ics_line(line: str, limit: int = 75) -> str:
    """Складывает строку iCalendar по 75 октетов (RFC 5545)."""
    if len(line.encode("utf-8")) <= limit:
        return line
    chunks: list[str] = []
    current = ""
    current_length = 0
    is_first = True
    for char in line:
        char_length = len(char.encode("utf-8"))
        budget = limit if is_first else limit - 1
        if current_length + char_length > budget:
            chunks.append(current)
            is_first = False
            current = char
            current_length = char_length
        else:
            current += char
            current_length += char_length
    chunks.append(current)
    return "\r\n ".join(chunks)


def render_ics(tasks: Sequence[Task], generated_at: datetime) -> str:
    """Формирует валидный файл календаря iCalendar со всеми дедлайнами."""
    stamp = _as_utc(generated_at).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:-//{PROJECT_NAME}//RU",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Учебные дедлайны",
        "X-WR-TIMEZONE:UTC",
    ]
    for task in tasks:
        start = task.due.strftime("%Y%m%d")
        end = (task.due + timedelta(days=1)).strftime("%Y%m%d")
        title = f"[{task.urgency}] {task.subject}: {task.title}"
        description = "\n".join(
            [
                f"Дисциплина: {task.subject}",
                f"Работа: {task.title}",
                f"Срок: {task.due.isoformat()}",
                f"Трудоёмкость: {task.hours:g} ч",
                f"Вес: {task.weight:g}",
                f"Приоритет: {task.priority:.2f}",
                f"Дней до сдачи: {task.days_left}",
            ]
        )
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{task.key}",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{start}",
                f"DTEND;VALUE=DATE:{end}",
                f"SUMMARY:{_escape_ics_text(title)}",
                f"DESCRIPTION:{_escape_ics_text(description)}",
                f"CATEGORIES:{_escape_ics_text(task.subject)}",
                "TRANSP:TRANSPARENT",
                "STATUS:CONFIRMED",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold_ics_line(line) for line in lines) + "\r\n"


def _urgency_class(urgency: str) -> str:
    return f"card card--{urgency.lower()}"


def _urgency_badge(urgency: str) -> str:
    label = URGENCY_LABELS.get(urgency, urgency)
    return f'<span class="badge badge--{urgency.lower()}">{label}</span>'


def _stat_card(label: str, value: str, hint: str) -> str:
    return "".join(
        [
            '<div class="stat">',
            f'<span class="stat__label">{html.escape(label)}</span>',
            f'<span class="stat__value">{html.escape(value)}</span>',
            f'<span class="stat__hint">{html.escape(hint)}</span>',
            "</div>",
        ]
    )


def _task_card(task: dict[str, Any], max_priority: float) -> str:
    share = 0.0
    if max_priority > 0:
        share = task["priority"] / max_priority * 100.0
    width = min(max(share, 4.0), 100.0)
    days_left = int(task["days_left"])
    if days_left < 0:
        left_text = f"просрочено на {abs(days_left)} дн."
    elif days_left == 0:
        left_text = "сдать сегодня"
    else:
        left_text = f"осталось {days_left} дн."
    meta = (
        f"Срок: {task['due']} · {left_text} · "
        f"{task['hours']:g} ч · вес {task['weight']:g}"
    )
    return "".join(
        [
            f'<article class="{_urgency_class(task["urgency"])}">',
            '<div class="card__top">',
            f"<h3>{html.escape(str(task['subject']))}</h3>",
            _urgency_badge(str(task["urgency"])),
            "</div>",
            f'<p class="card__title">{html.escape(str(task["title"]))}</p>',
            f'<p class="card__meta">{meta}</p>',
            '<div class="meter">',
            f'<div class="meter__bar" style="width: {width:.0f}%"></div>',
            "</div>",
            f'<p class="card__meta">Приоритет: {task["priority"]:.2f}</p>',
            "</article>",
        ]
    )


def _slot(item: dict[str, Any]) -> str:
    return "".join(
        [
            '<li class="slot">',
            f"<span>{html.escape(str(item['title']))}</span>",
            f"<b>{item['hours']:g} ч</b>",
            "</li>",
        ]
    )


def _day_card(day: dict[str, Any]) -> str:
    day_date = date.fromisoformat(str(day["date"]))
    load = f"{day['allocated_hours']:g}/{day['capacity_hours']:g} ч"
    head = "".join(
        [
            '<div class="day__head">',
            f'<span class="day__date">{day_date.strftime("%d.%m")}</span>',
            f'<span class="day__load">{day["weekday"]} · {load}</span>',
            "</div>",
        ]
    )
    slots = [_slot(item) for item in day["tasks"]]
    if not slots:
        slots = ['<li class="slot slot--empty">Свободно</li>']
    body = "".join(slots)
    return f'<article class="day">{head}<ul class="slots">{body}</ul></article>'


def render_html(summary: dict[str, Any]) -> str:
    """Формирует автономный HTML-дашборд со встроенным CSS."""
    counts = summary["status_counts"]
    tasks = summary["tasks"]
    week_plan = summary["week_plan"]
    total = summary["task_count"]
    done = summary["done_task_count"]
    completion = summary["completion_percent"]
    hours_left = summary["total_hours_remaining"]
    unscheduled = summary["unscheduled_hours"]
    horizon = summary["planning_horizon_days"]
    daily = summary["daily_hours_limit"]
    generated = summary["generated_at"]
    reference = summary["reference_date"]
    max_priority = max((item["priority"] for item in tasks), default=1.0) or 1.0

    stats_html = "".join(
        [
            _stat_card("Всего задач", str(total), "в файле"),
            _stat_card("Активных", str(summary["active_task_count"]), "к закрытию"),
            _stat_card("Просрочено", str(counts[STATUS_OVERDUE]), "критично"),
            _stat_card("Горит", str(counts[STATUS_BURNING]), "≤ 3 дней"),
            _stat_card("Часов", f"{hours_left:g}", "осталось"),
            _stat_card("Вне недели", f"{unscheduled:g}", "часов"),
        ]
    )

    cards = [_task_card(item, max_priority) for item in tasks]
    if not cards:
        cards = ['<p class="card__meta">Активных задач нет — всё закрыто.</p>']
    tasks_html = "".join(cards)
    days_html = "".join(_day_card(day) for day in week_plan)

    subtitle = (
        f"План на {horizon} дней: срочность, "
        f"трудоёмкость и вес дисциплины."
    )
    meta = f"Расчёт на {reference} · лимит {daily:g} ч/день · {generated}"
    header = "".join(
        [
            '<header class="hero">',
            '<p class="eyebrow">AI Engineering Lab 2026</p>',
            "<h1>Умный трекер дедлайнов</h1>",
            f'<p class="subtitle">{subtitle}</p>',
            f'<p class="meta">{meta}</p>',
            "</header>",
        ]
    )

    done_note = f"Закрыто {done} из {total} задач ({completion:g}%)"
    progress = "".join(
        [
            '<section class="panel">',
            "<h2>Прогресс по задачам</h2>",
            f'<p class="card__meta">{done_note}</p>',
            '<div class="progress">',
            f'<div class="progress__bar" style="width: {completion:g}%"></div>',
            "</div>",
            "</section>",
        ]
    )

    footer_note = "".join(
        [
            "Файл сгенерирован скриптом <code>src/planner.py</code>. ",
            "CSS встроен, внешних ресурсов нет.",
        ]
    )
    footer = "".join(
        [
            '<footer class="footer">',
            f"<p>{footer_note}</p>",
            "</footer>",
        ]
    )

    parts = [
        "<!DOCTYPE html>",
        '<html lang="ru">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>Учебный план — student-deadline-planner</title>",
        f"<style>{HTML_STYLE}</style>",
        "</head>",
        "<body>",
        header,
        "<main>",
        f'<section class="stats">{stats_html}</section>',
        progress,
        '<section class="panel">',
        "<h2>Активные задачи</h2>",
        f'<div class="grid">{tasks_html}</div>',
        "</section>",
        '<section class="panel">',
        "<h2>Расписание на неделю</h2>",
        f'<div class="days">{days_html}</div>',
        "</section>",
        "</main>",
        footer,
        "</body>",
        "</html>",
    ]
    return "\n".join(parts)


def build_manifest(
    tasks: Sequence[Task],
    active: Sequence[Task],
    reference: date,
    generated_at: datetime,
) -> dict[str, Any]:
    """Манифест результата: проект, счётчики и список файлов."""
    return {
        "project": PROJECT_NAME,
        "version": PROJECT_VERSION,
        "generated_at": _utc_iso(generated_at),
        "reference_date": reference.isoformat(),
        "task_count": len(tasks),
        "active_task_count": len(active),
        "files": list(ARTIFACT_FILES),
    }


def generate_artifacts(
    tasks: Sequence[Task],
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    today: date | None = None,
    daily_hours: float = DEFAULT_DAILY_HOURS,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    """Считает план и записывает четыре артефакта в output_dir."""
    moment = generated_at or datetime.now(timezone.utc)
    reference = today or date.today()
    active = rank_tasks(tasks, reference)
    week_plan = build_week_plan(active, reference, daily_hours)
    summary = build_summary(tasks, active, week_plan, reference, daily_hours, moment)
    manifest = build_manifest(tasks, active, reference, moment)

    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)

    ics_text = render_ics(active, moment)
    html_text = render_html(summary)
    summary_text = json.dumps(summary, ensure_ascii=False, indent=2)
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2)

    (target / "deadlines.ics").write_text(ics_text, encoding="utf-8", newline="")
    (target / "study_plan.html").write_text(html_text, encoding="utf-8")
    (target / "plan_summary.json").write_text(
        summary_text + "\n",
        encoding="utf-8",
    )
    (target / "manifest.json").write_text(
        manifest_text + "\n",
        encoding="utf-8",
    )
    return manifest


def _parse_reference_date(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise PlannerError(f"Некорректная дата --today: {value}") from exc


def build_parser() -> argparse.ArgumentParser:
    """Собирает CLI-парсер проекта."""
    parser = argparse.ArgumentParser(
        prog=PROJECT_NAME,
        description="Строит план закрытия учебных дедлайнов и артефакты.",
    )
    parser.add_argument(
        "--input",
        default=str(DEFAULT_INPUT),
        help="Путь к YAML с дедлайнами.",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Каталог для готовых артефактов.",
    )
    parser.add_argument(
        "--today",
        default=None,
        help="Опорная дата расчёта в формате YYYY-MM-DD.",
    )
    parser.add_argument(
        "--daily-hours",
        type=float,
        default=DEFAULT_DAILY_HOURS,
        help="Лимит учебных часов в день.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа CLI. Возвращает код 0 при успехе и 1 при ошибке."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        reference = _parse_reference_date(args.today)
        tasks = load_tasks(args.input)
        manifest = generate_artifacts(
            tasks,
            output_dir=args.output,
            today=reference,
            daily_hours=args.daily_hours,
        )
    except ValueError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 1

    output = Path(args.output).resolve()
    print(f"Проект: {manifest['project']}")
    print(f"Задач всего: {manifest['task_count']}")
    print(f"Активных: {manifest['active_task_count']}")
    print(f"Каталог результатов: {output}")
    for name in manifest["files"]:
        print(f"  · {name}")
    print(f"Готово: файлов — {len(manifest['files'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
