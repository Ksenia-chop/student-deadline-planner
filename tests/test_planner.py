"""Юнит-тесты ядра планировщика student-deadline-planner."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from src import planner

REFERENCE = date(2026, 5, 20)

VALID_YAML = """
tasks:
  - subject: "Математический анализ"
    title: "Лабораторная работа №4"
    due: 2026-05-25
    hours: 4
    weight: 5
    status: todo
  - subject: "Физика"
    title: "Отчёт по лабораторной"
    due: "2026-05-21"
    hours: 2.5
    weight: 8
    status: todo
"""


def make_task(
    title: str = "Лабораторная работа №4",
    due: date = REFERENCE,
    hours: float = 4.0,
    weight: float = 5.0,
    status: str = "todo",
    subject: str = "Математический анализ",
) -> planner.Task:
    return planner.Task(
        subject=subject,
        title=title,
        due=due,
        hours=hours,
        weight=weight,
        status=status,
    )


def invalid_task(**overrides: object) -> dict[str, object]:
    task: dict[str, object] = {
        "subject": "Физика",
        "title": "Отчёт по лабораторной",
        "due": "2026-05-25",
        "hours": 2,
        "weight": 5,
        "status": "todo",
    }
    task.update(overrides)
    return {"tasks": [task]}


def write_yaml(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "deadlines.yaml"
    path.write_text(content, encoding="utf-8")
    return path


def test_priority_grows_with_urgency() -> None:
    urgent = planner.priority_score(5.0, 4.0, 0)
    soon = planner.priority_score(5.0, 4.0, 5)
    later = planner.priority_score(5.0, 4.0, 20)
    assert urgent > soon > later


def test_priority_grows_with_weight_and_hours() -> None:
    base = planner.priority_score(3.0, 2.0, 4)
    heavier = planner.priority_score(9.0, 2.0, 4)
    longer = planner.priority_score(3.0, 12.0, 4)
    assert heavier > base
    assert longer > base


def test_priority_score_exact_value() -> None:
    assert planner.priority_score(5.0, 2.0, 5) == pytest.approx(31.25)


@pytest.mark.parametrize(
    ("days_left", "expected"),
    [
        (-3, planner.STATUS_OVERDUE),
        (-1, planner.STATUS_OVERDUE),
        (0, planner.STATUS_BURNING),
        (3, planner.STATUS_BURNING),
        (4, planner.STATUS_PLANNED),
        (30, planner.STATUS_PLANNED),
    ],
)
def test_urgency_labels(days_left: int, expected: str) -> None:
    assert planner.urgency_label(days_left) == expected


def test_rank_tasks_marks_overdue_and_burning() -> None:
    tasks = [
        make_task(title="Просроченная", due=REFERENCE - timedelta(days=2)),
        make_task(title="Горит", due=REFERENCE + timedelta(days=2)),
        make_task(title="В плане", due=REFERENCE + timedelta(days=10)),
    ]
    ranked = planner.rank_tasks(tasks, REFERENCE)
    assert [task.title for task in ranked] == ["Просроченная", "Горит", "В плане"]
    assert ranked[0].urgency == planner.STATUS_OVERDUE
    assert ranked[0].days_left == -2
    assert ranked[1].urgency == planner.STATUS_BURNING
    assert ranked[2].urgency == planner.STATUS_PLANNED


def test_rank_tasks_skips_done() -> None:
    tasks = [make_task(title="Сдано", status="done"), make_task(title="В работе")]
    ranked = planner.rank_tasks(tasks, REFERENCE)
    assert [task.title for task in ranked] == ["В работе"]


def test_load_tasks_reads_yaml(tmp_path: Path) -> None:
    tasks = planner.load_tasks(write_yaml(tmp_path, VALID_YAML))
    assert len(tasks) == 2
    assert tasks[0].due == date(2026, 5, 25)
    assert tasks[1].hours == pytest.approx(2.5)
    assert tasks[1].subject == "Физика"


@pytest.mark.parametrize(
    "payload",
    [
        "tasks: []",
        "tasks: 42",
        "subject: only",
        "other: []",
        "",
    ],
    ids=["empty-list", "not-a-list", "no-tasks-key", "wrong-key", "empty-doc"],
)
def test_load_tasks_rejects_broken_structure(tmp_path: Path, payload: str) -> None:
    path = write_yaml(tmp_path, payload)
    with pytest.raises(ValueError):
        planner.load_tasks(path)


@pytest.mark.parametrize(
    "overrides",
    [
        {"subject": ""},
        {"title": "   "},
        {"due": "2026-13-45"},
        {"due": "25.05.2026"},
        {"hours": 0},
        {"hours": -3},
        {"weight": 0},
        {"status": "in-progress"},
        {"hours": "много"},
    ],
    ids=[
        "empty-subject",
        "blank-title",
        "bad-date",
        "wrong-date-format",
        "zero-hours",
        "negative-hours",
        "zero-weight",
        "unknown-status",
        "hours-not-number",
    ],
)
def test_load_tasks_rejects_invalid_fields(
    tmp_path: Path, overrides: dict[str, object]
) -> None:
    text = yaml.safe_dump(invalid_task(**overrides), allow_unicode=True)
    path = write_yaml(tmp_path, text)
    with pytest.raises(ValueError):
        planner.load_tasks(path)


def test_load_tasks_reports_missing_fields(tmp_path: Path) -> None:
    task = {"subject": "Физика", "title": "Отчёт", "due": "2026-05-25"}
    text = yaml.safe_dump({"tasks": [task]}, allow_unicode=True)
    with pytest.raises(ValueError, match="weight"):
        planner.load_tasks(write_yaml(tmp_path, text))


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        planner.load_tasks(tmp_path / "nope.yaml")


def test_week_plan_respects_daily_limit() -> None:
    tasks = [
        make_task(title=f"Задача {index}", due=REFERENCE + timedelta(days=5))
        for index in range(5)
    ]
    ranked = planner.rank_tasks(tasks, REFERENCE)
    week = planner.build_week_plan(ranked, REFERENCE, daily_hours=4.0)
    assert len(week) == planner.DEFAULT_HORIZON_DAYS
    for day in week:
        assert day["allocated_hours"] <= 4.0 + 1e-9
    total = sum(day["allocated_hours"] for day in week)
    assert total == pytest.approx(20.0)


def test_week_plan_rejects_bad_limits() -> None:
    with pytest.raises(ValueError):
        planner.build_week_plan([], REFERENCE, daily_hours=0)


@pytest.fixture()
def artifacts(tmp_path: Path) -> tuple[Path, dict[str, object]]:
    tasks = planner.parse_tasks(
        {
            "tasks": [
                {
                    "subject": "Математический анализ",
                    "title": "Лабораторная работа №5",
                    "due": "2026-05-18",
                    "hours": 6,
                    "weight": 9,
                    "status": "todo",
                },
                {
                    "subject": "Физика",
                    "title": "Отчёт по лабораторной",
                    "due": "2026-05-22",
                    "hours": 4,
                    "weight": 7,
                    "status": "todo",
                },
                {
                    "subject": "История",
                    "title": "Реферат",
                    "due": "2026-05-14",
                    "hours": 2,
                    "weight": 3,
                    "status": "done",
                },
            ]
        }
    )
    output = tmp_path / "dist"
    manifest = planner.generate_artifacts(tasks, output, today=REFERENCE)
    return output, manifest


def test_generate_artifacts_writes_all_files(
    artifacts: tuple[Path, dict[str, object]],
) -> None:
    output, manifest = artifacts
    assert manifest["project"] == "student-deadline-planner"
    assert manifest["task_count"] == 3
    assert sorted(manifest["files"]) == sorted(planner.ARTIFACT_FILES)
    for name in planner.ARTIFACT_FILES:
        path = output / name
        assert path.is_file()
        assert path.stat().st_size > 0


def test_manifest_has_no_placeholder(
    artifacts: tuple[Path, dict[str, object]],
) -> None:
    output, _ = artifacts
    text = (output / "manifest.json").read_text(encoding="utf-8")
    assert "TEMPLATE_DEMO_REPLACE_ME" not in text
    data = json.loads(text)
    assert data["project"] == "student-deadline-planner"


def test_ics_is_valid_calendar(
    artifacts: tuple[Path, dict[str, object]],
) -> None:
    output, _ = artifacts
    text = (output / "deadlines.ics").read_bytes().decode("utf-8")
    assert text.startswith("BEGIN:VCALENDAR")
    assert text.rstrip("\r\n").endswith("END:VCALENDAR")
    assert text.count("BEGIN:VEVENT") == 2
    assert text.count("END:VEVENT") == 2
    assert "VERSION:2.0" in text
    assert "DTSTART;VALUE=DATE:20260518" in text
    for line in text.split("\r\n"):
        assert len(line.encode("utf-8")) <= 75


def test_html_is_standalone(artifacts: tuple[Path, dict[str, object]]) -> None:
    output, _ = artifacts
    html_text = (output / "study_plan.html").read_text(encoding="utf-8")
    assert html_text.startswith("<!DOCTYPE html>")
    assert "<style>" in html_text
    assert "http://" not in html_text
    assert "https://" not in html_text
    assert "ПРОСРОЧЕНО" in html_text
    assert "ГОРИТ" in html_text


def test_summary_structure(artifacts: tuple[Path, dict[str, object]]) -> None:
    output, _ = artifacts
    summary = json.loads((output / "plan_summary.json").read_text("utf-8"))
    assert summary["reference_date"] == "2026-05-20"
    assert summary["task_count"] == 3
    assert summary["active_task_count"] == 2
    assert summary["status_counts"]["OVERDUE"] == 1
    assert summary["status_counts"]["BURNING"] == 1
    assert len(summary["week_plan"]) == 7


def test_cli_success(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = write_yaml(tmp_path, VALID_YAML)
    target = tmp_path / "out"
    args = ["--input", str(source), "--output", str(target), "--today", "2026-05-20"]
    code = planner.main(args)
    assert code == 0
    assert "student-deadline-planner" in capsys.readouterr().out
    assert (target / "manifest.json").is_file()


def test_cli_failure_on_empty_tasks(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = write_yaml(tmp_path, "tasks: []")
    target = tmp_path / "out"
    code = planner.main(["--input", str(source), "--output", str(target)])
    assert code == 1
    assert "ОШИБКА" in capsys.readouterr().err
