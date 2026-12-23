"""CSV export of the triage, for acting on by hand in the WhatsApp app."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from .store import Store
from .textutil import redact
from .tools import _rows

ORDER = {"delete": 0, "review": 1, "protected": 2, "keep": 3, "ignore": 4}
COLUMNS = [
    "bucket",
    "decided_by",
    "name",
    "kind",
    "confidence",
    "reasons",
    "inbound",
    "outbound",
    "last_activity",
    "last_inbound_redacted",
    "chat_jid",
]


def _cell(value: object) -> object:
    """Quote text a spreadsheet would run as a formula; names and messages come from strangers."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


def export_csv(store: Store, out_dir: Path, include_keep: bool = False) -> tuple[Path, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"whatsapp-agent-triage-{datetime.now():%Y%m%d-%H%M}.csv"
    rows = [
        r for r in _rows(store) if include_keep or r["bucket"] in ("delete", "review", "protected")
    ]
    rows.sort(key=lambda r: (ORDER.get(r["bucket"], 9), -(r["confidence"] or 0), r["name"] or ""))

    last_inbound = {
        r["chat_jid"]: r["content"]
        for r in store.conn.execute(
            "SELECT chat_jid, content FROM messages m WHERE from_me = 0 AND deleted = 0 "
            "AND content IS NOT NULL AND ts_epoch = (SELECT MAX(ts_epoch) FROM messages x "
            "WHERE x.chat_jid = m.chat_jid AND x.from_me = 0 AND x.deleted = 0 AND x.content IS NOT NULL)"
        )
    }
    # utf-8-sig so Excel shows names in Kannada, Telugu or Devanagari correctly.
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        for r in rows:
            sample = redact(last_inbound.get(r["chat_jid"]) or "")
            row = {
                **{k: r[k] for k in COLUMNS if k in r},
                "reasons": "; ".join(r["reasons"]),
                "last_inbound_redacted": sample[:120],
            }
            writer.writerow({k: _cell(v) for k, v in row.items()})
    return path, len(rows)
