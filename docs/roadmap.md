# Follow-up plan for the other workflows

The RAG and Analytics repositories already have implementations. The following work is planned separately.

1. **Workflow Agent** — Start with authenticated n8n triggers and stable event and action IDs. Use PostgreSQL checkpoints and versioned LangGraph approvals. Verify replay, expired decisions, permission changes and recovery after a worker restart before enabling writes.
2. **WhatsApp Agent** — Add Meta webhook verification, consent and template rules, a durable inbox and outbox, per-conversation ordering, and staff handoff. Test duplicate callbacks and opt-outs with a test number.
3. **AI Calling Agent** — Connect Twilio Voice and ConversationRelay over authenticated WSS. Reuse the booking service and enforce slot uniqueness and idempotency in PostgreSQL. Test interruption, reconnects, concurrent bookings and human transfer with test calls.

For each service, ship a simulator, a reviewed integration contract, an architecture diagram, measured latency and a cost model. Revisit the existing RAG retrieval backend and Analytics catalog against the PDF before treating either as a shared dependency.
