# SUBMISSION 
- **Студент:** Ксения Шаньгина
- **Проект:** Умный трекер дедлайнов и анти-хвост планировщик студента
- **Репозиторий:** https://github.com/Ksenia-chop/student-deadline-planner
- **Основная ветка:** `main`
- **Стек:** Python 3.11, PyYAML, ruff, pytest, GitHub Actions

## 1. Где что лежит

| Что | Путь |
| --- | --- |
| Входные данные | `data/deadlines.yaml` |
| Бизнес-логика и CLI | `src/planner.py` |
| Юнит-тесты | `tests/test_planner.py` |
| Единый контроль качества | `scripts/quality_gate.py` |
| Проверка гигиены репозитория | `scripts/repo_hygiene.py` |
| Проверка декларации ИИ | `scripts/check_ai_declaration.py` |
| Проверка артефактов | `scripts/verify_result.py` |
| Quality CI | `.github/workflows/01-quality.yml` |
| Project CI | `.github/workflows/02-project.yml` |
| Декларация ИИ | `AI_MODELS.md` |

## 2. Quality CI — пять проверок

Workflow **01 - Quality CI**: https://github.com/Ksenia-chop/student-deadline-planner/actions/workflows/01-quality.yml

Ссылка на успешный запуск: `https://github.com/Ksenia-chop/student-deadline-planner/actions/runs/47394215622`

Запускается при `push` в `main`, при `pull_request` и вручную.
Внутри выполняется `python scripts/quality_gate.py`, который
последовательно прогоняет:

| № | Проверка | Команда |
| --- | --- | --- |
| 1 | Линтер | `ruff check .` |
| 2 | Форматирование | `ruff format --check .` |
| 3 | Юнит-тесты | `pytest -v` |
| 4 | Гигиена репозитория | `python scripts/repo_hygiene.py` |
| 5 | Декларация ИИ | `python scripts/check_ai_declaration.py` |

Отчёт сохраняется в `reports/quality.json` и всегда выгружается
артефактом `quality-report` (`if: ${{ always() }}`). Если падает хотя бы
одна проверка, скрипт возвращает `exit code 1` и job становится красной.
Нигде не используются `|| true`, `continue-on-error` или `echo PASS`.

## 3. Project CI — от данных к проверенным артефактам

Workflow **02 - Project CI**: https://github.com/Ksenia-chop/student-deadline-planner/actions/workflows/02-project.yml

Ссылка на успешный запуск: `https://github.com/Ksenia-chop/student-deadline-planner/actions/runs/47394215635`

Запускается при `push` в `main` с изменениями в `data/**` или `src/**`,
а также вручную (`Run workflow`). Состоит из двух job'ов:

1. **produce** — ставит `requirements.txt`, выполняет
   `python -m src.planner --input data/deadlines.yaml --output dist`
   и выгружает `dist/` как артефакт **project-result**
   (при отсутствии файлов job падает: `if-no-files-found: error`).
2. **consume** (`needs: produce`) — скачивает `project-result` в
   `received/` и запускает `python scripts/verify_result.py received/`,
   проверяя:
   - наличие `manifest.json` и поле `project` без заглушки
     `TEMPLATE_DEMO_REPLACE_ME`;
   - существование `study_plan.html`, `deadlines.ics`,
     `plan_summary.json`;
   - что `.ics` начинается с `BEGIN:VCALENDAR` и заканчивается
     `END:VCALENDAR`;
   - что HTML не пустой.

### Где скачать результат

1. **Actions** -> **02 - Project CI** -> последний успешный запуск.
2. Внизу страницы блок **Artifacts**.
3. Скачать **project-result** — архив с `study_plan.html`,
   `deadlines.ics`, `plan_summary.json`, `manifest.json`.
4. Там же лежит **quality-report** из Quality CI (`quality.json`).

## 4. Как воспроизвести локально

```bash
pip install -r requirements-dev.txt
python -m src.planner --input data/deadlines.yaml --output dist
python scripts/quality_gate.py
python scripts/verify_result.py dist/
