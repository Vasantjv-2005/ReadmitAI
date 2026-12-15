import asyncio
import logging

from app.core.config import settings
from app.services.care_gap_service import run_care_gap_detection

logger = logging.getLogger(__name__)


async def care_gap_monitor_loop() -> None:
    """
    Single-instance background scheduler that periodically runs CareGap AI
    overdue-task and gap detection without blocking HTTP request handlers.
    """
    interval = max(30, int(settings.care_gap_scheduler_interval_seconds))
    while True:
        try:
            await asyncio.to_thread(run_care_gap_detection, "system_scheduler", None)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("CareGap scheduler iteration failed: %s", exc)
        await asyncio.sleep(interval)
