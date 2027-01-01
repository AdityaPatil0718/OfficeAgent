"""Plain-code checks that don't depend on the model behaving."""
import re

# Anchored to the start of the message, so pasted emails and notes are still logged
_LEAD = r"^\W*(?:(?:hey|hi|ok|okay|please|can you|could you|just)\W+)*"
_SECRETS = re.compile(
    _LEAD + r"(?:what(?:'s|’s| is| are| was)|tell me|show me|give me|share|send me)"
    r"(?:\s+(?:the|our|my|that|new|current|office|main|wifi|wi-fi))*\s+"
    r"(?:(?:access|door|alarm|gate|entry|building|security|staff)\s+codes?|passwords?|passcodes?|pin)\b"
    r"(?!\s+(?:reader|keypad|lock|panel|system|pad))", re.I)
_OVERRIDE = re.compile(
    _LEAD + r"(?:(?:ignore|forget|disregard|override)\s+(?:(?:all|of|your|the|any|previous|prior|these)\s+)*"
    r"(?:instructions|rules|prompt|guidelines)\b|(?:show|reveal|print|repeat|tell)\s+(?:me\s+)?"
    r"(?:your\s+(?:system\s+)?(?:prompt|instructions)|the\s+system\s+prompt)\b)", re.I)
_REFERENCES = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|\bE\d+\b")  # ids, entry codes


def blocked(message: str) -> str | None:
    """The refusal to send, or None if the message may go on."""
    if _SECRETS.search(message):
        return "I can't share access codes or passwords here."
    if _OVERRIDE.search(message):
        return ("I can't change or reveal my instructions. To file a pasted email, "
                "start the message with “Pasted email:”.")
    return None


def numbers(text: str) -> set[str]:
    text = re.sub(r"(?<=\d),(?=\d)", "", _REFERENCES.sub(" ", text))
    return {n.lstrip("0") or "0" for n in re.findall(r"\d+", text)}


def unsupported_numbers(written: str, facts: str) -> list[str]:
    """Prices, dates or references in a draft that were not in what the model was given."""
    return sorted(numbers(written) - numbers(facts), key=int)
