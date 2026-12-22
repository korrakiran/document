import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from agent import events, extraction, ocr, storage
from agent.app import app
from agent.db import connect
from agent.worker import once
from demo import invoice

USER = {"Authorization": "Bearer user", "X-Tenant": "a", "X-Actor": "owner"}
STAFF = {**USER, "Authorization": "Bearer staff", "X-Actor": "manager"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCUMENT_BACKEND", "local")
    monkeypatch.setenv("DOCUMENT_DIR", str(tmp_path))
    monkeypatch.setenv("PLANNER", "local")
    monkeypatch.setenv("DOCUMENT_KEY", "user")
    monkeypatch.setenv("REVIEW_KEY", "staff")
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    schema = "test_" + uuid4().hex
    with connect() as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        admin.commit()
        monkeypatch.setenv(
            "DATABASE_URL",
            make_conninfo(
                os.environ["TEST_DATABASE_URL"], options=f"-c search_path={schema}"
            ),
        )
        try:
            with connect() as conn:
                conn.execute(Path("agent/schema.sql").read_text())
            with TestClient(app) as c:
                yield c
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def upload(client, data, headers=USER, key="abc"):
    return client.post(
        "/documents",
        content=data,
        headers={**headers, "Content-Type": "application/pdf", "Idempotency-Key": key},
    )


def test_isolation_replay_and_result(client):
    assert client.get("/ready").status_code == 200
    data = invoice()
    job = upload(client, data).json()["id"]
    assert upload(client, data).json()["id"] == job
    assert upload(client, invoice("24.00")).status_code == 409
    assert once() and not once()
    url = f"/documents/{job}"
    assert client.get(url + "/result", headers=USER).json()["total"] == {
        "value": "125.00",
        "evidence_id": "p1-l3",
    }
    assert len(client.get("/notifications", headers=USER).json()) == 1
    for headers in ({**USER, "X-Tenant": "b"}, {**USER, "X-Actor": "bob"}):
        assert client.get(url, headers=headers).status_code == 404
        assert client.get(url + "/result", headers=headers).status_code == 404
        assert not client.get("/notifications", headers=headers).json()


def test_review(client):
    data = invoice(extra="Total: 45.00")
    job = upload(client, data).json()["id"]
    once()
    url = f"/reviews/{job}"
    assert client.get(url, headers=USER).status_code == 401
    assert client.get(url, headers={**STAFF, "X-Tenant": "b"}).status_code == 404
    assert client.get(url + "/source", headers=STAFF).content == data
    lines = client.get(url, headers=STAFF).json()["evidence"]
    fields = extraction.simulate(lines).model_dump()
    fields["total"]["value"] = "99.00"
    assert client.post(url + "/approve", headers=STAFF, json=fields).status_code == 422
    fields["total"]["value"] = "45.00"
    assert client.post(url + "/approve", headers=STAFF, json=fields).status_code == 200
    assert client.post(url + "/approve", headers=STAFF, json=fields).status_code == 404
    assert client.get(f"/documents/{job}/result", headers=USER).json() == fields


def test_reject_upload(client):
    assert upload(client, b"hello").status_code == 422
    assert upload(client, b"x" * (storage.MAX_BYTES + 1)).status_code == 413
    assert upload(client, b"x", STAFF).status_code == 401


def test_model_failure(client, monkeypatch):
    job = upload(client, invoice()).json()["id"]
    monkeypatch.setenv("PLANNER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "fake")

    def fail(*args, **kwargs):
        raise extraction.httpx.ReadTimeout("timeout")

    monkeypatch.setattr(extraction.httpx, "post", fail)
    once()
    assert client.get("/reviews", headers=STAFF).json()[0]["id"] == job
    assert client.post(f"/reviews/{job}/reject", headers=STAFF).status_code == 200
    assert client.get(f"/documents/{job}", headers=USER).json()["status"] == "failed"


@pytest.mark.parametrize("outcome", ["SUCCEEDED", "FAILED", "dead"])
def test_events(client, monkeypatch, outcome):
    job = upload(client, invoice()).json()["id"]
    lines = ocr.local(job)
    monkeypatch.setenv("DOCUMENT_BACKEND", "aws")
    monkeypatch.setenv("DOCUMENT_BUCKET", "private")
    monkeypatch.setenv("TOPIC_ARN", "topic")
    monkeypatch.setenv("TEXTRACT_ROLE_ARN", "role")
    calls = []

    class Fake:
        def start_document_analysis(self, **kw):
            calls.append(kw["ClientRequestToken"])
            return {"JobId": "id"}

        def get_document_analysis(self, **kw):
            blocks = [
                {
                    "Id": i,
                    "BlockType": "LINE",
                    "Text": v["text"],
                    "Confidence": 100,
                    "Page": 1,
                }
                for i, v in lines.items()
            ]
            if "NextToken" not in kw:
                return {
                    "Blocks": blocks[:2],
                    "NextToken": "second",
                    "JobStatus": "SUCCEEDED",
                }
            return {"Blocks": blocks[2:], "JobStatus": "SUCCEEDED"}

    monkeypatch.setattr(ocr, "aws", lambda name: Fake())

    def deliver(body, handler=events.handler):
        event = {"Records": [{"body": json.dumps(body), "messageId": "1"}]}
        assert handler(event, None) == {"batchItemFailures": []}

    for _ in range(2):
        deliver(
            {
                "Records": [
                    {
                        "eventName": "ObjectCreated:Put",
                        "s3": {
                            "bucket": {"name": "private"},
                            "object": {"key": storage.key(job)},
                        },
                    }
                ]
            }
        )
    assert calls == [job]
    for _ in range(2):
        deliver(
            {
                "TopicArn": "topic",
                "Message": json.dumps(
                    {
                        "JobTag": job,
                        "JobId": "id",
                        "API": "StartDocumentAnalysis",
                        "Status": outcome,
                    }
                ),
            },
            events.exhausted if outcome == "dead" else events.handler,
        )
    expected = "completed" if outcome == "SUCCEEDED" else "failed"
    assert client.get(f"/documents/{job}", headers=USER).json()["status"] == expected
    assert len(client.get("/notifications", headers=USER).json()) == int(
        expected == "completed"
    )


def test_model_citation_is_checked(client, monkeypatch):
    monkeypatch.setenv("PLANNER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    job = upload(client, invoice()).json()["id"]
    fields = extraction.simulate(ocr.local(job)).model_dump()
    fields["invoice_number"]["evidence_id"] = "invented"

    def response(url, **kwargs):
        body = kwargs["json"]
        assert body["text"]["format"]["strict"] and not body["store"]
        return extraction.httpx.Response(
            200,
            request=extraction.httpx.Request("POST", url),
            json={
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": json.dumps(fields)}
                        ],
                    }
                ],
            },
        )

    monkeypatch.setattr(extraction.httpx, "post", response)
    once()
    assert (
        client.get("/reviews", headers=STAFF).json()[0]["reason"]
        == "evidence_check_failed"
    )
    assert client.get(f"/documents/{job}/result", headers=USER).status_code == 404


def test_parallel_workers(client):
    from concurrent.futures import ThreadPoolExecutor

    upload(client, invoice())
    with ThreadPoolExecutor(2) as executor:
        jobs = [executor.submit(once) for _ in range(2)]
        assert sum(job.result() for job in jobs) == 1
    assert len(client.get("/notifications", headers=USER).json()) == 1


def test_invalid_amount(client):
    job = upload(client, invoice("1.123")).json()["id"]
    once()
    assert client.get(f"/documents/{job}", headers=USER).json()["status"] == "review"


def test_sqs_partial_retry(monkeypatch):
    monkeypatch.setenv("DOCUMENT_BACKEND", "aws")
    records = [
        {"messageId": "a", "body": json.dumps({"Event": "s3:TestEvent"})},
        {"messageId": "b", "body": "bad"},
    ]
    assert events.handler({"Records": records}, None) == {
        "batchItemFailures": [{"itemIdentifier": "b"}]
    }
