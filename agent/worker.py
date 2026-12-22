"""Local polling and shared transactional state transitions."""

import logging
import time

from psycopg.types.json import Jsonb

from . import ocr
from .db import commit_result, connect
from .storage import backend
from .workflow import graph


def finish(conn, job_id, lines):
    state = graph.invoke({"lines": lines})
    conn.execute(
        "UPDATE document_jobs SET evidence=%s WHERE id=%s", (Jsonb(lines), job_id)
    )
    if "reason" in state:
        conn.execute(
            "UPDATE document_jobs SET status='review',reason=%s WHERE id=%s",
            (state["reason"], job_id),
        )
    else:
        commit_result(conn, job_id, state["result"])


def fail(conn, job_id, reason):
    conn.execute(
        "UPDATE document_jobs SET status='failed',reason=%s WHERE id=%s",
        (reason, job_id),
    )


def once():
    if backend() != "local":
        raise RuntimeError("Use SQS handlers for AWS")
    with connect() as conn:
        job = conn.execute(
            "SELECT id FROM document_jobs WHERE status='queued' ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED"
        ).fetchone()
        if not job:
            return False
        try:
            lines = ocr.local(job["id"])
        except Exception:  # noqa: BLE001
            fail(conn, job["id"], "unreadable_pdf")
        else:
            finish(conn, job["id"], lines)
        return True


if __name__ == "__main__":
    while True:
        try:
            if not once():
                time.sleep(1)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).error("Worker failed, retrying after rollback")
            time.sleep(5)
