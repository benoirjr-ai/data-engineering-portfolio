from datetime import datetime, timedelta, timezone

DEFAULT_OVERLAP = timedelta(hours=24)


def calculate_updated_since(
        checkpoint: dict[str, object] | None,
        overlap: timedelta = DEFAULT_OVERLAP,
) -> datetime | None:
    if overlap < timedelta(0):
        raise ValueError("overlap must not be negative.")

    if checkpoint is None:
        return None

    last_updated_at = checkpoint.get("last_updated_at")

    if last_updated_at is None:
        return None

    if (
        last_updated_at.tzinfo is None
        or last_updated_at.utcoffset() is None
    ):
        raise ValueError("Checkpoint last_updated_at must be timezone-aware.")

    start = last_updated_at.astimezone(timezone.utc) - overlap

    return start.replace(microsecond=0)