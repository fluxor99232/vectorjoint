# Notes for AI coding assistants

Read `docs/DEVELOPMENT.md` first: background, architecture, the joint engine,
OpenCascade 8 quirks, test conventions and open items.

* Run the tests with `QT_QPA_PLATFORM=offscreen python -m pytest -q tests` (about 10 minutes; one file, e.g. `tests/test_dovetail.py`, takes about a minute).
  Every geometry change must keep `test_joints_are_valid` green for all models.
* Never commit users' own STEP exports (their headers contain usernames and paths);
  rebuild the geometry in `tests/models.py` instead.
* The Mac app can only be built and checked on a Mac (`packaging/build_mac.sh`).
