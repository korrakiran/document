# Integrate the Document Agent

Copy this prompt into a coding agent in the host repository.

```text
Implement Document Agent using https://github.com/korrakiran/document.
Inspect the existing app's authentication, tenancy, permissions, HTTP client,
upload UI, jobs, notifications, deployment and test conventions. Reuse them.
Keep service credentials on the server. Resolve tenant and actor from the
authenticated session and verify reviewer privileges before every staff call.
Proxy PDF uploads and use a stable request key for each submission. Save the
job ID with its owner. Show progress, review, failure and completion states.
Poll notifications and deduplicate by job_id. Present evidence and source PDF
only to authorized reviewers. Support correction, approval and rejection.
Recheck access before downloading JSON and escape all extracted content.
Confirm the field schema and labels match the business documents. Adapt the
schema, extraction instructions, validators, fixtures and tests together.
Update application code, environment examples and setup docs. Run tests for
cross-tenant access, revoked roles, duplicate submissions, failed extraction,
review races and downloads. Report changes and any unverified dependencies.
```

## HTTP contract

Send `Authorization: Bearer <key>`, `X-Tenant` and `X-Actor`. Use stable IDs containing up to 128 letters, digits, underscores, dots, hyphens or @. The private service trusts the host's assertions. Both service keys work across tenants. A browser must never receive either key.

| Method and route | Role | Behavior |
|---|---|---|
| POST /documents | User | Raw application/pdf, 8 MiB maximum, Idempotency-Key header. 202 with id. |
| GET /documents/{id} | Owner | Status, reason, creation time |
| GET /documents/{id}/result | Owner | Completed JSON attachment |
| GET /notifications | Owner | Latest 100 completions, newest first |
| GET /reviews | Staff | Oldest 100 pending jobs in tenant |
| GET /reviews/{id} | Staff | Reason and evidence map with page, text and confidence |
| GET /reviews/{id}/source | Staff | Original PDF attachment while under review |
| POST /reviews/{id}/approve | Staff | Corrected fields with matching evidence |
| POST /reviews/{id}/reject | Staff | Final failure |

Approval body example for the demo's line IDs

```json
{
  "invoice_number": {"value": "INV-42", "evidence_id": "p1-l1"},
  "invoice_date": {"value": "2026-01-10", "evidence_id": "p1-l2"},
  "total": {"value": "125.00", "evidence_id": "p1-l3"},
  "currency": {"value": "USD", "evidence_id": "p1-l4"}
}
```

Use the actual opaque IDs from the evidence endpoint. A job progresses through uploading, queued, analyzing (AWS only), optional review, then completed or failed. Poll with bounded exponential backoff. For timeouts or 503 during submission, retry identical bytes with the same key and identity. A changed digest returns 409. A missing or inaccessible record, pending download or resolved review returns 404. Correct the request on 413, 415 or 422. A rejected document requires a new request key.

Notifications are a polling feed. Use saved job IDs for reconciliation if more than 100 completions can occur between polls. The host owns email or push delivery.
