import sqlite3
import os
import json
from contextlib import closing
from pathlib import Path

DB_PATH = Path(
    os.environ.get("FINSENTRY_DB_PATH")
    or (Path(__file__).resolve().parents[1] / "finsentry.db")
)


def init_db():
    with closing(sqlite3.connect(DB_PATH)) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS scored_transactions (
                transaction_id TEXT PRIMARY KEY,
                features_json TEXT NOT NULL,
                anomaly_score REAL NOT NULL,
                alert INTEGER NOT NULL CHECK (alert IN (0, 1)),
                model_version TEXT NOT NULL,
                scored_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rule_versions (
                version INTEGER PRIMARY KEY AUTOINCREMENT,
                min_alert_amount REAL CHECK (min_alert_amount >= 0)
            )
            """
        )    
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(scored_transactions)")
        }
        if "rule_version" not in columns:
            connection.execute(
                "ALTER TABLE scored_transactions ADD COLUMN rule_version INTEGER"
            )
        connection.commit()
def save_decision(features, decision):
    saved = save_decisions([(features, decision)])
    return saved[0] if saved is not None else None


def save_decisions(items):
    saved = []

    with closing(sqlite3.connect(DB_PATH)) as connection:
        with connection:
            for features, decision in items:
                transaction_id = decision["transaction_id"]
                connection.execute(
                    """
                    INSERT INTO scored_transactions (
                        transaction_id, features_json, anomaly_score,
                        alert, model_version
                    )
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(transaction_id) DO NOTHING
                    """,
                    (
                        transaction_id,
                        json.dumps(features, sort_keys=True),
                        decision["anomaly_score"],
                        int(decision["alert"]),
                        decision["model_version"],
                    ),
                )
                stored_features, score, alert, version = connection.execute(
                    """
                    SELECT features_json, anomaly_score, alert, model_version
                    FROM scored_transactions
                    WHERE transaction_id = ?
                    """,
                    (transaction_id,),
                ).fetchone()

                if json.loads(stored_features) != features:
                    connection.rollback()
                    return None

                saved.append({
                    "transaction_id": transaction_id,
                    "anomaly_score": score,
                    "alert": bool(alert),
                    "model_version": version,
                })

    return saved      

def get_decision(transaction_id):
    with closing(sqlite3.connect(DB_PATH)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT transaction_id, anomaly_score, alert, model_version, scored_at
            FROM scored_transactions
            WHERE transaction_id = ?
            """,
            (transaction_id,),
        ).fetchone()

    if row is None:
        return None

    decision = dict(row)
    decision["alert"] = bool(decision["alert"])
    return decision

def save_rules(min_alert_amount):
    with closing(sqlite3.connect(DB_PATH)) as connection:
        with connection:
            cursor = connection.execute(
                "INSERT INTO rule_versions (min_alert_amount) VALUES (?)",
                (min_alert_amount,),
            )
            version = cursor.lastrowid

    return {
        "rule_version": version,
        "min_alert_amount": min_alert_amount,
    }
def get_active_rules():
    with closing(sqlite3.connect(DB_PATH)) as connection:
        row = connection.execute(
            """
            SELECT version, min_alert_amount
            FROM rule_versions
            ORDER BY version DESC
            LIMIT 1
            """
        ).fetchone()

    return row if row is not None else (None, None)

def list_decisions(alert, start_date, end_date, limit, offset):
    with closing(sqlite3.connect(DB_PATH)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT transaction_id, anomaly_score, alert,
                   model_version, rule_version, scored_at
            FROM scored_transactions
            WHERE (? IS NULL OR alert = ?)
              AND (? IS NULL OR date(scored_at) >= ?)
              AND (? IS NULL OR date(scored_at) <= ?)
            ORDER BY scored_at DESC, transaction_id DESC
            LIMIT ? OFFSET ?
            """,
            (alert, alert, start_date, start_date, end_date, end_date, limit, offset),
        ).fetchall()

    decisions = []
    for row in rows:
        decision = dict(row)
        decision["alert"] = bool(decision["alert"])
        decisions.append(decision)

    return decisions