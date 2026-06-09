from __future__ import annotations

import csv
import sqlite3
from pathlib import Path


DEFAULT_WATCHLIST = [
    ("HPR1", "Hornsdale Power Reserve Unit 1", "battery", "battery", "SA1", "Current operational DUID used in BIDMOVE_COMPLETE for Hornsdale Power Reserve."),
    ("HPRG1", "Hornsdale Power Reserve", "battery", "battery", "SA1", "Generation side DUID; verify current registration."),
    ("HPRL1", "Hornsdale Power Reserve", "battery", "battery", "SA1", "Load side DUID; verify current registration."),
    ("VBB1", "Victorian Big Battery", "battery", "battery", "VIC1", "Current operational DUID used for Victorian Big Battery where applicable."),
    ("VBBG1", "Victorian Big Battery", "battery", "battery", "VIC1", "Generation side DUID; verify current registration."),
    ("VBBL1", "Victorian Big Battery", "battery", "battery", "VIC1", "Load side DUID; verify current registration."),
    ("ER01", "Eraring Unit 1", "traditional", "black_coal", "NSW1", "Example traditional generator."),
    ("ER02", "Eraring Unit 2", "traditional", "black_coal", "NSW1", "Example traditional generator."),
    ("ER03", "Eraring Unit 3", "traditional", "black_coal", "NSW1", "Example traditional generator."),
    ("ER04", "Eraring Unit 4", "traditional", "black_coal", "NSW1", "Example traditional generator."),
    ("BW01", "Bayswater Unit 1", "traditional", "black_coal", "NSW1", "Example traditional generator."),
    ("BW02", "Bayswater Unit 2", "traditional", "black_coal", "NSW1", "Example traditional generator."),
    ("YWPS1", "Yallourn W Unit 1", "traditional", "brown_coal", "VIC1", "Example traditional generator."),
    ("YWPS2", "Yallourn W Unit 2", "traditional", "brown_coal", "VIC1", "Example traditional generator."),
]


def seed_default_watchlist(conn: sqlite3.Connection) -> int:
    conn.executemany(
        """
        INSERT INTO unit_watchlist (duid, unit_name, unit_group, technology, regionid, notes)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(duid) DO UPDATE SET
            unit_name = excluded.unit_name,
            unit_group = excluded.unit_group,
            technology = excluded.technology,
            regionid = excluded.regionid,
            notes = excluded.notes
        """,
        DEFAULT_WATCHLIST,
    )
    conn.commit()
    return len(DEFAULT_WATCHLIST)


def import_watchlist_csv(conn: sqlite3.Connection, path: Path) -> int:
    rows = []
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        for row in reader:
            rows.append(
                (
                    row["duid"].strip().upper(),
                    row.get("unit_name", "").strip() or None,
                    row["unit_group"].strip().lower(),
                    row.get("technology", "").strip() or None,
                    row.get("regionid", "").strip().upper() or None,
                    row.get("notes", "").strip() or None,
                )
            )
    conn.executemany(
        """
        INSERT INTO unit_watchlist (duid, unit_name, unit_group, technology, regionid, notes)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(duid) DO UPDATE SET
            unit_name = excluded.unit_name,
            unit_group = excluded.unit_group,
            technology = excluded.technology,
            regionid = excluded.regionid,
            notes = excluded.notes
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def watchlist_duids(conn: sqlite3.Connection, unit_groups: list[str] | None = None) -> set[str]:
    if unit_groups:
        placeholders = ", ".join("?" for _ in unit_groups)
        rows = conn.execute(
            f"SELECT duid FROM unit_watchlist WHERE unit_group IN ({placeholders})",
            [group.lower() for group in unit_groups],
        )
    else:
        rows = conn.execute("SELECT duid FROM unit_watchlist")
    return {row["duid"].upper() for row in rows}
