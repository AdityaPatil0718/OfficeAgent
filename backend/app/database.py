import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, TypeDecorator, event, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .config import get_settings

JSONType = JSON().with_variant(JSONB(), "postgresql")


class AwareDateTime(TypeDecorator):
    """SQLite forgets time zones: store UTC there, and always hand back an aware value."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and dialect.name == "sqlite" and value.tzinfo:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            office = ZoneInfo(get_settings().office_timezone)
            return value.replace(tzinfo=timezone.utc).astimezone(office)
        return value


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSONType, datetime: AwareDateTime}


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def now() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200), unique=True)
    contact_email: Mapped[str | None]
    contact_name: Mapped[str | None]
    created_at: Mapped[datetime] = now()


class Resource(Base):
    __tablename__ = "resources"
    id: Mapped[uuid.UUID] = pk()
    file_name: Mapped[str]
    file_url: Mapped[str]
    mime_type: Mapped[str]
    uploaded_at: Mapped[datetime] = now()
    entry_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("log_entries.id", use_alter=True, name="fk_resources_entry"), index=True)


class LogEntry(Base):
    """What was written. raw_text is never updated after insert."""
    __tablename__ = "log_entries"
    id: Mapped[uuid.UUID] = pk()
    entry_code: Mapped[str] = mapped_column(String(20), unique=True)
    entry_date: Mapped[datetime]
    raw_text: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str]
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", use_alter=True, name="fk_log_entries_job"))
    extracted_data: Mapped[dict | None]
    processing_status: Mapped[str] = mapped_column(default="unprocessed")
    indexed: Mapped[bool] = mapped_column(default=False)  # copied to Pinecone yet?
    index_attempts: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = now()


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[uuid.UUID] = pk()
    title: Mapped[str]
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("suppliers.id"))
    status: Mapped[str] = mapped_column(default="open")
    due_date: Mapped[date | None]
    scheduled_date: Mapped[date | None]
    access_time: Mapped[str | None]
    reason: Mapped[str | None]
    current_version: Mapped[int] = mapped_column(default=1)
    last_entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("log_entries.id"))
    last_entry_date: Mapped[datetime]
    __mapper_args__ = {"version_id_col": current_version}  # optimistic locking


class JobHistory(Base):
    __tablename__ = "job_history"
    id: Mapped[uuid.UUID] = pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("log_entries.id"), index=True)
    previous_state: Mapped[dict | None]
    new_state: Mapped[dict]
    applied: Mapped[bool]  # False when an older entry arrived after a newer one
    created_at: Mapped[datetime] = now()


class JobAction(Base):
    __tablename__ = "job_actions"
    id: Mapped[uuid.UUID] = pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    owner: Mapped[str]  # "me" or "supplier"
    action: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(default="pending")
    due_date: Mapped[date | None]
    source_entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("log_entries.id"))
    closed_by_entry_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("log_entries.id"))


class MessageApproval(Base):
    __tablename__ = "message_approvals"
    id: Mapped[uuid.UUID] = pk()
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("suppliers.id"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id"))
    subject: Mapped[str]
    draft_content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
    attachments: Mapped[list] = mapped_column(JSONType, default=list, server_default="[]")
    created_at: Mapped[datetime] = now()
    approved_at: Mapped[datetime | None]
    sent_at: Mapped[datetime | None]


def make_sessionmaker(url: str):
    if url.startswith("sqlite"):
        Path(url.split(":///", 1)[1]).parent.mkdir(parents=True, exist_ok=True)
        engine = create_async_engine(url, connect_args={"timeout": 30})
        # lets the app keep reading while something is being written
        event.listen(engine.sync_engine, "connect",
                     lambda conn, _: conn.cursor().execute("PRAGMA journal_mode=WAL"))
    else:
        engine = create_async_engine(url, pool_pre_ping=True)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine):
    """Create any missing tables. It does not change tables that already exist."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
