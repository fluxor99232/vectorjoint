# Notes for AI coding assistants

Read `docs/DEVELOPMENT.md` first: background, architecture, the joint engine,
OpenCascade 8 quirks, test conventions and open items.

* Run the tests with `QT_QPA_PLATFORM=offscreen python -m pytest -q tests` (about 10 minutes; one file, e.g. `tests/test_dovetail.py`, takes about a minute).
  Every geometry change must keep `test_joints_are_valid` green for all models.
* Never commit users' own STEP exports (their headers contain usernames and paths);
  rebuild the geometry in `tests/models.py` instead.
* The app is built per system: `packaging/build_mac.sh` (only on a Mac), `packaging/build_windows.ps1`
  (only on Windows) and `packaging/build_linux.sh` (works here). GitHub Actions builds all of them
  (`.github/workflows/build.yml`) and runs the tests on Linux and Windows (`tests.yml`); read the
  results with `gh api repos/<owner>/<repo>/actions/runs`. Platform differences live in
  `vectorjoint/app/system.py` (see docs/DEVELOPMENT.md §14).
