"""Read a leading date such as 'Tue 12 Jan' or '12 January 2027' from a log entry."""
import re
from datetime import date

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_LEADING = re.compile(
    r"^\s*(?:E\d+\s+)?(?:(?P<day>mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+)?(?P<dom>\d{1,2})(?:st|nd|rd|th)?\s+"
    r"(?P<month>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?:,?\s+(?P<year>20\d\d))?\b", re.I)


def leading_date(text: str, today: date) -> date | None:
    match = _LEADING.match(text)
    if not match:
        return None
    month, dom = MONTHS.index(match["month"].lower()) + 1, int(match["dom"])
    years = [int(match["year"])] if match["year"] else [today.year, today.year - 1, today.year + 1]
    options = []
    for year in years:
        try:
            options.append(date(year, month, dom))
        except ValueError:
            pass
    if match["day"]:  # the weekday tells us which year was meant
        options = [d for d in options if d.strftime("%a").lower() == match["day"].lower()] or options
    return options[0] if options else None
