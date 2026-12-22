# Deployment guide

The local Compose stack uses demo credentials and a shared data volume. The cloud topology uses a private FastAPI service, PostgreSQL, private S3 storage and queue-driven Lambda workers. Configure all AWS resources in one Textract-enabled region.

## Database

Provision a dedicated PostgreSQL database or isolated schema. For Supabase, use a private schema outside the Data API and TLS connection strings. Set the same search path for all roles. Run `DATABASE_URL=... python -m agent.db` from an installed checkout as a migration administrator. The SQL creates tables and revokes public and default Supabase client access. Review existing grants separately.

Create distinct login roles for the API and workers with schema USAGE and no DDL or admin permissions. Adapt these grants to your role names and run as the owner.

```sql
GRANT SELECT, INSERT, UPDATE ON document_jobs TO document_api;
GRANT SELECT, UPDATE ON document_jobs TO document_worker;
GRANT SELECT, INSERT ON document_results, document_notifications TO document_api;
GRANT INSERT ON document_results, document_notifications TO document_worker;
```

All tenant checks are in the service. Use separate deployments or additional database policies if stronger separation is required. The migration initializes a new installation. Review future schema changes as migrations before rolling out new code.

## AWS workers

Use a clean checkout with no secrets, local environments or PDFs in the build directory. Install AWS SAM CLI and Docker. Store a JSON secret containing the worker DATABASE_URL and OPENAI_API_KEY in Secrets Manager. Use the secret name as WorkerSecret. Pick a new globally unique BucketName.

```sh
sam build --use-container
sam deploy --guided --capabilities CAPABILITY_IAM
```

Review the change set and cost before deploying. The [SAM template](../template.yaml) creates a retained private bucket, event queues and policies, Textract notification role and topic, Lambda workers and a shared dead-letter queue. Keep the default SNS envelope. The worker must reach PostgreSQL and OpenAI over TLS. Configure networking for your database and provider. Secret references resolve during a stack update. Update the functions after credential rotation.

A worker processes one message at a time. The two main triggers each allow two concurrent invocations. Adjust concurrency, PostgreSQL connections, Lambda quotas and Textract limits together. The same job UUID is the analysis token and JobTag. Keep redelivery within Textract's token and result retention windows. Failures are retried by SQS. After five receives the failure worker records a terminal failure for the matching job. Malformed messages can continue to retry until expiry. Alarm on queue age, dead letters, Lambda errors and throttling.

## API on Render or another container host

Build the Dockerfile. Use a private service behind authenticated host routes and TLS. Bind the platform port with `uvicorn agent.app:app --host 0.0.0.0 --port "$PORT"` if the platform assigns it. Use /live and /ready for process and database checks. The latter does not exercise cloud credentials.

| Setting | Value |
|---|---|
| DOCUMENT_BACKEND | aws |
| DOCUMENT_BUCKET | Bucket name from the stack |
| AWS_DEFAULT_REGION | Same region as the stack |
| DATABASE_URL | API role DSN with TLS |
| DOCUMENT_KEY, REVIEW_KEY | Distinct random server-only secrets |

Use the boto3 credential chain with a scoped role or short-lived credentials. Allow only s3:PutObject and s3:GetObject under uploads/ for this service. Restrict bucket writers to the trusted API. The Lambda role reads those objects. The API does not need the OpenAI key. In local mode set DOCUMENT_DIR on the API and worker to the same private directory, set DOCUMENT_BACKEND=local, and set PLANNER=local on the worker. Only use trusted fixtures with the local parser.

## Release checks

- Use staging PDFs with readable text, scans, conflicting totals and missing fields. Verify Textract callbacks, model refusals, manual approval, owner access and retry exhaustion. Test duplicate SQS delivery and failure after an external call.
- Limit request sizes, rates, page counts and processing budgets at ingress. The built-in check covers the PDF envelope and bytes. Scan untrusted files and isolate document viewers. The local parser accepts at most 50 pages. A small cloud upload can still have many billable pages.
- Reconcile stale uploading jobs by replaying the original request with its key. Inspect queued or analyzing jobs against SQS, Lambda and Textract before redriving. Processing holds a row lock and database connection through external calls. Size timeouts accordingly.
- Establish retention for PDF objects, extracted text, results, notifications and backups together. Use synthetic data until vendor processing and privacy settings are approved. OpenAI receives OCR text and line IDs with storage disabled in the Responses request. Reviewers can download original documents.
