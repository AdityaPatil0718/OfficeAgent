import asyncio
import sys

if sys.platform == "win32":  # see app/loop.py
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
