# Cost assumptions

Rates below are estimates from page 5 of the supplied PDF. They were not independently verified. Confirm region, volume tiers, quotas and current rates before budgeting.

- [Textract](https://aws.amazon.com/textract/pricing/) Oregon sample. Pages × ($0.015 tables + $0.05 forms). Both features on 1,000 pages cost $65.
- [OpenAI](https://openai.com/api/pricing/) GPT-5.4 mini. (Input tokens × $0.75 + output tokens × $4.50) / 1,000,000. For 500 two-page invoices averaging 2,000 input and 300 output tokens per invoice, allow $1.425.
- [Supabase](https://supabase.com/pricing) Pro from $25/month shared and [Render](https://render.com/pricing) compute from $7/month. A paid workspace may add $25/month.

Example total for 500 invoices is about $98.43 before S3 storage and requests, Lambda, SQS, SNS, Secrets Manager, network, logs, workspace fees, retries, taxes and human review. Local mode incurs no provider API calls. Measure actual token counts, pages, retries and staff time before setting a price per document.
