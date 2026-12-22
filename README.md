# Document Agent

Submit a PDF, track a job, and download structured JSON with a source line ID for each field. This implements the Document Agent on page 5 of *Six AI Agent Workflows*. The first schema covers invoices. Each document must contain one invoice.

[Integration prompt](docs/integrate.md) · [Deployment](docs/deploy.md) · [Verification](docs/verification.md) · [Costs](docs/cost.md) · [Other agents](docs/roadmap.md)

## Try it locally

Use Docker Compose v2 and Python 3.12. Local mode reads text PDFs with pypdf and uses a deterministic extractor. AWS mode supports scans through Textract and uses the OpenAI Responses API. Both paths share PostgreSQL, the LangGraph extraction and review logic, and the result contract.

```sh
git clone https://github.com/korrakiran/document.git
cd document
docker compose up --build -d --wait
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python demo.py
```

The demo generates a PDF, uploads it and checks the total. The result includes `"total": {"value": "125.00", "evidence_id": "p1-l3"}`. Open [API docs](http://127.0.0.1:8010/docs) or send your own PDF.

```sh
curl -fsS http://127.0.0.1:8010/documents \
  -H 'Authorization: Bearer demo-user' -H 'X-Tenant: acme' -H 'X-Actor: alice' \
  -H 'Idempotency-Key: invoice-42' -H 'Content-Type: application/pdf' \
  --data-binary @invoice.pdf
```

Use the returned ID at `GET /documents/{id}`, then `GET /documents/{id}/result` with the same credentials and identity. Stop with `docker compose down`. The two volumes retain PDFs and records. Use synthetic documents with the demo credentials.

## Workflow

[Mermaid source](docs/workflow.mmd) · [Full-size SVG](docs/workflow.svg)

![Document Agent production workflow](docs/workflow.svg)

SQS and PostgreSQL coordinate the durable stages. LangGraph runs the extraction and evidence checks inside a worker attempt. Reviewers resolve pending jobs through the API. A database transaction writes the result, completed status and owner notification together. A retry may repeat an external call. Unique keys and row locks prevent a second result or notification.

## Code map

| Module | Responsibility |
|---|---|
| [app.py](agent/app.py) | HTTP, roles, upload replay, review and download |
| [storage.py](agent/storage.py) | S3 and local PDF storage |
| [events.py](agent/events.py) | Lambda handlers, retries and dead letters |
| [ocr.py](agent/ocr.py) | Textract forms and tables, paginated lines, local text |
| [workflow.py](agent/workflow.py) | LangGraph nodes and decisions |
| [extraction.py](agent/extraction.py) | Structured Responses request and local fixture |
| [fields.py](agent/fields.py) | Invoice schema and evidence rules |
| [worker.py](agent/worker.py) | Job claiming and state transitions |
| [db.py](agent/db.py) and [schema.sql](agent/schema.sql) | Atomic persistence and notifications |

## Extraction policy

For automatic acceptance, each label must occur once with its value on the same line. OCR confidence must be at least 90. The exact labels are `Invoice number`, `Invoice date`, `Total`, and `Currency`, each followed by a colon. Use an ISO date, nonnegative decimal total with two fractional digits, and three uppercase currency letters. The check verifies syntax and provenance. Staff must assess business validity, including currency and arithmetic. The agent uses LINE blocks from Textract's forms and tables analysis. It does not reconstruct individual line items.

Missing fields, ambiguous labels, unsupported formats or a model failure lead to staff review. Staff can correct a field by citing its exact text in a returned line. Reject and resubmit if the source has no usable text. Model input is limited to 500 lines and 30,000 text characters. One attempt uses at most one model call with a 1,200-token output limit.

## Tests

Use a disposable PostgreSQL 16 database whose test role can create schemas. Each integration test creates and drops its own schema. Run from the repo root after installing the development requirements.

```sh
TEST_DATABASE_URL=postgresql://localhost/document_test python -m pytest -q
```
