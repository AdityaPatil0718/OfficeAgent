import asyncio
import json
import logging
import time
import secrets
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from pydantic import BaseModel, Field
from psycopg import AsyncConnection
from psycopg.rows import dict_row

from . import database as db
from .config import BACKEND_DIR, get_settings
from .graph import build_graph, small_talk
from .mcp_server import build_mcp
from .providers import MissingKey
from .security import configure_tracing, redact
from .services import Services

log = logging.getLogger(__name__)
ALLOWED_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
                 ".jpeg": "image/jpeg", ".txt": "text/plain"}
MAX_UPLOAD = 10 * 1024 * 1024


class ChatIn(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    message: str = Field("", max_length=8000)
    attachment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class ReviseIn(BaseModel):
    subject: str | None = Field(None, max_length=300)
    body: str | None = Field(None, max_length=8000)  # empty means "rewrite it for me"


class AttachmentsIn(BaseModel):
    attachment_ids: list[uuid.UUID] = Field(max_length=20)


class ReprocessIn(BaseModel):
    ambiguous_name: str
    supplier: str


class DecisionIn(BaseModel):
    approve: bool
    content_hash: str


@asynccontextmanager
async def chat_memory(settings):
    """LangGraph's conversation memory, in the same kind of database as the rest."""
    if settings.use_sqlite:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        async with AsyncSqliteSaver.from_conn_string(str(settings.storage_dir / "chat_memory.db")) as saver:
            await saver.setup()
            yield saver
        return
    # the chat-memory tables go in their own schema, away from the app's tables
    async with await AsyncConnection.connect(
            settings.psycopg_url, autocommit=True, prepare_threshold=0, row_factory=dict_row) as conn:
        await conn.execute("CREATE SCHEMA IF NOT EXISTS langgraph")
        await conn.execute("SET search_path TO langgraph")
        saver = AsyncPostgresSaver(conn)
        await saver.setup()
        yield saver


def create_app(settings=None, providers=None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_tracing()
        if providers is None:
            from .providers import Providers
            live = Providers(settings)
        else:
            live = providers
        uvlog = logging.getLogger("uvicorn.error")
        uvlog.info("Database: %s", f"local SQLite in {settings.storage_dir}" if settings.use_sqlite
                   else "PostgreSQL (DATABASE_URL)")
        uvlog.info("Vector search: %s", "local Chroma" if settings.use_local_vectors else "Pinecone")
        engine, sessions = db.make_sessionmaker(settings.sqlalchemy_url)
        services = Services(sessions, live, settings)

        async def worker():
            while True:
                try:
                    if getattr(live, "ready", True):
                        await services.index_pending()
                except Exception:
                    log.exception("Indexing worker error")
                await asyncio.sleep(5)

        await db.init_db(engine)
        async with chat_memory(settings) as saver:
            app.state.services = services
            app.state.graph = build_graph(services, build_mcp(services), saver)
            task = asyncio.create_task(worker())
            try:
                yield
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                await engine.dispose()

    async def auth(x_api_token: str = Header("")):
        if settings.app_api_token and not secrets.compare_digest(
                x_api_token.encode(), settings.app_api_token.encode()):
            raise HTTPException(401, "Invalid or missing API token")

    app = FastAPI(title="Office Repairs Agent", lifespan=lifespan, dependencies=[Depends(auth)])
    locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    @app.get("/api/today")
    async def today():
        return {"today": settings.today().isoformat(), "user": settings.office_user}

    running: set[asyncio.Task] = set()

    async def prepare(body: ChatIn, services) -> tuple[dict, dict]:
        attached = await services.files([str(i) for i in body.attachment_ids])
        text = body.message.strip()
        if not text and attached:
            text = "Attached: " + ", ".join(f["name"] for f in attached)
        if not text:
            raise HTTPException(400, "Type a message or attach a file")
        ids = [f["id"] for f in attached]
        inputs = {"messages": [HumanMessage(text, additional_kwargs={"files": ids})], "attachments": ids}
        return inputs, {"configurable": {"thread_id": body.session_id}}

    async def run_graph(graph, inputs, config, emit) -> None:
        """Run one message to completion, even if the browser has gone away."""
        # messages of one chat run one after another, in the order they arrived
        async with locks[config["configurable"]["thread_id"]]:
            started, state = time.perf_counter(), {}
            try:
                async for mode, data in graph.astream(inputs, config, stream_mode=["custom", "values"]):
                    if mode == "values":
                        state = data
                    else:
                        emit({"type": "text" if "text" in data else "status", **data})
                emit({"type": "done", **{k: state.get(k) for k in ("reply", "sources", "draft", "drafts", "files")}})
            except MissingKey as exc:
                emit({"type": "error", "text": str(exc)})
            except Exception:
                log.exception("Chat failed")
                emit({"type": "error", "text": "I hit a snag with that one. Check the server log."})
            finally:
                logging.getLogger("uvicorn.error").info("Reply took %.1fs", time.perf_counter() - started)

    async def save_turn(graph, inputs, config, reply: str) -> None:
        async with locks[config["configurable"]["thread_id"]]:
            try:
                await graph.aupdate_state(
                    config, {"messages": [*inputs["messages"], AIMessage(reply)]}, as_node="other")
            except Exception:
                log.exception("Could not save the greeting")

    @app.post("/api/chat")
    async def chat(body: ChatIn, request: Request):
        """Streams one JSON object per line: status, text (so far), then done or error."""
        inputs, config = await prepare(body, request.app.state.services)
        queue: asyncio.Queue = asyncio.Queue()
        graph = request.app.state.graph
        reply = None if inputs["attachments"] else small_talk(body.message, settings.office_user)
        if reply:  # answer first, save to the chat history afterwards
            queue.put_nowait({"type": "done", "reply": reply, "sources": [], "draft": None, "files": []})
            work = save_turn(graph, inputs, config, reply)
        else:
            work = run_graph(graph, inputs, config, queue.put_nowait)
        task = asyncio.create_task(work)
        running.add(task)
        task.add_done_callback(running.discard)

        async def lines():
            while True:
                event = await queue.get()
                yield json.dumps(event) + "\n"
                if event["type"] in ("done", "error"):
                    return

        return StreamingResponse(lines(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/sessions/{session_id}/messages")
    async def messages(session_id: str, request: Request):
        snapshot = await request.app.state.graph.aget_state(
            {"configurable": {"thread_id": session_id}})
        services = request.app.state.services
        return [{"role": m.type, "text": redact(m.content),
                 "files": await services.files(m.additional_kwargs.get("files", [])),
                 "draft_id": m.additional_kwargs.get("draft_id"),
                 "draft_ids": m.additional_kwargs.get("draft_ids", [])}
                for m in snapshot.values.get("messages", [])]

    @app.get("/api/jobs")
    async def jobs(request: Request):
        return await request.app.state.services.list_jobs()

    @app.get("/api/actions")
    async def actions(request: Request):
        return await request.app.state.services.pending_actions()

    @app.get("/api/entries")
    async def entries(request: Request):
        return await request.app.state.services.entries()

    @app.post("/api/entries/{entry_id}/reprocess")
    async def reprocess(entry_id: uuid.UUID, request: Request, body: ReprocessIn | None = None):
        choices = {body.ambiguous_name: body.supplier} if body else None
        try:
            return await request.app.state.services.process_entry(str(entry_id), choices)
        except Exception:
            log.exception("Reprocess failed")
            raise HTTPException(502, "Could not process this entry. Check the server log.")

    @app.get("/api/approvals")
    async def approvals(request: Request):
        return await request.app.state.services.list_drafts()

    @app.post("/api/approvals/{draft_id}")
    async def decide(draft_id: uuid.UUID, body: DecisionIn, request: Request):
        try:
            return await request.app.state.services.decide_draft(
                str(draft_id), body.approve, body.content_hash)
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(409, str(exc))

    @app.post("/api/approvals/{draft_id}/revise")
    async def revise(draft_id: uuid.UUID, body: ReviseIn, request: Request):
        try:
            return await request.app.state.services.revise_draft(str(draft_id), body.subject, body.body)
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        except Exception:
            log.exception("Revise failed")
            raise HTTPException(502, "Couldn't rewrite that just now. Please try again.")

    @app.put("/api/approvals/{draft_id}/attachments")
    async def attachments(draft_id: uuid.UUID, body: AttachmentsIn, request: Request):
        try:
            return await request.app.state.services.set_attachments(
                str(draft_id), [str(i) for i in body.attachment_ids])
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(409, str(exc))

    @app.get("/api/files/{file_id}")
    async def download(file_id: uuid.UUID, request: Request):
        async with request.app.state.services.sessions() as session:
            row = await session.get(db.Resource, file_id)
        if row is None or not Path(row.file_url).is_file():
            raise HTTPException(404, "File not found")
        return FileResponse(row.file_url, media_type=row.mime_type, filename=row.file_name,
                            content_disposition_type="inline",
                            headers={"X-Content-Type-Options": "nosniff"})

    @app.post("/api/resources")
    async def upload(file: UploadFile, request: Request):
        name = Path(file.filename or "file").name
        suffix = Path(name).suffix.lower()
        data = await file.read(MAX_UPLOAD + 1)
        if suffix not in ALLOWED_TYPES or len(data) > MAX_UPLOAD:
            raise HTTPException(400, "Only PDF, PNG, JPG or TXT files up to 10 MB")
        folder = settings.storage_dir / "uploads"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{uuid.uuid4().hex}{suffix}"
        path.write_bytes(data)
        async with request.app.state.services.sessions.begin() as session:
            row = db.Resource(file_name=name, file_url=str(path),
                              mime_type=ALLOWED_TYPES[suffix])
            session.add(row)
        return {"id": str(row.id), "file_name": name, "name": name, "type": row.mime_type}

    # The UI, on the same address as the API. Mounted last so /api/* routes win.
    app.mount("/", StaticFiles(directory=BACKEND_DIR.parent / "frontend", html=True), name="ui")
    return app


app = create_app()
