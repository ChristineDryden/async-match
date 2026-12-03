from __future__ import annotations

import json
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from server import db

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from scrape_valhalla import BASE, fetch_rsc, is_basketball, parse_page  # noqa: E402


class IncompleteSyncError(RuntimeError):
    pass


class SyncInProgressError(RuntimeError):
    pass


def parse_match_time(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def matches_for_insert(matches: list[dict], watermark: datetime | None) -> list[dict]:
    out = []
    for match in matches:
        played = parse_match_time(match.get("date"))
        if played is None:
            continue
        if watermark is not None and played < watermark:
            continue
        out.append(match)
    return out


def page_reached_before_watermark(page_matches: list[dict], watermark: datetime | None) -> bool:
    if watermark is None or not page_matches:
        return False
    times = [parse_match_time(m.get("date")) for m in page_matches]
    times = [t for t in times if t is not None]
    if not times:
        return False
    return max(times) < watermark


def complete_basketball(match: dict) -> bool:
    return bool(
        is_basketball(match)
        and match.get("id")
        and parse_match_time(match.get("date"))
        and match.get("home_player")
        and match.get("away_player")
        and match.get("home_team")
        and match.get("away_team")
        and match.get("home_score") is not None
        and match.get("away_score") is not None
    )


def scrape_since(watermark: datetime | None, max_pages: int = 80, log=print) -> list[dict]:
    found: list[dict] = []
    seen: set[str] = set()
    cursor = None
    empty_streak = 0

    for page in range(1, max_pages + 1):
        url = BASE if not cursor else f"{BASE}?r={urllib.parse.quote(cursor, safe='')}"
        try:
            text = fetch_rsc(url)
        except Exception as exc:
            empty_streak += 1
            log(f"page {page} fetch error: {exc}")
            if empty_streak >= 3:
                raise IncompleteSyncError("赛果来源连续请求失败，请稍后再试。") from exc
            time.sleep(1)
            continue

        matches, pageinfo = parse_page(text)
        basketball = [m for m in matches if complete_basketball(m) and m["id"] not in seen]
        for rec in basketball:
            seen.add(rec["id"])
        batch = matches_for_insert(basketball, watermark)
        found.extend(batch)
        oldest = matches[-1]["date"] if matches else None
        log(
            f"page {page} mixed={len(matches)} basketball={len(basketball)} "
            f"insertable={len(batch)} last={oldest}"
        )

        if not matches:
            empty_streak += 1
            log(f"page {page} empty payload, retry streak={empty_streak}")
            if empty_streak >= 4:
                raise IncompleteSyncError("赛果来源连续返回空页，请稍后再试。")
            time.sleep(1.5)
            continue
        empty_streak = 0

        if page_reached_before_watermark(matches, watermark):
            log("reached matches older than DB watermark, stop")
            break
        if not pageinfo or not pageinfo.get("hasNextPage"):
            break
        cursor = pageinfo["endCursor"]
        time.sleep(0.2)

    return found


def run_match_sync() -> dict:
    # MySQL releases the advisory lock when this dedicated connection closes.
    with db.connect() as lock_connection:
        if not db.acquire_match_sync_lock(lock_connection):
            raise SyncInProgressError("已有同步正在进行，请稍后查看。")
        watermark = db.read_latest_played_at(lock_connection)
        scraped = scrape_since(watermark, max_pages=80)
        inserted, skipped = db.save_match_sync(lock_connection, scraped, parse_match_time)
        latest = db.read_latest_played_at(lock_connection)
        return {
            "watermark": watermark.isoformat().replace("+00:00", "Z") if watermark else None,
            "scanned": len(scraped),
            "inserted": inserted,
            "skipped": skipped,
            "latest": latest.isoformat().replace("+00:00", "Z") if latest else None,
            "total": db.match_count(lock_connection),
            "last_synced_at": db.read_sync_time(lock_connection),
        }


def main() -> int:
    db.init_schema()
    try:
        result = run_match_sync()
    except SyncInProgressError as exc:
        print(exc)
        return 0
    except IncompleteSyncError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
