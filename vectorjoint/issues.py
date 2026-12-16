"""How serious a message from the pipeline is.

* **error**: the result won't work as it is (parts overlap, a part falls apart,
  doesn't fit the sheet, couldn't be cut).
* **warning**: worth a look before cutting (a tool can't reach a corner, a
  joint is too short, a pocket was left out).
* **note**: for information only (a joint at an angle is cut square, a hidden
  dado became tabs). Notes don't count as issues.

Messages are plain strings (see ``Pipeline.all_warnings``); this sorts them by
what they say."""
from __future__ import annotations

LEVELS = ("error", "warning", "note")

_NOTES = (
    "°: cut square",            # angled joints: glue them
    "no dado here:",            # the joint fell back to tabs or fingers
)

_WARNINGS = (
    "only partly overlapped",   # would otherwise read as an overlap
)

_ERRORS = (
    "overlap",                  # parts overlap (also parallel ones)
    "split this part into",
    "separate pieces",
    "does not fit on",
    "joint cut failed",
    "nothing left to cut",
    "skipped '",
    "can slide in from an edge",
)


def level(message: str) -> str:
    """'error', 'warning' or 'note' for one message."""
    m = message.lower()
    if any(p.lower() in m for p in _NOTES):
        return "note"
    if any(p.lower() in m for p in _WARNINGS):
        return "warning"
    if any(p.lower() in m for p in _ERRORS):
        return "error"
    return "warning"


def counts(messages) -> dict:
    out = {k: 0 for k in LEVELS}
    for msg in messages:
        out[level(msg)] += 1
    return out
