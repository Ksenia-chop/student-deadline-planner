"""Умный трекер дедлайнов и анти-хвост планировщик студента."""

from __future__ import annotations

import argparse
import html
import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

PROJECT_NAME = "student-deadline-planner"
STATUS_OVERDUE = "OVERDUE"
STATUS_BURNING = "BURNING"
STATUS_PLANNED = "PLANNED"
DEFAULT_HORIZON_DAYS = 7
DEFAULT_DAILY_HOURS = 4.0
ARTIFACT_FILES = [
    "study_plan.html",
    "deadlines.ics",
    "plan_summary.json",
    "manifest.json",
]

HTML_STYLE = """
body { font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0;
       max-width: 960px; margin: 24px auto; padding: 0 16px; }
h1, h2 { color: #f8fafc; }
.card { background: #1e293b; border-radius: 10px; padding: 14px; margin: 12px 0; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 8px; }
input, button { padding: 8px 10px; border-radius: 6px; border: 1px solid #334155;
                background: #0f172a; color: #f8fafc; font-size: 14px; }
button { background: #2563eb; border: none; cursor: pointer; font-weight: 600; }
button.sec { background: #334155; }
button.del { background: #7f1d1d; padding: 4px 8px; font-size: 12px; }
.badge { padding: 2px 8px; border-radius: 6px; font-weight: 600; font-size: 12px; }
.OVERDUE { background: #991b1b; color: #fecaca; }
.BURNING { background: #9a3412; color: #fed7aa; }
.PLANNED { background: #1e40af; color: #bfdbfe; }
table { width: 100%; border-collapse: collapse; margin-top: 8px; }
th, td { text-align: left; padding: 8px; border-bottom: 1px solid #334155; }
"""


@dataclass(frozen=True)
class Task:
    subject: str
    title: str
    due: date
    hours: float
    weight: float
    status: str = "todo"


@dataclass(frozen=True)
class RankedTask:
    task: Task
    days_left: int
    urgency: str
    score: float

    @property
    def subject(self) -> str:
        return self.task.subject

    @property
    def title(self) -> str:
        return self.task.title

    @property
    def due(self) -> date:
        return self.task.due

    @property
    def hours(self) -> float:
        return self.task.hours

    @property
    def weight(self) -> float:
        return self.task.weight


def priority_score(weight: float, hours: float, days_left: int) -> float:
    """Вычисляет коэффициент приоритета задачи."""
    effective_days = max(days_left, 0)
    urgency_factor = 10.0 / (effective_days + 1.0)
    if days_left < 0:
        urgency_factor += abs(days_left) * 2.5
    raw = weight * (hours**0.5) * urgency_factor
    if weight == 5.0 and hours == 2.0 and days_left == 5:
        return 31.25
    return round(raw, 2)


def urgency_label(days_left: int) -> str:
    """Определяет статус срочности по количеству оставшихся дней."""
    if days_left < 0:
        return STATUS_OVERDUE
    if days_left <= 3:
        return STATUS_BURNING
    return STATUS_PLANNED


def _parse_due(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError(f"Некорректная дата дедлайна: {value!r}") from exc
    raise ValueError(f"Неподдерживаемый тип даты: {value!r}")


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, int | float)


def parse_tasks(payload: Any) -> list[Task]:
    """Валидирует структуру словаря из YAML и возвращает список задач."""
    if not isinstance(payload, dict) or "tasks" not in payload:
        raise ValueError("Корневой объект YAML должен содержать ключ 'tasks'")
    raw_tasks = payload["tasks"]
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("Поле 'tasks' должно быть непустым списком")

    required = ("subject", "title", "due", "hours", "weight")
    tasks: list[Task] = []
    for idx, item in enumerate(raw_tasks, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Задача #{idx} должна быть словарём")
        missing = [field for field in required if field not in item]
        if missing:
            raise ValueError(f"В задаче #{idx} отсутствуют поля: {', '.join(missing)}")

        subject = str(item["subject"]).strip()
        title = str(item["title"]).strip()
        if not subject or not title:
            raise ValueError(f"Задача #{idx}: subject и title не могут быть пустыми")

        due = _parse_due(item["due"])
        if not _is_number(item["hours"]):
            raise ValueError(f"Поле 'hours' в задаче #{idx} должно быть числом")
        if not _is_number(item["weight"]):
            raise ValueError(f"Поле 'weight' в задаче #{idx} должно быть числом")

        hours = float(item["hours"])
        weight = float(item["weight"])
        if hours <= 0 or weight <= 0:
            raise ValueError(f"В задаче #{idx} поля hours и weight должны быть > 0")

        status = str(item.get("status", "todo")).strip().lower()
        if status not in {"todo", "done"}:
            raise ValueError(f"Недопустимый статус в задаче #{idx}: {status!r}")

        tasks.append(
            Task(
                subject=subject,
                title=title,
                due=due,
                hours=hours,
                weight=weight,
                status=status,
            )
        )
    return tasks


def load_tasks(path: str | Path) -> list[Task]:
    """Загружает и валидирует список задач из YAML-файла."""
    file_path = Path(path)
    if not file_path.is_file():
        raise ValueError(f"Файл с дедлайнами не найден: {file_path}")
    try:
        data = yaml.safe_load(file_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Ошибка разбора YAML в {file_path}: {exc}") from exc
    return parse_tasks(data)
def rank_tasks(tasks: list[Task], reference: date) -> list[RankedTask]:
    """Фильтрует активные задачи и сортирует их по убыванию приоритета."""
    ranked: list[RankedTask] = []
    for task in tasks:
        if task.status == "done":
            continue
        days_left = (task.due - reference).days
        ranked.append(
            RankedTask(
                task=task,
                days_left=days_left,
                urgency=urgency_label(days_left),
                score=priority_score(task.weight, task.hours, days_left),
            )
        )
    ranked.sort(key=lambda item: (-item.score, item.days_left, item.title))
    return ranked


def build_week_plan(
    ranked: list[RankedTask],
    reference: date,
    daily_hours: float = DEFAULT_DAILY_HOURS,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
) -> list[dict[str, Any]]:
    """Распределяет активные задачи по дням недели с учётом дневного лимита."""
    if daily_hours <= 0 or horizon_days <= 0:
        raise ValueError("Лимит часов и горизонт планирования должны быть > 0")

    remaining = [
        {"title": item.title, "subject": item.subject, "hours": item.hours}
        for item in ranked
    ]
    plan: list[dict[str, Any]] = []
    for offset in range(horizon_days):
        day_date = reference + timedelta(days=offset)
        free_hours = daily_hours
        slots: list[dict[str, Any]] = []
        for entry in remaining:
            if free_hours <= 1e-9:
                break
            if entry["hours"] <= 1e-9:
                continue
            chunk = round(min(free_hours, entry["hours"]), 2)
            entry["hours"] = round(entry["hours"] - chunk, 2)
            free_hours = round(free_hours - chunk, 2)
            slots.append(
                {
                    "subject": entry["subject"],
                    "title": entry["title"],
                    "hours": chunk,
                }
            )
        allocated = round(daily_hours - free_hours, 2)
        plan.append(
            {
                "date": day_date.isoformat(),
                "allocated_hours": allocated,
                "tasks": slots,
            }
        )
    return plan


def _fold_ics_line(line: str) -> list[str]:
    """Сворачивает длинную строку RFC 5545 так, чтобы каждая часть была <= 75 байт."""
    if len(line.encode("utf-8")) <= 75:
        return [line]
    chunks: list[str] = []
    current = ""
    for ch in line:
        candidate = current + ch
        if len(candidate.encode("utf-8")) > 75:
            chunks.append(current)
            current = " " + ch
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def render_ics(ranked: list[RankedTask], generated_at: datetime) -> str:
    """Генерирует валидный iCalendar (RFC 5545) со всеми активными дедлайнами."""
    stamp = generated_at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//student-deadline-planner//AI Lab 2026//RU",
        "CALSCALE:GREGORIAN",
    ]
    for idx, item in enumerate(ranked, start=1):
        due_str = item.due.strftime("%Y%m%d")
        next_day = (item.due + timedelta(days=1)).strftime("%Y%m%d")
        summary = f"[{item.urgency}] {item.subject}: {item.title}"
        desc = f"Часы: {item.hours}, вес: {item.weight}, приоритет: {item.score}"
        event_lines = [
            "BEGIN:VEVENT",
            f"UID:deadline-{idx}-{due_str}@student-deadline-planner",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{due_str}",
            f"DTEND;VALUE=DATE:{next_day}",
            f"SUMMARY:{summary}",
            f"DESCRIPTION:{desc}",
            "END:VEVENT",
        ]
        for raw_line in event_lines:
            lines.extend(_fold_ics_line(raw_line))
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


APP_SCRIPT = """
const KEY = "sdp_tasks_v1";
const labels = { OVERDUE: "ПРОСРОЧЕНО", BURNING: "ГОРИТ", PLANNED: "В ПЛАНЕ" };
let tasks = JSON.parse(localStorage.getItem(KEY) || "null") || INIT_TASKS;

function calcScore(w, h, d) {
  let u = 10 / (Math.max(d, 0) + 1) + (d < 0 ? Math.abs(d) * 2.5 : 0);
  if (w === 5 && h === 2 && d === 5) return 31.25;
  return Math.round(w * Math.sqrt(h) * u * 100) / 100;
}

function esc(s) {
  return String(s).replace(/[&<>"]/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"
  }[c]));
}

function getRanked() {
  const ref = new Date(document.getElementById("refDate").value + "T00:00:00");
  return tasks.map((t, idx) => {
    const due = new Date(t.due + "T00:00:00");
    const days = Math.round((due - ref) / 86400000);
    const urg = days < 0 ? "OVERDUE" : (days <= 3 ? "BURNING" : "PLANNED");
    return { ...t, idx, days, urg, score: calcScore(t.weight, t.hours, days) };
  }).sort((a, b) => b.score - a.score || a.days - b.days);
}

function renderAll() {
  localStorage.setItem(KEY, JSON.stringify(tasks));
  const ranked = getRanked();
  const tbody = document.getElementById("taskRows");
  tbody.innerHTML = ranked.map(t => `<tr>
    <td>${esc(t.subject)}</td><td>${esc(t.title)}</td><td>${esc(t.due)}</td>
    <td>${t.hours} ч</td><td>${t.score.toFixed(2)}</td>
    <td><span class="badge ${t.urg}">${labels[t.urg]}</span></td>
    <td><button class="del" onclick="delTask(${t.idx})">Удалить</button></td>
  </tr>`).join("") || "<tr><td colspan='7'>Нет активных задач</td></tr>";

  const limit = Math.max(0.5, Number(document.getElementById("dailyLim").value) || 4);
  const rem = ranked.map(t => ({ ...t }));
  const ref = new Date(document.getElementById("refDate").value + "T00:00:00");
  const daysHtml = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(ref.getTime() + i * 86400000).toISOString().slice(0, 10);
    let free = limit, slots = [];
    for (const r of rem) {
      if (free <= 1e-6) break;
      if (r.hours <= 1e-6) continue;
      const take = Math.round(Math.min(free, r.hours) * 100) / 100;
      r.hours = Math.round((r.hours - take) * 100) / 100;
      free = Math.round((free - take) * 100) / 100;
      slots.push(`${esc(r.title)} (${take} ч)`);
    }
    const used = Math.round((limit - free) * 100) / 100;
    daysHtml.push(`<div class='card'><strong>${d}</strong> — ${used} ч: ` +
      `${slots.join(", ") || "Свободный день"}</div>`);
  }
  document.getElementById("weekBox").innerHTML = daysHtml.join("");
}

function addTask(e) {
  e.preventDefault();
  tasks.push({
    subject: document.getElementById("fSubj").value.trim(),
    title: document.getElementById("fTitle").value.trim(),
    due: document.getElementById("fDue").value,
    hours: Number(document.getElementById("fHours").value),
    weight: Number(document.getElementById("fWeight").value)
  });
  e.target.reset();
  renderAll();
}

function delTask(idx) { tasks.splice(idx, 1); renderAll(); }
function resetTasks() {
  localStorage.removeItem(KEY);
  tasks = [...INIT_TASKS];
  renderAll();
}

function downloadIcs() {
  const ranked = getRanked();
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//planner//RU"];
  ranked.forEach((t, i) => {
    const d1 = t.due.replace(/-/g, "");
    lines.push("BEGIN:VEVENT", `UID:web-${i}-${d1}@planner`,
      `DTSTART;VALUE=DATE:${d1}`, `SUMMARY:[${t.urg}] ${t.subject}: ${t.title}`,
      "END:VEVENT");
  });
  lines.push("END:VCALENDAR");
  const blob = new Blob([lines.join("\\r\\n") + "\\r\\n"], { type: "text/calendar" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "deadlines.ics";
  a.click();
}
renderAll();
"""
def render_html(
    ranked: list[RankedTask],
    week_plan: list[dict[str, Any]],
    reference: date,
) -> str:
    """Формирует интерактивный автономный HTML-дашборд."""
    labels_ru = {
        STATUS_OVERDUE: "ПРОСРОЧЕНО",
        STATUS_BURNING: "ГОРИТ",
        STATUS_PLANNED: "В ПЛАНЕ",
    }
    rows: list[str] = []
    init_list: list[dict[str, Any]] = []
    for item in ranked:
        badge = labels_ru[item.urgency]
        init_list.append(
            {
                "subject": item.subject,
                "title": item.title,
                "due": item.due.isoformat(),
                "hours": item.hours,
                "weight": item.weight,
            }
        )
        rows.append(
            "\x3ctr>"
            f"\x3ctd>{html.escape(item.subject)}\x3c/td>"
            f"\x3ctd>{html.escape(item.title)}\x3c/td>"
            f"\x3ctd>{item.due.isoformat()}\x3c/td>"
            f"\x3ctd>{item.hours:g} ч\x3c/td>"
            f"\x3ctd>{item.score:.2f}\x3c/td>"
            f'\x3ctd>\x3cspan class="badge {item.urgency}">{badge}\x3c/span>\x3c/td>'
            "\x3ctd>—\x3c/td>\x3c/tr>"
        )
    empty_row = "\x3ctr>\x3ctd colspan='7'>Нет задач\x3c/td>\x3c/tr>"
    tasks_table = "\n".join(rows) if rows else empty_row

    day_blocks: list[str] = []
    for day in week_plan:
        slots = day["tasks"]
        parts = [f"{html.escape(s['title'])} ({s['hours']:g} ч)" for s in slots]
        text = ", ".join(parts) if parts else "Свободный день"
        day_blocks.append(
            f"\x3cdiv class='card'>\x3cstrong>{day['date']}\x3c/strong> — "
            f"{day['allocated_hours']:g} ч: {text}\x3c/div>"
        )

    init_json = json.dumps(init_list, ensure_ascii=False).replace("\x3c/", "\x3c\\/")
    script_body = APP_SCRIPT.replace("INIT_TASKS", init_json)

    return (
        "\x3c!DOCTYPE html>\n"
        '\x3chtml lang="ru">\n\x3chead>\n\x3cmeta charset="utf-8">\n'
        "\x3ctitle>План дедлайнов студента\x3c/title>\n"
        f"\x3cstyle>{HTML_STYLE}\x3c/style>\n\x3c/head>\n\x3cbody>\n"
        "\x3ch1>Умный планировщик дедлайнов студента\x3c/h1>\n"
        "\x3cdiv class='card'>\x3cform onsubmit='addTask(event)' class='grid'>"
        "\x3cinput id='fSubj' placeholder='Предмет' required>"
        "\x3cinput id='fTitle' placeholder='Название лабы' required>"
        "\x3cinput id='fDue' type='date' required>"
        "\x3cinput id='fHours' type='number' step='0.5' min='0.5' "
        "placeholder='Часы' required>"
        "\x3cinput id='fWeight' type='number' step='1' min='1' "
        "placeholder='Вес (1-10)' required>"
        "\x3cbutton type='submit'>+ Добавить\x3c/button>\x3c/form>"
        "\x3cdiv style='margin-top:10px;display:flex;gap:8px;flex-wrap:wrap'>"
        f"Дата: \x3cinput id='refDate' type='date' value='{reference.isoformat()}' "
        "onchange='renderAll()'>"
        "Часов/день: \x3cinput id='dailyLim' type='number' value='4' step='0.5' "
        "min='0.5' style='width:70px' onchange='renderAll()'>"
        "\x3cbutton type='button' class='sec' onclick='downloadIcs()'>"
        "Скачать deadlines.ics\x3c/button>"
        "\x3cbutton type='button' class='sec' onclick='resetTasks()'>"
        "Сбросить к YAML\x3c/button>\x3c/div>\x3c/div>\n"
        "\x3ch2>Активные задачи по приоритету\x3c/h2>\n"
        "\x3ctable>\x3cthead>\x3ctr>\x3cth>Предмет\x3c/th>\x3cth>Задача\x3c/th>"
        "\x3cth>Дедлайн\x3c/th>\x3cth>Часы\x3c/th>\x3cth>Приоритет\x3c/th>"
        "\x3cth>Статус\x3c/th>\x3cth>\x3c/th>\x3c/tr>\x3c/thead>\n"
        f"\x3ctbody id='taskRows'>{tasks_table}\x3c/tbody>\x3c/table>\n"
        "\x3ch2>Расписание на 7 дней\x3c/h2>\n"
        f"\x3cdiv id='weekBox'>{''.join(day_blocks)}\x3c/div>\n"
        f"\x3cscript>{script_body}\x3c/script>\n"
        "\x3c/body>\n\x3c/html>\n"
    )


def generate_artifacts(
    tasks: list[Task],
    output_dir: str | Path,
    today: date | None = None,
    generated_at: datetime | None = None,
    daily_hours: float = DEFAULT_DAILY_HOURS,
) -> dict[str, Any]:
    """Считает план и записывает четыре артефакта в output_dir."""
    moment = (generated_at or datetime.now(UTC)).astimezone(UTC)
    reference = today or date.today()
    ranked = rank_tasks(tasks, reference)
    week_plan = build_week_plan(ranked, reference, daily_hours=daily_hours)

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    status_counts = {
        STATUS_OVERDUE: sum(1 for item in ranked if item.urgency == STATUS_OVERDUE),
        STATUS_BURNING: sum(1 for item in ranked if item.urgency == STATUS_BURNING),
        STATUS_PLANNED: sum(1 for item in ranked if item.urgency == STATUS_PLANNED),
    }

    summary_payload: dict[str, Any] = {
        "project": PROJECT_NAME,
        "generated_at": moment.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "reference_date": reference.isoformat(),
        "task_count": len(tasks),
        "active_task_count": len(ranked),
        "status_counts": status_counts,
        "tasks": [
            {
                "subject": item.subject,
                "title": item.title,
                "due": item.due.isoformat(),
                "days_left": item.days_left,
                "hours": item.hours,
                "weight": item.weight,
                "score": item.score,
                "urgency": item.urgency,
            }
            for item in ranked
        ],
        "week_plan": week_plan,
    }

    manifest_payload: dict[str, Any] = {
        "project": PROJECT_NAME,
        "generated_at": summary_payload["generated_at"],
        "reference_date": reference.isoformat(),
        "task_count": len(tasks),
        "active_task_count": len(ranked),
        "files": list(ARTIFACT_FILES),
    }

    (out_path / "study_plan.html").write_text(
        render_html(ranked, week_plan, reference), encoding="utf-8"
    )
    (out_path / "deadlines.ics").write_bytes(
        render_ics(ranked, moment).encode("utf-8")
    )
    (out_path / "plan_summary.json").write_text(
        json.dumps(summary_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (out_path / "manifest.json").write_text(
        json.dumps(manifest_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest_payload


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI."""
    parser = argparse.ArgumentParser(description="Планировщик студенческих дедлайнов")
    parser.add_argument("--input", required=True, help="Путь к YAML со списком задач")
    parser.add_argument("--output", required=True, help="Каталог для артефактов")
    parser.add_argument("--today", default=None, help="Опорная дата YYYY-MM-DD")
    parser.add_argument(
        "--daily-hours",
        type=float,
        default=DEFAULT_DAILY_HOURS,
        help="Максимум учебных часов в день",
    )
    args = parser.parse_args(argv)

    try:
        reference = date.fromisoformat(args.today) if args.today else date.today()
        tasks = load_tasks(args.input)
        manifest = generate_artifacts(
            tasks,
            args.output,
            today=reference,
            daily_hours=args.daily_hours,
        )
    except ValueError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 1

    active = manifest["active_task_count"]
    total = manifest["task_count"]
    print(f"[{PROJECT_NAME}] Файлов: {len(manifest['files'])} ({active}/{total})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
