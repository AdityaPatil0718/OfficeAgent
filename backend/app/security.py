"""Redaction of secrets before text reaches the LLM, Pinecone, LangSmith or the UI."""
import re

_SECRET = re.compile(
    r"(?i)\b((?:(?:staff|access|door|alarm|gate|entry|building|security)\s+)*"
    r"(?:codes?|pin|password|passcode))\b"
    r"(\s*(?:is|are|was|:|=|-)?\s*)"
    r"((?:[A-Z0-9#*-]*\d[A-Z0-9#*-]*)(?:\s*(?:,|and|/)\s*[A-Z0-9#*-]*\d[A-Z0-9#*-]*)*)"
)


def redact(text: str) -> str:
    return _SECRET.sub(lambda m: f"{m[1]}{m[2]}[REDACTED]", text or "")


def configure_tracing() -> None:
    """Make LangSmith mask access codes and email addresses in traces."""
    import os

    if os.getenv("LANGSMITH_TRACING", "").lower() != "true" or not os.getenv("LANGSMITH_API_KEY"):
        os.environ["LANGSMITH_TRACING"] = "false"
        return
    import langsmith
    from langsmith.anonymizer import create_anonymizer

    anonymizer = create_anonymizer(
        lambda value, _path: re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[EMAIL]", redact(value))
    )
    langsmith.configure(client=langsmith.Client(anonymizer=anonymizer))
