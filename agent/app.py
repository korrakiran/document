import hashlib
import os
import secrets
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID, uuid4

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import storage
from .db import commit_result, connect
from .fields import Invoice, verify


@asynccontextmanager
async def lifespan(app):
    storage.backend()
    keys = [os.environ[n] for n in ("DOCUMENT_KEY", "REVIEW_KEY")]
    if not all(k.strip() for k in keys) or keys[0] == keys[1]:
        raise RuntimeError("Distinct credentials required")
    yield


app = FastAPI(title="Document Agent", lifespan=lifespan)


@app.exception_handler(psycopg.Error)
async def db_error(request, exc):
    return JSONResponse({"detail": "Database unavailable"}, 503)


Identity = Annotated[str, Header(pattern=r"^[A-Za-z0-9_.@-]{1,128}$")]


def scope(secret):
    def check(x_tenant: Identity, x_actor: Identity, authorization: str = Header("")):
        if not secrets.compare_digest(
            authorization.encode(), ("Bearer " + os.environ[secret]).encode()
        ):
            raise HTTPException(401, "Invalid credentials")
        return x_tenant, x_actor

    return check


user = Depends(scope("DOCUMENT_KEY"))
staff = Depends(scope("REVIEW_KEY"))


@app.get("/live")
def live():
    return {"ok": True}


@app.get("/ready")
def ready():
    with connect() as conn:
        conn.execute("SELECT id FROM document_jobs LIMIT 0")
    return {"ok": True}


def enqueue(data, identity, token):
    digest = hashlib.sha256(data).hexdigest()
    with connect() as conn:
        job = conn.execute(
            """INSERT INTO document_jobs(id,tenant,owner_id,request_key,digest,status)
          VALUES (%s,%s,%s,%s,%s,'uploading')
          ON CONFLICT(tenant,owner_id,request_key) DO UPDATE SET request_key=EXCLUDED.request_key
          RETURNING id,status,digest""",
            (uuid4(), *identity, token, digest),
        ).fetchone()
        if job["digest"] != digest:
            raise HTTPException(409, "Key already used for different content")
    if job["status"] == "uploading":
        try:
            storage.put(job["id"], data)
        except Exception:  # noqa: BLE001
            raise HTTPException(
                503, "Storage unavailable. Retry with the same key."
            ) from None
        with connect() as conn:
            conn.execute(
                "UPDATE document_jobs SET status='queued' WHERE id=%s AND status='uploading'",
                (job["id"],),
            )
    return {"id": job["id"]}


@app.post("/documents", status_code=202)
async def upload(request: Request, idempotency_key: Identity, identity=user):
    if request.headers.get("content-type", "").split(";")[0] != "application/pdf":
        raise HTTPException(415, "Send application/pdf")
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > storage.MAX_BYTES:
            raise HTTPException(413, "PDF exceeds 8 MiB")
        data.extend(part)
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
        raise HTTPException(422, "Invalid PDF envelope")
    return await run_in_threadpool(enqueue, bytes(data), identity, idempotency_key)


@app.get("/documents/{job_id}")
def status(job_id: UUID, identity=user):
    with connect() as conn:
        row = conn.execute(
            "SELECT id,status,reason,created_at FROM document_jobs WHERE id=%s AND tenant=%s AND owner_id=%s",
            (job_id, *identity),
        ).fetchone()
        if not row:
            raise HTTPException(404)
        return row


@app.get("/documents/{job_id}/result")
def download(job_id: UUID, identity=user):
    with connect() as conn:
        row = conn.execute(
            """SELECT payload FROM document_results r JOIN document_jobs j ON j.id=r.job_id
             WHERE j.id=%s AND j.tenant=%s AND j.owner_id=%s""",
            (job_id, *identity),
        ).fetchone()
        if not row:
            raise HTTPException(404)
        return JSONResponse(
            row["payload"],
            headers={
                "Content-Disposition": f'attachment; filename="{job_id}.json"',
                "Cache-Control": "no-store",
            },
        )


@app.get("/notifications")
def notifications(identity=user):
    with connect() as conn:
        return conn.execute(
            """SELECT job_id,n.created_at FROM document_notifications n JOIN document_jobs j ON j.id=n.job_id
        WHERE tenant=%s AND owner_id=%s ORDER BY n.created_at DESC LIMIT 100""",
            identity,
        ).fetchall()


@app.get("/reviews")
def queue(identity=staff):
    with connect() as conn:
        return conn.execute(
            "SELECT id,reason,created_at FROM document_jobs WHERE tenant=%s AND status='review' ORDER BY created_at LIMIT 100",
            (identity[0],),
        ).fetchall()


@app.get("/reviews/{job_id}")
def evidence(job_id: UUID, identity=staff):
    with connect() as conn:
        row = conn.execute(
            "SELECT evidence,reason FROM document_jobs WHERE id=%s AND tenant=%s AND status='review'",
            (job_id, identity[0]),
        ).fetchone()
        if not row:
            raise HTTPException(404)
        return JSONResponse(row, headers={"Cache-Control": "no-store"})


@app.get("/reviews/{job_id}/source")
def source(job_id: UUID, identity=staff):
    with connect() as conn:
        row = conn.execute(
            "SELECT digest FROM document_jobs WHERE id=%s AND tenant=%s AND status='review'",
            (job_id, identity[0]),
        ).fetchone()
    if not row:
        raise HTTPException(404)
    data = storage.read(job_id)
    if hashlib.sha256(data).hexdigest() != row["digest"]:
        raise HTTPException(409, "Source changed")
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment", "Cache-Control": "no-store"},
    )


@app.post("/reviews/{job_id}/approve")
def approve(job_id: UUID, invoice: Invoice, identity=staff):
    with connect() as conn:
        row = conn.execute(
            "SELECT evidence FROM document_jobs WHERE id=%s AND tenant=%s AND status='review' FOR UPDATE",
            (job_id, identity[0]),
        ).fetchone()
        if not row:
            raise HTTPException(404)
        try:
            result = verify(invoice, row["evidence"], manual=True)
        except ValueError:
            raise HTTPException(422, "Check field formats and cited lines") from None
        commit_result(conn, job_id, result, identity[1])
    return {"status": "completed"}


@app.post("/reviews/{job_id}/reject")
def reject(job_id: UUID, identity=staff):
    with connect() as conn:
        if not conn.execute(
            "UPDATE document_jobs SET status='failed',reason='rejected',reviewer=%s WHERE id=%s AND tenant=%s AND status='review'",
            (identity[1], job_id, identity[0]),
        ).rowcount:
            raise HTTPException(404)
    return {"status": "failed"}
