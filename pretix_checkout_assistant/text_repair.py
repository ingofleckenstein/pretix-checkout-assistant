"""Repair text that was UTF-8 encoded twice (e.g. "WÃ¤hle" instead of "Wähle")."""
import re

# Typical double-encoding artefacts of German text and punctuation. Plain text
# that happens to contain these sequences is practically non-existent.
_MARKERS = re.compile('Ã[\u0080-¿]|Â[\u0080-¿]|â\u0080[\u0080-¿]|â€|Ã¤|Ã¶|Ã¼|ÃŸ|Ã„|Ã–|Ãœ')


def repair_text(value: str) -> str:
    if not isinstance(value, str) or not _MARKERS.search(value):
        return value
    try:
        fixed = value.encode('cp1252').decode('utf-8')
    except (UnicodeEncodeError, UnicodeDecodeError):
        try:
            fixed = value.encode('latin-1').decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            return value
    return fixed


def repair_mojibake(value):
    """Recursively repair strings in dicts/lists; other values are unchanged."""
    if isinstance(value, str):
        return repair_text(value)
    if isinstance(value, list):
        return [repair_mojibake(v) for v in value]
    if isinstance(value, dict):
        return {k: repair_mojibake(v) for k, v in value.items()}
    return value
