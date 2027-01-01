"""FastMCP tools. There is intentionally NO approve or send tool: only a human can approve."""
from fastmcp import FastMCP

from .services import Services


def build_mcp(services: Services) -> FastMCP:
    mcp = FastMCP("office-repairs")

    @mcp.tool
    async def ingest_log_entry(text: str, resource_ids: list[str] | None = None) -> dict:
        """Save a new log entry, extract facts and update jobs."""
        entry_id = await services.add_entry(text, resource_ids=resource_ids)
        try:
            return await services.process_entry(entry_id)
        except Exception as exc:  # the raw entry is already committed
            return {"status": "saved_not_processed", "entry_id": entry_id,
                    "error": type(exc).__name__}

    @mcp.tool
    async def resolve_entry_supplier(entry_id: str, ambiguous_name: str, supplier: str) -> dict:
        """Finish processing an entry after the user says which supplier was meant."""
        return await services.process_entry(entry_id, {ambiguous_name: supplier})

    @mcp.tool
    async def search_log(query: str) -> dict:
        """Hybrid search plus rerank over historical entries."""
        return {"entries": await services.search_log(query)}

    @mcp.tool
    async def get_job_status(query: str | None = None, job_ids: list[str] | None = None) -> dict:
        """Authoritative current job state from PostgreSQL."""
        return {"jobs": await services.list_jobs(query, job_ids=job_ids)}

    @mcp.tool
    async def get_pending_actions(owner: str | None = None, this_week: bool = False) -> dict:
        """Outstanding actions. owner is 'me' or 'supplier'."""
        return {"actions": await services.pending_actions(owner, this_week)}

    @mcp.tool
    async def get_supplier_history(supplier: str) -> dict:
        """Jobs and entries for one supplier."""
        return await services.supplier_history(supplier)

    @mcp.tool
    async def get_messages(supplier: str | None = None, sent_only: bool = False) -> dict:
        """Drafts and sent messages, newest first. Read only."""
        messages = await services.list_drafts()
        if supplier:
            messages = [m for m in messages if supplier.lower() in m["to"].lower()]
        if sent_only:
            messages = [m for m in messages if m["status"] == "simulated_sent"]
        return {"messages": messages}

    @mcp.tool
    async def draft_supplier_message(supplier: str, instructions: str,
                                     job_query: str | None = None,
                                     job_ids: list[str] | None = None,
                                     attachment_ids: list[str] | None = None,
                                     exact: bool = False) -> dict:
        """Create a draft that waits for human approval."""
        return await services.create_draft(supplier, instructions, job_query, job_ids,
                                           attachment_ids, exact)

    return mcp


if __name__ == "__main__":  # run as a standalone stdio MCP server
    from .config import get_settings
    from .database import make_sessionmaker
    from .loop import run
    from .providers import Providers

    settings = get_settings()
    _, sessions = make_sessionmaker(settings.sqlalchemy_url)
    run(build_mcp(Services(sessions, Providers(settings), settings)).run_async())
