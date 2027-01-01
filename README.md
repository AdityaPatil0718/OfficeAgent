# Office repairs agent

LangGraph coordinator + FastMCP tools + PostgreSQL (source of truth) + Pinecone (retrieval) +
Gemini + LangSmith, with a plain HTML/CSS/JS frontend.

## Run it

```bash
docker compose up -d                      # PostgreSQL
cd backend
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                      # add your Gemini, Pinecone and LangSmith keys
python -m scripts.import_log ../data/log.json        # your entries, see log.example.json
python run.py                             # use this, not the uvicorn command (Windows)
```

Then open http://127.0.0.1:8000. The backend serves the UI, so no second server is needed.

The Pinecone index is created on first use (dense 768 + sparse, dotproduct metric). If an index
with that name already exists with another metric or size, delete it or pick a new name.

## Sample week

Set `TODAY_OVERRIDE=2027-01-18` in `.env`, then `python -m scripts.import_log ../data/sample_log.json`
(or type the entries in chat; a leading date such as `Tue 12 Jan` is read as the entry date).
Leave `TODAY_OVERRIDE` empty to use the real date.

## Tables

Created automatically at startup: `log_entries`, `jobs`, `job_history`, `job_actions`, `suppliers`,
`resources`, `message_approvals`. LangGraph keeps chat memory in a separate `langgraph` schema.
There is no migration tool, so changing an existing table means altering or recreating it.

## How it works

- A message is classified, then follows one fixed path in `graph.py`.
- `POST /api/chat` streams one JSON object per line (status, text, done). Confirmations and drafts arrive whole.
- Entries are committed before any model call. Failed ones can be reprocessed from History.
- Each entry is marked once it is in Pinecone, and retried until then. If Pinecone is down, keyword search still works.
- Job status, dates and actions come from PostgreSQL. Older entries never overwrite newer state.
- A partial supplier name matching several suppliers triggers a question.
- Approval is only possible through `POST /api/approvals/{id}`. No MCP tool can approve or send.
  "Sending" appends to `data/sent_messages.log`; there is no email code.
- Access codes next to words like "code", "PIN" or "password" are masked before text goes to
  Gemini, Pinecone, LangSmith or the UI. The original stays in PostgreSQL.

## Attachments

- **Attach** in chat adds photos, PDF or TXT (10 MB each) to the log entry you send with them.
- Files appear again in answers about the same job, or ask "show me the leak photos".
- A supplier draft picks up that job's files. Add or remove them before approving.

## Differences from the design document

- Flatter layout: one module per layer instead of one folder per layer.
- `approve_message` and `simulate_send_message` are deliberately not agent tools.
- `update_job` is part of `ingest_log_entry`, so a job can't change without a source entry.
- No Alembic, `audit_logs`, `sessions` or `vector_outbox` tables, to keep it simple.
- No `users` table: there is one office user, and `APP_API_TOKEN` is the only authentication.

## Limits

- Suitable for local development. Add real user accounts before exposing it to a network.
- The secret masking is pattern-based and can miss codes written in unusual ways.
- Uploaded files are stored but their contents are not read or indexed.
- Only the citation codes are checked against the sources, not every sentence of an answer.

## Tests

```bash
# use an empty throwaway database: its tables are dropped
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/office_test python -m pytest
```
Gemini and Pinecone are faked in the tests, so they check the application rules, not model quality.
