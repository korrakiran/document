"""Lambda entry points for S3 and SNS notifications delivered through SQS."""

import json
import os
from urllib.parse import unquote_plus
from uuid import UUID

from . import ocr
from .db import connect
from .storage import backend, key
from .worker import fail, finish


def process(job_id, event=None, dead=False):
    with connect() as conn:
        job = conn.execute(
            "SELECT * FROM document_jobs WHERE id=%s FOR UPDATE", (job_id,)
        ).fetchone()
        if not job or job["status"] in ("completed", "review", "failed"):
            return
        if event is None:
            if job["status"] == "analyzing":
                return
            if dead:
                fail(conn, job_id, "upload_queue_exhausted")
                return
            analysis = ocr.start(job_id)
            conn.execute(
                "UPDATE document_jobs SET analysis_id=%s,status='analyzing' WHERE id=%s",
                (analysis, job_id),
            )
            return
        if not job["analysis_id"]:
            raise RuntimeError("Awaiting analysis claim")
        if job["analysis_id"] != event["JobId"]:
            return
        if dead or event["Status"] != "SUCCEEDED":
            fail(
                conn,
                job_id,
                "completion_queue_exhausted" if dead else "analysis_failed",
            )
            return
        finish(conn, job_id, ocr.fetch(job["analysis_id"]))


def dispatch(body, dead):
    if body.get("Event") == "s3:TestEvent":
        return
    if "Records" in body:
        for record in body["Records"]:
            data = record["s3"]
            if data["bucket"]["name"] != os.environ["DOCUMENT_BUCKET"] or not record[
                "eventName"
            ].startswith("ObjectCreated:"):
                continue
            name = unquote_plus(data["object"]["key"])
            job_id = UUID(name.removeprefix("uploads/").removesuffix(".pdf"))
            if name == key(job_id):
                process(job_id, dead=dead)
    else:
        if body["TopicArn"] != os.environ["TOPIC_ARN"]:
            raise ValueError("Unexpected SNS topic")
        message = json.loads(body["Message"])
        if message["API"] == "StartDocumentAnalysis":
            process(UUID(message["JobTag"]), message, dead)


def batch(event, dead):
    if backend() != "aws":
        raise RuntimeError("AWS backend required")
    failures = []
    for record in event["Records"]:
        try:
            dispatch(json.loads(record["body"]), dead)
        except Exception:  # noqa: BLE001
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


def handler(event, context):
    return batch(event, False)


def exhausted(event, context):
    return batch(event, True)
