import os
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from claims.schema import Observation

Action = Literal["confirm", "correct", "request_documents"]
ACTION_LABELS = {
    "confirm": "Dato confirmado",
    "correct": "Corrección registrada",
    "request_documents": "Documentación solicitada",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS review_decisions (
    id INTEGER PRIMARY KEY,
    browser_id TEXT NOT NULL,
    case_id TEXT NOT NULL,
    finding_code TEXT NOT NULL,
    finding_message TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('confirm', 'correct', 'request_documents')),
    observation TEXT,
    reviewed_value TEXT,
    reason TEXT NOT NULL,
    submission_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (browser_id, submission_id)
)
"""


@dataclass(frozen=True)
class Decision:
    finding_code: str
    finding_message: str
    action: Action
    observation: Observation | None
    reviewed_value: str | None
    reason: str
    created_at: str


@contextmanager
def database():
    path = Path(os.getenv("CLAIMS_REVIEW_DB", "output/reviews.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            connection.execute(SCHEMA)
            yield connection


def history(browser_id: str, case_id: str) -> list[Decision]:
    with database() as connection:
        rows = connection.execute(
            """
            SELECT finding_code, finding_message, action, observation,
                   reviewed_value, reason, created_at
            FROM review_decisions
            WHERE browser_id = ? AND case_id = ?
            ORDER BY id DESC
            """,
            (browser_id, case_id),
        ).fetchall()
    return [
        Decision(
            finding_code=row["finding_code"],
            finding_message=row["finding_message"],
            action=row["action"],
            observation=Observation.model_validate_json(row["observation"]) if row["observation"] else None,
            reviewed_value=row["reviewed_value"],
            reason=row["reason"],
            created_at=row["created_at"],
        )
        for row in rows
    ]


def record(
    browser_id: str,
    case_id: str,
    finding_code: str,
    finding_message: str,
    action: Action,
    observation: Observation | None,
    reviewed_value: str | None,
    reason: str,
    submission_id: str,
) -> None:
    with database() as connection:
        connection.execute(
            """
            INSERT INTO review_decisions (
                browser_id, case_id, finding_code, finding_message, action,
                observation, reviewed_value, reason, submission_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (browser_id, submission_id) DO NOTHING
            """,
            (
                browser_id, case_id, finding_code, finding_message, action,
                observation.model_dump_json() if observation else None,
                reviewed_value, reason, submission_id,
            ),
        )


def latest_by_finding(decisions: list[Decision]) -> dict[str, Decision]:
    latest: dict[str, Decision] = {}
    for decision in decisions:
        latest.setdefault(decision.finding_code, decision)
    return latest
