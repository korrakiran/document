CREATE TABLE IF NOT EXISTS document_jobs (
 id uuid PRIMARY KEY,
 tenant text NOT NULL, owner_id text NOT NULL,
 request_key text NOT NULL, digest text NOT NULL,
 status text NOT NULL CHECK(status IN ('uploading','queued','analyzing','review','failed','completed')),
 analysis_id text UNIQUE, reason text, evidence jsonb, reviewer text,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE (tenant, owner_id, request_key)
);
CREATE INDEX IF NOT EXISTS pending_documents ON document_jobs(status,created_at);
CREATE TABLE IF NOT EXISTS document_results (
 job_id uuid PRIMARY KEY REFERENCES document_jobs(id),
 payload jsonb NOT NULL, committed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS document_notifications (
 job_id uuid PRIMARY KEY REFERENCES document_results(job_id),
 created_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON document_jobs,document_results,document_notifications FROM PUBLIC;

-- Supabase may grant new public-schema tables to client roles by default.
DO $$
DECLARE client_role text;
BEGIN
  FOREACH client_role IN ARRAY ARRAY['anon','authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = client_role) THEN
      EXECUTE format('REVOKE ALL ON document_jobs, document_results, document_notifications FROM %I', client_role);
    END IF;
  END LOOP;
END $$;
