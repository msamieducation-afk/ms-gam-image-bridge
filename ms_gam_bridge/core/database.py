"""SQLite persistence layer (WAL mode) for requests, history, audit logs, and agent telemetry."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ms_gam_bridge.app_info import get_data_dir
from ms_gam_bridge.core.security import redact_secrets

VALID_STATUSES = {
    "awaiting_approval",
    "approved",
    "generating",
    "downloading",
    "completed",
    "failed",
    "cancelled",
    "rejected",
    "provider_unavailable",
    "manual_browser_action_required",
}

ACTIVE_QUEUE_STATUSES = {
    "awaiting_approval",
    "approved",
    "generating",
    "downloading",
    "manual_browser_action_required",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def compute_dedup_hash(
    prompt: str,
    provider: str,
    aspect_ratio: str,
    destination_dir: str,
) -> str:
    normalized = "|".join([
        " ".join(prompt.strip().split()).lower(),
        provider.strip().lower(),
        aspect_ratio.strip().lower(),
        destination_dir.strip().lower(),
    ])
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class Database:
    """Thread-safe SQLite database repository with crash-safe WAL persistence."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (get_data_dir() / "bridge.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=30.0,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS counters (
                    name TEXT PRIMARY KEY,
                    value INTEGER NOT NULL
                );

                INSERT OR IGNORE INTO counters (name, value) VALUES ('image_request', 0);

                CREATE TABLE IF NOT EXISTS requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT UNIQUE NOT NULL,
                    requesting_agent TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    provider_mode TEXT NOT NULL DEFAULT 'browser_profile',
                    model TEXT,
                    prompt TEXT NOT NULL,
                    original_prompt TEXT NOT NULL,
                    aspect_ratio TEXT NOT NULL DEFAULT '1:1',
                    resolution TEXT,
                    destination_dir TEXT NOT NULL,
                    preferred_filename TEXT,
                    final_image_path TEXT,
                    preview_thumbnail_path TEXT,
                    image_width INTEGER,
                    image_height INTEGER,
                    image_format TEXT,
                    file_size_bytes INTEGER,
                    status TEXT NOT NULL,
                    progress_percent INTEGER NOT NULL DEFAULT 0,
                    status_message TEXT,
                    error_message TEXT,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    max_retries INTEGER NOT NULL DEFAULT 2,
                    idempotency_key TEXT,
                    dedup_hash TEXT,
                    provider_job_ref TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    approved_at TEXT,
                    started_at TEXT,
                    completed_at TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
                CREATE INDEX IF NOT EXISTS idx_requests_created_at ON requests(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_requests_dedup ON requests(dedup_hash);
                CREATE INDEX IF NOT EXISTS idx_requests_idemp ON requests(idempotency_key);

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    request_id TEXT,
                    details TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_logs(timestamp DESC);

                CREATE TABLE IF NOT EXISTS agent_activity (
                    agent_name TEXT PRIMARY KEY,
                    last_transport TEXT NOT NULL,
                    last_tool TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    total_calls INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return dict(row)

    def _next_request_id(self, cur: sqlite3.Cursor) -> str:
        cur.execute(
            "UPDATE counters SET value = value + 1 WHERE name = 'image_request'"
        )
        cur.execute("SELECT value FROM counters WHERE name = 'image_request'")
        seq = int(cur.fetchone()[0])
        return f"IMG-{seq:04d}"

    def add_audit_log(
        self,
        actor: str,
        action: str,
        request_id: str | None = None,
        details: str | dict[str, Any] | None = None,
    ) -> None:
        if isinstance(details, dict):
            details_str = json.dumps(details, ensure_ascii=False)
        else:
            details_str = str(details) if details is not None else ""
        details_str = redact_secrets(details_str)[:2000]
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO audit_logs (timestamp, actor, action, request_id, details)
                VALUES (?, ?, ?, ?, ?)
                """,
                (utc_now_iso(), actor, action, request_id, details_str),
            )
            self._conn.commit()

    def list_audit_logs(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def record_agent_activity(
        self,
        agent_name: str,
        transport: str,
        tool_name: str,
    ) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO agent_activity (agent_name, last_transport, last_tool, last_seen_at, total_calls)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(agent_name) DO UPDATE SET
                    last_transport = excluded.last_transport,
                    last_tool = excluded.last_tool,
                    last_seen_at = excluded.last_seen_at,
                    total_calls = agent_activity.total_calls + 1
                """,
                (agent_name, transport, tool_name, now),
            )
            self._conn.commit()

    def list_agent_activity(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM agent_activity ORDER BY last_seen_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def find_duplicate_request(
        self,
        *,
        idempotency_key: str | None,
        dedup_hash: str,
        window_seconds: int,
    ) -> dict[str, Any] | None:
        with self._lock:
            if idempotency_key:
                row = self._conn.execute(
                    """
                    SELECT * FROM requests
                    WHERE idempotency_key = ?
                      AND status NOT IN ('cancelled', 'rejected', 'failed')
                    ORDER BY id DESC LIMIT 1
                    """,
                    (idempotency_key,),
                ).fetchone()
                if row:
                    return dict(row)

            if window_seconds > 0:
                rows = self._conn.execute(
                    """
                    SELECT * FROM requests
                    WHERE dedup_hash = ?
                      AND status NOT IN ('cancelled', 'rejected', 'failed')
                    ORDER BY id DESC LIMIT 5
                    """,
                    (dedup_hash,),
                ).fetchall()
                now = datetime.now(timezone.utc)
                for row in rows:
                    try:
                        created = datetime.fromisoformat(row["created_at"])
                        if (now - created).total_seconds() <= window_seconds:
                            return dict(row)
                    except Exception:
                        continue
            return None

    def create_request(
        self,
        *,
        requesting_agent: str,
        provider: str,
        provider_mode: str,
        model: str | None,
        prompt: str,
        aspect_ratio: str,
        resolution: str | None,
        destination_dir: str,
        preferred_filename: str | None = None,
        max_retries: int = 2,
        idempotency_key: str | None = None,
        dedup_hash: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        if dedup_hash is None:
            dedup_hash = compute_dedup_hash(prompt, provider, aspect_ratio, destination_dir)

        with self._lock:
            cur = self._conn.cursor()
            request_id = self._next_request_id(cur)
            cur.execute(
                """
                INSERT INTO requests (
                    request_id, requesting_agent, provider, provider_mode, model,
                    prompt, original_prompt, aspect_ratio, resolution,
                    destination_dir, preferred_filename, status, progress_percent,
                    status_message, max_retries, idempotency_key, dedup_hash,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    requesting_agent,
                    provider,
                    provider_mode,
                    model,
                    prompt,
                    prompt,
                    aspect_ratio,
                    resolution,
                    destination_dir,
                    preferred_filename,
                    "awaiting_approval",
                    0,
                    "Waiting for user approval in desktop queue.",
                    max_retries,
                    idempotency_key,
                    dedup_hash,
                    now,
                    now,
                ),
            )
            self._conn.commit()
            created = self.get_request(request_id)
            assert created is not None
        self.add_audit_log(
            requesting_agent,
            "submit_request",
            request_id=request_id,
            details={"provider": provider, "aspect_ratio": aspect_ratio, "destination": destination_dir},
        )
        return created

    def get_request(self, request_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
            return self._row_to_dict(row)

    def update_request(self, request_id: str, **fields: Any) -> dict[str, Any] | None:
        if not fields:
            return self.get_request(request_id)
        if "status" in fields and fields["status"] not in VALID_STATUSES:
            raise ValueError(f"Invalid request status: {fields['status']}")
        if "error_message" in fields and fields["error_message"]:
            fields["error_message"] = redact_secrets(str(fields["error_message"]))
        if "status_message" in fields and fields["status_message"]:
            fields["status_message"] = redact_secrets(str(fields["status_message"]))

        fields["updated_at"] = utc_now_iso()
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        vals = list(fields.values()) + [request_id]
        with self._lock:
            self._conn.execute(
                f"UPDATE requests SET {cols} WHERE request_id = ?",
                vals,
            )
            self._conn.commit()
            return self.get_request(request_id)

    def list_requests(
        self,
        *,
        statuses: list[str] | None = None,
        provider: str | None = None,
        agent: str | None = None,
        search: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if statuses:
            placeholders = ", ".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            params.extend(statuses)
        if provider:
            clauses.append("provider = ?")
            params.append(provider)
        if agent:
            clauses.append("requesting_agent = ?")
            params.append(agent)
        if search:
            like = f"%{search.strip()}%"
            clauses.append("(request_id LIKE ? OR prompt LIKE ? OR destination_dir LIKE ?)")
            params.extend([like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM requests {where_sql} ORDER BY id DESC LIMIT ?",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def list_approved_fifo(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM requests WHERE status = 'approved' ORDER BY id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_dashboard_counts(self) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) as cnt FROM requests GROUP BY status"
            ).fetchall()
            counts = {s: 0 for s in VALID_STATUSES}
            total = 0
            for r in rows:
                counts[r["status"]] = int(r["cnt"])
                total += int(r["cnt"])
            counts["total"] = total
            counts["active_jobs"] = (
                counts["approved"]
                + counts["generating"]
                + counts["downloading"]
                + counts["manual_browser_action_required"]
            )
            return counts

    def recover_interrupted_jobs(self) -> list[str]:
        """Safely restore unfinished jobs after an unexpected shutdown without duplicate billing."""
        recovered: list[str] = []
        with self._lock:
            rows = self._conn.execute(
                "SELECT request_id, provider_mode, status FROM requests WHERE status IN ('generating', 'downloading')"
            ).fetchall()
            for row in rows:
                req_id = row["request_id"]
                mode = row["provider_mode"]
                if mode == "browser_profile":
                    self.update_request(
                        req_id,
                        status="manual_browser_action_required",
                        status_message="Restored after restart. Complete or import image from browser profile.",
                    )
                else:
                    self.update_request(
                        req_id,
                        status="failed",
                        error_message=(
                            "Application closed while job was in progress. "
                            "Click Retry to run safely without automatic duplicate billing."
                        ),
                        status_message="Interrupted by unexpected close; safe retry available.",
                    )
                recovered.append(req_id)
        if recovered:
            self.add_audit_log(
                "system",
                "crash_recovery",
                details={"recovered_request_ids": recovered},
            )
        return recovered
