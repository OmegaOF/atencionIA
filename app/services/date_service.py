import logging
from datetime import datetime
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)


def normalize_timestamp(value: str | int | float | None, timezone: str) -> str:
    """Return an aware ISO timestamp in the configured local timezone."""
    zone = ZoneInfo(timezone)
    if value is None or value == "":
        return datetime.now(zone).isoformat(timespec="seconds")
    try:
        if isinstance(value, (int, float)) or (
            isinstance(value, str) and value.strip().replace(".", "", 1).isdigit()
        ):
            return datetime.fromtimestamp(float(value), zone).isoformat(timespec="seconds")
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=zone)
        return parsed.astimezone(zone).isoformat(timespec="seconds")
    except (ValueError, TypeError, OverflowError, OSError):
        logger.warning("Timestamp inválido; se usará la hora actual")
        return datetime.now(zone).isoformat(timespec="seconds")
