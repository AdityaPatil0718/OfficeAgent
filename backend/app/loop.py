"""psycopg's async mode needs a selector event loop; Windows defaults to the Proactor loop."""
import asyncio
import sys


def run(coro):
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    return asyncio.run(coro, loop_factory=factory)
