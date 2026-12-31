import asyncio
import logging
import time
from datetime import datetime
from database import get_setting
from market_data import update_all_positions_quotes
import quiet

logger = logging.getLogger(__name__)

SYNC_INTERVALS = {"15m": 15 * 60, "1h": 3600, "4h": 4 * 3600}   # sync_mode -> seconds, anything else: manual

async def background_sync_worker():
    """Refreshes the quotes in the interval the user chose (default: manual). Looks at the setting every minute, so a new
    interval applies at once, and works in a thread, so the server keeps answering meanwhile."""
    logger.info("Background sync worker started.")
    last = time.monotonic()
    while True:
        try:
            await asyncio.sleep(60)
            with quiet.job() as free:
                if not free:
                    continue
                interval = SYNC_INTERVALS.get(get_setting("sync_mode", "manual"))
                if interval is None:
                    last = time.monotonic()
                elif time.monotonic() - last >= interval:
                    last = time.monotonic()
                    logger.info("Executing periodic price update...")
                    await asyncio.to_thread(update_all_positions_quotes, force=True)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in background sync worker: {e}")


def _hm(value, default):
    try:
        h, m = (value or default).split(":")
        return int(h), int(m)
    except ValueError:
        h, m = default.split(":")
        return int(h), int(m)


def next_advisor_run(now=None, last_run=None):
    """When the advisor should run next: once in the morning, then every N hours inside the market window."""
    import advisor
    import notifications
    now = now or datetime.now()
    if not notifications.analysis_needed():
        return None
    weekends = advisor.setting("alerts_weekends") == "true"
    interval = max(0.5, float(advisor.setting("alerts_interval_hours") or 2))
    mh, mm = _hm(advisor.setting("alerts_morning_time"), "08:00")
    sh, sm = _hm(advisor.setting("alerts_window_start"), "09:00")
    eh, em = _hm(advisor.setting("alerts_window_end"), "22:00")

    from datetime import timedelta
    day = now.replace(second=0, microsecond=0)
    for _ in range(8):
        if weekends or day.weekday() < 5:
            morning = day.replace(hour=mh, minute=mm)
            start, end = day.replace(hour=sh, minute=sm), day.replace(hour=eh, minute=em)
            slots = [morning]
            t = start
            while t <= end:
                slots.append(t)
                t += timedelta(hours=interval)
            for s in sorted(slots):
                if s > (last_run or now - timedelta(seconds=1)) and s >= now - timedelta(minutes=30):
                    return s
        day = (day + timedelta(days=1)).replace(hour=0, minute=0)
    return None


async def advisor_worker():
    """Runs the advisor on schedule and keeps the backtest fresh (weekly)."""
    import advisor
    import backtest
    logger.info("Advisor worker started.")
    await asyncio.sleep(20)
    last_run = None
    try:
        import json
        ts = json.loads(get_setting("advisor_last_run", "") or "{}").get("time")
        last_run = datetime.fromisoformat(ts) if ts else None
    except Exception:
        last_run = None
    while True:
        try:
            with quiet.job() as free:
                if free and backtest.is_stale() and not backtest.STATE["running"]:
                    logger.info("Backtest is stale – recomputing in background.")
                    await asyncio.to_thread(backtest.run_backtest)
                nxt = next_advisor_run(last_run=last_run) if free else None
                if nxt and datetime.now() >= nxt:
                    await asyncio.to_thread(advisor.run, "scheduled")
                    last_run = datetime.now()
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in advisor worker: {e}")
            await asyncio.sleep(120)


async def alert_rules_worker():
    """Checks the user's/AI's own alert rules every 5 minutes."""
    import alert_rules
    await asyncio.sleep(30)
    while True:
        try:
            with quiet.job() as free:
                if free:
                    await asyncio.to_thread(alert_rules.evaluate)
            await asyncio.sleep(300 if free else 5)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in alert rules worker: {e}")
            await asyncio.sleep(300)
