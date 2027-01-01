"""Load existing entries in date order.

Usage (from backend/):  python -m scripts.import_log ../data/log.json
File: [{"code": "E1", "date": "2027-01-12T09:00:00+05:30", "text": "...", "author": "Meera"}]
"""
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app import database as db
from app.config import get_settings
from app.loop import run
from app.providers import Providers
from app.services import Services


async def main(path: str):
    settings = get_settings()
    engine, sessions = db.make_sessionmaker(settings.sqlalchemy_url)
    await db.init_db(engine)
    services = Services(sessions, Providers(settings), settings)
    with open(path, encoding="utf-8") as f:
        items = json.load(f)
    for item in items:
        when = datetime.fromisoformat(item["date"])
        if when.tzinfo is None:
            when = when.replace(tzinfo=ZoneInfo(settings.office_timezone))
        item["when"] = when
    for item in sorted(items, key=lambda i: i["when"]):
        async with sessions() as session:
            if await session.scalar(select(db.LogEntry.id).where(
                    db.LogEntry.entry_code == item["code"])):
                print(item["code"], "already imported")
                continue
        entry_id = await services.add_entry(item["text"], item["when"], item["code"],
                                            item.get("author"))
        result = await services.process_entry(entry_id)
        print(item["code"], result["status"], result.get("options", ""))
    while await services.index_pending():
        pass
    await engine.dispose()


if __name__ == "__main__":
    run(main(sys.argv[1]))
