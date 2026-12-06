from datetime import datetime, timedelta, timezone

import pytest

from payment_pipeline.ingestion.extraction_window import (
    DEFAULT_OVERLAP,
    calculate_updated_since,
)


def make_checkpoint(last_updated_at):
    return {
        "account_id": "acct_1",
        "last_updated_at": last_updated_at,
        "last_event_id": "evt_1" if last_updated_at else None,
        "updated_at": datetime(2025, 1, 1, tzinfo=timezone.utc),
    }


def test_no_checkpoint_means_initial_load():
    assert calculate_updated_since(None) is None


def test_checkpoint_that_never_advanced_means_initial_load():
    assert calculate_updated_since(make_checkpoint(None)) is None


def test_existing_checkpoint_subtracts_default_overlap():
    checkpoint = make_checkpoint(
        datetime(2025, 1, 10, 12, 0, 0, tzinfo=timezone.utc)
    )

    assert DEFAULT_OVERLAP == timedelta(hours=24)
    assert calculate_updated_since(checkpoint) == datetime(
        2025, 1, 9, 12, 0, 0, tzinfo=timezone.utc
    )


def test_result_is_converted_to_utc():
    plus_two = timezone(timedelta(hours=2))
    checkpoint = make_checkpoint(
        datetime(2025, 1, 10, 14, 0, 0, tzinfo=plus_two)  # 12:00 UTC
    )

    result = calculate_updated_since(checkpoint)

    assert result == datetime(2025, 1, 9, 12, 0, 0, tzinfo=timezone.utc)
    assert result.utcoffset() == timedelta(0)


def test_microseconds_are_floored_so_boundary_only_moves_earlier():
    checkpoint = make_checkpoint(
        datetime(2025, 1, 10, 12, 0, 0, 999_999, tzinfo=timezone.utc)
    )

    result = calculate_updated_since(checkpoint)

    assert result == datetime(2025, 1, 9, 12, 0, 0, tzinfo=timezone.utc)


def test_custom_overlap_is_used():
    checkpoint = make_checkpoint(
        datetime(2025, 1, 10, 12, 0, 0, tzinfo=timezone.utc)
    )

    result = calculate_updated_since(checkpoint, overlap=timedelta(hours=1))

    assert result == datetime(2025, 1, 10, 11, 0, 0, tzinfo=timezone.utc)


def test_negative_overlap_is_rejected():
    with pytest.raises(ValueError, match="negative"):
        calculate_updated_since(None, overlap=timedelta(hours=-1))


def test_naive_checkpoint_timestamp_is_rejected():
    checkpoint = make_checkpoint(datetime(2025, 1, 10, 12, 0, 0))

    with pytest.raises(ValueError, match="timezone-aware"):
        calculate_updated_since(checkpoint)