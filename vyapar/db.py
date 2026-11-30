"""SQLite storage. One file, no server: easy for a pilot run by one person."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from .config import IST, settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS businesses (
    user_id      INTEGER PRIMARY KEY,
    chat_id      INTEGER,
    biz_name     TEXT,
    btype        TEXT,
    products     TEXT,
    town         TEXT,
    lat          REAL,
    lon          REAL,
    buyer_types  TEXT,      -- JSON list of buyer type ids
    radius_km    INTEGER,
    capacity     TEXT,
    profile      TEXT,      -- JSON from the AI profiler
    consent_at   TEXT,
    created_at   TEXT,
    updated_at   TEXT,
    active       INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS leads (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    source       TEXT NOT NULL,     -- osm | google
    source_id    TEXT NOT NULL,
    name         TEXT,
    buyer_type   TEXT,
    phone        TEXT,
    address      TEXT,
    lat          REAL,
    lon          REAL,
    distance_km  REAL,
    score        REAL,
    reason       TEXT,
    status       TEXT DEFAULT 'new',  -- new|shown|called|interested|order|no|dnc
    order_value  INTEGER,
    shown_at     TEXT,
    updated_at   TEXT,
    UNIQUE(user_id, source, source_id)
);
CREATE TABLE IF NOT EXISTS do_not_contact (
    user_id  INTEGER NOT NULL,
    phone    TEXT NOT NULL,
    at       TEXT,
    PRIMARY KEY (user_id, phone)
);
-- Shared local buyer directory: shops seen on the ground (signboard scans) by owners and Sakhis.
CREATE TABLE IF NOT EXISTS directory (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT,
    buyer_type  TEXT,
    phone       TEXT UNIQUE,
    address     TEXT,
    lat         REAL,
    lon         REAL,
    loc_exact   INTEGER DEFAULT 0,   -- 1 if a real location was shared, 0 if approximated
    added_by    INTEGER,
    seen_count  INTEGER DEFAULT 1,
    added_at    TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id  INTEGER,
    kind     TEXT,
    payload  TEXT,
    at       TEXT
);
"""


def now() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: str | None = None):
        self.path = path or settings.db_path
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        from .ledger import LEDGER_SCHEMA  # Phase 2 tables (stock, parties, udhaar)

        self._conn.executescript(LEDGER_SCHEMA)
        from . import money  # Phase 2.1 / 3 tables and column migrations

        money.init(self)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    # ---------- businesses ----------
    def save_business(self, user_id: int, chat_id: int, data: dict[str, Any]) -> None:
        cols = ["biz_name", "btype", "products", "town", "lat", "lon", "buyer_types", "radius_km",
                "capacity", "profile", "consent_at", "owner_gender", "area_type", "referred_by"]
        row = {c: data.get(c) for c in cols}
        for c in ("buyer_types", "profile"):
            if row[c] is not None and not isinstance(row[c], str):
                row[c] = json.dumps(row[c], ensure_ascii=False)
        ts = now()
        with self.tx() as c:
            c.execute(
                f"""INSERT INTO businesses (user_id, chat_id, {', '.join(cols)}, created_at, updated_at, active)
                    VALUES (?, ?, {', '.join('?' for _ in cols)}, ?, ?, 1)
                    ON CONFLICT(user_id) DO UPDATE SET chat_id=excluded.chat_id,
                    {', '.join(f'{k}=excluded.{k}' for k in cols)}, updated_at=excluded.updated_at, active=1""",
                (user_id, chat_id, *[row[c] for c in cols], ts, ts),
            )

    def get_business(self, user_id: int) -> dict[str, Any] | None:
        r = self._conn.execute("SELECT * FROM businesses WHERE user_id=? AND active=1", (user_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["buyer_types"] = json.loads(d["buyer_types"] or "[]")
        d["profile"] = json.loads(d["profile"] or "{}")
        return d

    def active_businesses(self) -> list[dict[str, Any]]:
        ids = [r[0] for r in self._conn.execute("SELECT user_id FROM businesses WHERE active=1")]
        return [b for b in (self.get_business(i) for i in ids) if b]

    def delete_user(self, user_id: int) -> None:
        """DPDP-style erasure: remove everything we hold about this owner."""
        with self.tx() as c:
            for t in ("businesses", "leads", "do_not_contact", "events", "items", "parties", "stock_moves", "udhaar",
                      "udhaar_payments", "subscriptions"):
                c.execute(f"DELETE FROM {t} WHERE user_id=?", (user_id,))
            c.execute("DELETE FROM members WHERE member_id=? OR owner_id=?", (user_id, user_id))
            c.execute("DELETE FROM invites WHERE owner_id=?", (user_id,))
            # Consent records are kept as proof of what was agreed, but marked revoked.
            c.execute("UPDATE credit_consents SET revoked_at=COALESCE(revoked_at, ?) WHERE user_id=?", (now(), user_id))
            # Shops they scanned are public business listings and stay, but no longer point to this owner.
            c.execute("UPDATE directory SET added_by=NULL WHERE added_by=?", (user_id,))

    # ---------- leads ----------
    def upsert_leads(self, user_id: int, leads: list[dict[str, Any]]) -> int:
        added = 0
        ts = now()
        with self.tx() as c:
            for l in leads:
                cur = c.execute(
                    """INSERT OR IGNORE INTO leads (user_id, source, source_id, name, buyer_type, phone, address,
                       lat, lon, distance_km, score, reason, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (user_id, l["source"], l["source_id"], l.get("name"), l.get("buyer_type"), l.get("phone"),
                     l.get("address"), l.get("lat"), l.get("lon"), l.get("distance_km"), l.get("score"),
                     l.get("reason"), ts),
                )
                added += cur.rowcount
        return added

    def next_new_leads(self, user_id: int, limit: int) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """SELECT * FROM leads WHERE user_id=? AND status='new'
               AND (phone IS NULL OR phone NOT IN (SELECT phone FROM do_not_contact WHERE user_id=?))
               ORDER BY score DESC, distance_km ASC LIMIT ?""",
            (user_id, user_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def shown_today(self, user_id: int) -> int:
        today = datetime.now(IST).date().isoformat()
        return self._conn.execute(
            "SELECT COUNT(*) FROM leads WHERE user_id=? AND shown_at LIKE ?", (user_id, f"{today}%")
        ).fetchone()[0]

    def mark_shown(self, lead_ids: list[int]) -> None:
        ts = now()
        with self.tx() as c:
            c.executemany("UPDATE leads SET status='shown', shown_at=?, updated_at=? WHERE id=?",
                          [(ts, ts, i) for i in lead_ids])

    def get_lead(self, lead_id: int) -> dict[str, Any] | None:
        r = self._conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
        return dict(r) if r else None

    def set_status(self, lead_id: int, status: str, order_value: int | None = None) -> None:
        with self.tx() as c:
            c.execute("UPDATE leads SET status=?, updated_at=?, order_value=COALESCE(?, order_value) WHERE id=?",
                      (status, now(), order_value, lead_id))
            if status == "dnc":
                lead = self.get_lead(lead_id)
                if lead and lead.get("phone"):
                    c.execute("INSERT OR IGNORE INTO do_not_contact (user_id, phone, at) VALUES (?,?,?)",
                              (lead["user_id"], lead["phone"], now()))

    def leads_by_status(self, user_id: int, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
        q = f"SELECT * FROM leads WHERE user_id=? AND status IN ({','.join('?' for _ in statuses)}) ORDER BY updated_at DESC"
        return [dict(r) for r in self._conn.execute(q, (user_id, *statuses)).fetchall()]

    def stale_followups(self, user_id: int, older_than_iso: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """SELECT * FROM leads WHERE user_id=? AND status IN ('called','interested') AND updated_at < ?
               ORDER BY updated_at ASC LIMIT 5""", (user_id, older_than_iso)).fetchall()
        return [dict(r) for r in rows]

    def funnel(self, user_id: int, since_iso: str | None = None) -> dict[str, int]:
        cond, args = "user_id=?", [user_id]
        if since_iso:
            cond += " AND updated_at >= ?"
            args.append(since_iso)
        out = {k: 0 for k in ("shown", "called", "interested", "order", "no", "dnc")}
        for status, n in self._conn.execute(f"SELECT status, COUNT(*) FROM leads WHERE {cond} GROUP BY status", args):
            if status in out:
                out[status] = n
        out["order_value"] = self._conn.execute(
            f"SELECT COALESCE(SUM(order_value),0) FROM leads WHERE {cond} AND status='order'", args).fetchone()[0]
        # anyone we moved past 'shown' was also shown
        out["shown"] += out["called"] + out["interested"] + out["order"] + out["no"] + out["dnc"]
        out["talked"] = out["called"] + out["interested"] + out["order"] + out["no"]
        return out

    # ---------- shared directory ----------
    def add_to_directory(self, entry: dict[str, Any], added_by: int) -> tuple[int, bool]:
        """Returns (directory id, is_new). Same phone seen again just raises its count."""
        with self.tx() as c:
            if entry.get("phone"):
                r = c.execute("SELECT id FROM directory WHERE phone=?", (entry["phone"],)).fetchone()
                if r:
                    c.execute("UPDATE directory SET seen_count=seen_count+1 WHERE id=?", (r[0],))
                    return r[0], False
            cur = c.execute(
                """INSERT INTO directory (name, buyer_type, phone, address, lat, lon, loc_exact, added_by, added_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (entry.get("name"), entry.get("buyer_type"), entry.get("phone"), entry.get("address"),
                 entry.get("lat"), entry.get("lon"), int(bool(entry.get("loc_exact"))), added_by, now()))
            return cur.lastrowid, True

    def directory_near(self, lat: float, lon: float, radius_km: float) -> list[dict[str, Any]]:
        d = radius_km / 111.0 * 1.2  # rough bounding box in degrees; exact distance is checked later
        rows = self._conn.execute(
            "SELECT * FROM directory WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?",
            (lat - d, lat + d, lon - d * 1.15, lon + d * 1.15)).fetchall()
        return [dict(r) for r in rows]

    def directory_count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM directory").fetchone()[0]

    # ---------- events (metrics for the 60-day test) ----------
    def log(self, user_id: int | None, kind: str, payload: dict[str, Any] | None = None) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO events (user_id, kind, payload, at) VALUES (?,?,?,?)",
                      (user_id, kind, json.dumps(payload or {}, ensure_ascii=False), now()))
