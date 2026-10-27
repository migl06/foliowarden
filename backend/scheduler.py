import asyncio
import logging
from datetime import datetime
from database import get_setting
from market_data import update_all_positions_quotes

logger = logging.getLogger(__name__)

async def background_sync_worker():
    """Background loop that respects the user's sync mode preference (default: manual)"""
    logger.info("Background sync worker started.")
    while True:
        try:
            mode = get_setting("sync_mode", "manual")
            
            if mode == "15m":
                await asyncio.sleep(15 * 60)
                logger.info("Executing 15m periodic price update...")
                update_all_positions_quotes(force=True)
            elif mode == "1h":
                await asyncio.sleep(60 * 60)
                logger.info("Executing 1h periodic price update...")
                update_all_positions_quotes(force=True)
            elif mode == "4h":
                await asyncio.sleep(4 * 60 * 60)
                logger.info("Executing 4h periodic price update...")
                update_all_positions_quotes(force=True)
            else:
                # Manual mode: sleep for 60 seconds and recheck mode setting
                await asyncio.sleep(60)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in background sync worker: {e}")
            await asyncio.sleep(60)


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
    now = now or datetime.now()
    if advisor.setting("alerts_enabled") != "true":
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
            if backtest.is_stale() and not backtest.STATE["running"]:
                logger.info("Backtest is stale – recomputing in background.")
                await asyncio.to_thread(backtest.run_backtest)
            nxt = next_advisor_run(last_run=last_run)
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
            await asyncio.to_thread(alert_rules.evaluate)
            await asyncio.sleep(300)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in alert rules worker: {e}")
            await asyncio.sleep(300)
