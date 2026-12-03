import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server import sync
from server.sync import matches_for_insert, page_reached_before_watermark, parse_match_time

WATERMARK = datetime(2026, 10, 15, 6, 0, tzinfo=timezone.utc)


def test_parse_match_time():
    dt = parse_match_time("2026-10-15T06:00:00.000Z")
    assert dt == WATERMARK


def test_inserts_from_watermark_inclusive():
    scraped = [
        {"id": "new", "date": "2026-10-15T07:00:00.000Z"},
        {"id": "same", "date": "2026-10-15T06:00:00.000Z"},
        {"id": "old", "date": "2026-10-15T05:00:00.000Z"},
    ]
    got = [m["id"] for m in matches_for_insert(scraped, WATERMARK)]
    assert got == ["new", "same"]


def test_empty_db_takes_all_valid():
    scraped = [
        {"id": "a", "date": "2026-10-15T07:00:00.000Z"},
        {"id": "b", "date": None},
    ]
    got = [m["id"] for m in matches_for_insert(scraped, None)]
    assert got == ["a"]


def test_stop_when_page_is_fully_older():
    page = [
        {"id": "1", "date": "2026-10-15T05:50:00.000Z"},
        {"id": "2", "date": "2026-10-15T05:40:00.000Z"},
    ]
    assert page_reached_before_watermark(page, WATERMARK) is True


def test_keep_going_if_page_still_overlaps_watermark():
    page = [
        {"id": "1", "date": "2026-10-15T06:10:00.000Z"},
        {"id": "2", "date": "2026-10-15T05:50:00.000Z"},
    ]
    assert page_reached_before_watermark(page, WATERMARK) is False


def test_no_stop_without_watermark():
    page = [{"id": "1", "date": "2020-01-01T00:00:00.000Z"}]
    assert page_reached_before_watermark(page, None) is False


def test_sync_keeps_the_lock_on_the_writing_connection():
    connection = MagicMock()
    context = MagicMock()
    context.__enter__.return_value = connection
    fetched = [{"id": "new", "date": "2026-10-15T07:00:00.000Z"}]
    with (
        patch.object(sync.db, "connect", return_value=context),
        patch.object(sync.db, "acquire_match_sync_lock", return_value=True) as acquire,
        patch.object(sync.db, "read_latest_played_at", return_value=WATERMARK),
        patch.object(sync, "scrape_since", return_value=fetched) as scrape,
        patch.object(sync.db, "save_match_sync", return_value=(1, 0)) as save,
        patch.object(sync.db, "match_count", return_value=12),
        patch.object(sync.db, "read_sync_time", return_value="2026-10-15T07:10:00.000Z"),
    ):
        result = sync.run_match_sync()
    acquire.assert_called_once_with(connection)
    scrape.assert_called_once_with(WATERMARK, max_pages=80)
    save.assert_called_once_with(connection, fetched, parse_match_time)
    context.__exit__.assert_called_once()
    assert result["inserted"] == 1
    assert result["total"] == 12
    assert result["last_synced_at"] == "2026-10-15T07:10:00.000Z"


def test_busy_and_failed_syncs_close_the_connection_without_writing():
    context = MagicMock()
    with (
        patch.object(sync.db, "connect", return_value=context),
        patch.object(sync.db, "acquire_match_sync_lock", side_effect=[False, True]),
        patch.object(sync.db, "read_latest_played_at", return_value=WATERMARK),
        patch.object(sync.db, "save_match_sync") as save,
        patch.object(sync, "scrape_since", side_effect=sync.IncompleteSyncError("source down")) as scrape,
    ):
        for expected in (sync.SyncInProgressError, sync.IncompleteSyncError):
            try:
                sync.run_match_sync()
            except expected:
                pass
            else:
                raise AssertionError(f"expected {expected.__name__}")
    assert context.__exit__.call_count == 2
    scrape.assert_called_once()
    save.assert_not_called()


if __name__ == "__main__":
    test_parse_match_time()
    test_inserts_from_watermark_inclusive()
    test_empty_db_takes_all_valid()
    test_stop_when_page_is_fully_older()
    test_keep_going_if_page_still_overlaps_watermark()
    test_no_stop_without_watermark()
    test_sync_keeps_the_lock_on_the_writing_connection()
    test_busy_and_failed_syncs_close_the_connection_without_writing()
    print("ok")
