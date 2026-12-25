"""
Send maintenance, QA and contract reminders (B13). Rules: app/services/reminder_service.py.

Run from the backend/ directory, with the API's own settings (the restricted role is enough: it only
reads and inserts notifications and audit rows):

    cd backend
    python -m scripts.run_reminders            # once (e.g. from cron, daily)
    python -m scripts.run_reminders --dry-run  # count what is due, send nothing

The compose `reminders` service runs it every REMINDER_INTERVAL_MINUTES. Running it more often than
needed is harmless: each reminder is sent once per user.

Exit codes: 0 = done, 1 = failed (the error is logged; nothing of that run is kept).
"""
import argparse
import logging
import sys

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.logging_config import setup_logging
from app.services.reminder_service import ReminderService

logger = logging.getLogger("imedora.reminders")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Send maintenance and QA due / overdue reminders.")
    parser.add_argument("--days-ahead", type=int, default=None,
                        help="announce work due within this many days (default: REMINDER_DAYS_AHEAD)")
    parser.add_argument("--dry-run", action="store_true", help="count what is due; send nothing")
    args = parser.parse_args(argv)
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    days = settings.reminder_days_ahead if args.days_ahead is None else args.days_ahead
    if not 0 <= days <= 90:
        parser.error("--days-ahead must be between 0 and 90")
    try:
        with get_session_factory()() as db:
            r = ReminderService(db).run(days, dry_run=args.dry_run)
    except Exception as exc:  # logged without parameters (hide_parameters) and without the message text
        logger.error("Reminders failed: %s", type(exc).__name__)
        return 1
    print(f"{r.today}: {r.maintenance_items} maintenance and {r.qa_items} QA items due, {r.contract_items} contracts ending; "
          f"{r.notifications} notifications sent{' (dry run)' if args.dry_run else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
