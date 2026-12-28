# Emplois du temps, Faculté d'Informatique USTHB

Plans every section and group of the faculty in one click, with no overlap.

Start: double-click `EmploiDuTemps.bat`. Needs Python 3.11 or later with `PyQt5`.

| Path | Role |
|---|---|
| `edt/swap.py` | Group swaps for TD and TP |
| `edt/planner.py` | Week and room planner; the weight of each wish is in `WISHES` |
| `edt/check.py` | Independent check of the strict rules |
| `edt/edit.py` | Changes to formations, modules, sections, groups and rooms |
| `edt/window.py`, `edt/pages.py`, `edt/sheet.py` | Window, data pages, timetable drawing and PDF |
| `edt/faculty.json` | Starting data, with placeholder teachers |
| `saved/work.json` | The faculty's edits and the last timetable. Delete it to start over |
| `data/` | Collected from the faculty site, **with real teacher names: do not deliver it** |

    python -m edt ING1-INFO A       plan without the window
    python -m edt.data              rebuild edt/faculty.json from data/
    python tests/test_rules.py      test the planner
    python tests/test_edit.py       test the data changes
    python tests/test_window.py     click through the window
