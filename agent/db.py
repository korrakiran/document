import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def connect():
    return psycopg.connect(
        os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=5
    )


def commit_result(conn, job_id, fields, reviewer=None):
    # Caller holds the job row lock. All three writes share its transaction.
    conn.execute(
        "INSERT INTO document_results(job_id,payload) VALUES (%s,%s)",
        (job_id, Jsonb(fields)),
    )
    conn.execute("INSERT INTO document_notifications(job_id) VALUES (%s)", (job_id,))
    conn.execute(
        "UPDATE document_jobs SET status='completed', reviewer=%s, reason=NULL WHERE id=%s",
        (reviewer, job_id),
    )


if __name__ == "__main__":
    with connect() as db:
        db.execute(Path(__file__).with_name("schema.sql").read_text())
