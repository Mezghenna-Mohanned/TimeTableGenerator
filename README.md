# Emplois du temps, Faculté d'Informatique USTHB

Plans every section and group of the faculty in one click, with no overlap.

Start: double-click `EmploiDuTemps.bat`. Needs Python 3.11 or later with `PyQt5`.

## Days off
- First year never comes on Saturday.
- Every group gets a second day off when it fits, even if one day then ends at 16:10. After such a day, the next one is free when possible.
- Online lectures are only placed on a day when the section does not come.

## Files
| Path | Role |
|---|---|
| `edt/swap.py` | Group swaps for TD and TP |
| `edt/planner.py` | Week and room planner; the weight of each wish is in `WISHES` |
| `edt/check.py` | Independent check of the strict rules |
| `edt/edit.py` | Changes to formations, modules, sections, teachers' skills and rooms |
| `edt/dashboard.py` | Dashboard: modules of S1 and S2, teachers and their modules, rooms |
| `edt/window.py`, `edt/pages.py`, `edt/sheet.py` | Window, forms, timetable drawing and PDF |
| `edt/faculty.json` | Starting data of each semester, with placeholder teachers |
| `edt/semesters.py` | Builds that file; S2 uses last year's S2 modules |
| `edt/staff.py` | Shares the teaching between 150 placeholder teachers (`TEACHERS` in `semesters.py`) |
| `edt/store.py` | Saves the semesters |
| `saved/work.json` | The faculty's edits and the last timetable of each semester. Delete it to start over |
| `data/` | Collected from the faculty site, **with real teacher names: do not deliver it** |

    python -m edt ING1-INFO A       plan without the window
    python -m edt.semesters         rebuild edt/faculty.json from data/
    python tests/test_rules.py      test the planner
    python tests/test_edit.py       test the data changes
    python tests/test_semesters.py  test the two semesters
    python tests/test_window.py     click through the window
    cd /d "C:\Users\firefly\Desktop\LALA js1"
    python -m edt.window
    del saved\work.json