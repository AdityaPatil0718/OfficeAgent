# Office repairs agent

LangGraph coordinator + FastMCP tools + PostgreSQL (source of truth) + Pinecone (retrieval) +
Gemini + LangSmith, with a plain HTML/CSS/JS frontend.

## Flow

```mermaid
flowchart TD
    A["Message or attachment<br/>POST /api/chat"] --> H{"Just a greeting<br/>or thanks?"}
    H -- yes --> Z
    H -- no --> B{"Cached answer?<br/>same words and context,<br/>data unchanged"}
    B -- yes --> Z(["Reply in chat"])
    B -- no --> C["Classify intent<br/>(Gemini)"]
    C --> D{"Read question<br/>already answered?"}
    D -- yes --> Z
    D -- no --> E{"Intent"}

    E -- new_log --> L["Save entry to PostgreSQL,<br/>then extract jobs and actions"]
    E -- "job_status, my_actions,<br/>supplier_owes" --> J["Look up PostgreSQL,<br/>phrase the facts"]
    E -- question --> Q["Search the log and job state,<br/>answer with citations"]
    E -- "show_files, show_messages" --> S["Fetch files or messages"]
    E -- draft_message --> M["Write supplier draft,<br/>save as pending"]
    E -- clarification --> K["Finish the waiting<br/>entry or draft"]
    E -- other --> O["Short help message"]

    L & J & Q & S & M & K & O --> Z

    L -. "background indexing" .-> V[("Pinecone")]
    V -. "retrieval" .-> Q
```

- A message with files is recorded as `new_log`, unless it asks for a draft or answers a question.
- If a supplier name is unclear, the reply asks which one. Your answer arrives as `clarification`.

### Message approval

```mermaid
stateDiagram-v2
    [*] --> pending : draft written
    pending --> simulated_sent : Approve
    pending --> rejected : Reject
    rejected --> pending : Rewrite it or Edit it
    simulated_sent --> [*]
```

## Run it

```bash
cd backend
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                      # add your Gemini key; Pinecone and LangSmith are optional
python -m scripts.import_log ../data/sample_log.json        # your entries, see log.example.json
python run.py                             # use this, not the uvicorn command (Windows)
```

`run.py` does not auto-reload, so restart it after changing Python files.

Then open http://127.0.0.1:8000. The backend serves the UI, so no second server is needed.

The Pinecone index is created on first use (dense 768 + sparse, dotproduct metric). If an index
with that name already exists with another metric or size, delete it or pick a new name.

## Sample week

Set `TODAY_OVERRIDE=2027-01-18` in `.env`, then `python -m scripts.import_log ../data/sample_log.json`
(or type the entries in chat; a leading date such as `Tue 12 Jan` is read as the entry date).
Leave `TODAY_OVERRIDE` empty to use the real date.

## Running without a database or Pinecone

Each setting in `backend/.env` is decided on its own. A blank one gets local storage, created in
`data/` on first start; a provided one is used instead.

| `DATABASE_URL` | `PINECONE_API_KEY` | Database | Vector search |
|---|---|---|---|
| blank | blank | Local SQLite | Local Chroma |
| provided | blank | Your PostgreSQL | Local Chroma |
| blank | provided | Local SQLite | Pinecone |
| provided | provided | Your PostgreSQL | Pinecone |

Local SQLite is `office.db` and `chat_memory.db`. Local Chroma is `vectors/`, and it ranks results by
shared words instead of using the reranker. No server.

The startup log says which ones are in use. `GEMINI_API_KEY` is still needed to answer; without it
the app starts and tells you to add it.

- Switching database later starts empty: nothing is copied across.
- Switching between Chroma and Pinecone: run
  `UPDATE log_entries SET indexed = false, index_attempts = 0;` so entries are indexed again.
- Local mode is for one running app. Stop the server before running `scripts.import_log`.
- A `DATABASE_URL` that is set but unreachable stops startup; it never falls back silently.

## Tables

Created automatically at startup: `log_entries`, `jobs`, `job_history`, `job_actions`, `suppliers`,
`resources`, `message_approvals`. LangGraph keeps chat memory in a separate `langgraph` schema.
There is no migration tool, so changing an existing table means altering or recreating it.

## How it works

- A bare greeting or thanks is answered at once, without a model call or database lookup.
- Any other message is classified, then follows one fixed path in `graph.py`.
- Answers to read-only questions are cached in memory. A change to stored data or a new day gets a
  fresh answer, and a restart empties the cache. Logging and drafting are never cached.
- A rejected draft can be rewritten or edited (`POST /api/approvals/{id}/revise`), which makes it pending again.
- `POST /api/chat` streams one JSON object per line (status, text, done). Confirmations and drafts arrive whole.
- Entries are committed before any model call. Failed ones can be reprocessed from History.
- Each entry is marked once it is in Pinecone, and retried until then. If Pinecone is down, keyword search still works.
- Job status, dates and actions come from PostgreSQL. Older entries never overwrite newer state.
- A partial supplier name matching several suppliers triggers a question.
- Approval is only possible through `POST /api/approvals/{id}`. No MCP tool can approve or send.
  "Sending" appends to `data/sent_messages.log`; there is no email code.
- Access codes next to words like "code", "PIN" or "password" are masked before text goes to
  Gemini, Pinecone, LangSmith or the UI. The original stays in PostgreSQL.

## Guardrails

- A message that opens by asking for a code or password, or to override or reveal the instructions, is refused before any model call.
- Numbers in a supplier draft that were not in the details used to write it are flagged for you to check.
  The flag on the draft card is cleared by a restart. Words such as month names are not checked.
- Already in place: code masking, citation checks, and approval before anything is sent.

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