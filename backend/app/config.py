from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_DIR / ".env")  # LangSmith reads its settings from os.environ


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    gemini_api_key: str = ""
    model: str = "gemini-3.5-flash-lite"
    embedding: str = "gemini-embedding-001"
    embedding_dimension: int = 768

    pinecone_api_key: str = ""
    pinecone_index_name: str = "office-repairs-agent"
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    rerank_model: str = "bge-reranker-v2-m3"
    sparse_model: str = "pinecone-sparse-english-v0"

    database_url: str = "postgresql://postgres:postgres@localhost:5432/office_agent"

    app_api_token: str = ""  # if set, the API requires it in the X-API-Token header
    office_timezone: str = "Asia/Kolkata"
    today_override: date | None = None
    office_user: str = "Meera"
    storage_dir: Path = BACKEND_DIR.parent / "data"

    @field_validator("today_override", mode="before")
    @classmethod
    def blank_is_none(cls, v):
        return v or None

    @field_validator("database_url", mode="before")
    @classmethod
    def blank_database_url(cls, v):
        return v or "postgresql://postgres:postgres@localhost:5432/office_agent"

    @field_validator("pinecone_index_name")
    @classmethod
    def lowercase_index(cls, v):
        return v.lower().replace("_", "-")  # Pinecone rejects uppercase names

    @property
    def sqlalchemy_url(self) -> str:
        return "postgresql+psycopg://" + self.database_url.split("://", 1)[1]

    @property
    def psycopg_url(self) -> str:
        return "postgresql://" + self.database_url.split("://", 1)[1]

    def today(self) -> date:
        return self.today_override or datetime.now(ZoneInfo(self.office_timezone)).date()


@lru_cache
def get_settings() -> Settings:
    return Settings()
