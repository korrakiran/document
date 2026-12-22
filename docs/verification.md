# Verification record

Python 3.12, local PostgreSQL 16, generated invoices and simulated providers.

- 11 pytest cases passed, including owner and tenant isolation, role separation, upload validation, idempotency conflicts, concurrent workers, manual approval and rejection, invalid amounts, fabricated evidence, model timeout, Textract pagination, repeated SQS events, partial batch retry, failed analysis and exhausted queues.
- A separate Uvicorn API and polling worker processed a generated PDF over loopback HTTP. Readiness returned 200, upload returned 202 and the authorized JSON download returned 200 with INV-42, 2026-01-10, USD and 125.00 plus evidence IDs.
- Docker Compose configuration validated. The cloud computer had less than 300 MiB free, so the full image build and Compose demo are left to the configured GitHub Actions job.
- The AWS SAM translator expanded the template offline using a placeholder S3 code URI. This checks the transform only. Live AWS, OpenAI, Supabase and Render deployments, provider quotas, scan accuracy, production load and failover were not verified.
