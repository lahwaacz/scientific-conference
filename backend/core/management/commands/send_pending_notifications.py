import signal
import time

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.notifications.delivery import DrainSummary, drain_due, preview_due


def _stop_on_sigterm(signum, frame):
    raise KeyboardInterrupt


class Command(BaseCommand):
    help = "Deliver due notification e-mails from the outbox."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=500)
        parser.add_argument("--max-seconds", type=int, default=50)
        parser.add_argument("--loop", action="store_true")
        parser.add_argument("--interval", type=int, default=60)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        limit = options["limit"]
        max_seconds = options["max_seconds"]
        interval = options["interval"]
        if limit < 1:
            raise CommandError("--limit must be a positive integer")
        if max_seconds < 1:
            raise CommandError("--max-seconds must be a positive integer")
        if interval < 1:
            raise CommandError("--interval must be a positive integer")

        if options["dry_run"]:
            if options["loop"]:
                raise CommandError("--dry-run cannot be combined with --loop")
            due, expired = preview_due(limit=limit, now=timezone.now())
            self.stdout.write(
                f"Would deliver {due} notification(s); {expired} expired "
                "lease(s) would be reclaimed."
            )
            return

        if not options["loop"]:
            self._report(drain_due(limit=limit, max_seconds=max_seconds))
            return

        self._run_loop(limit=limit, max_seconds=max_seconds, interval=interval)

    def _report(self, summary: DrainSummary) -> None:
        output = (
            f"Delivered {summary.sent}, retrying {summary.retrying}, "
            f"failed {summary.failed}, skipped {summary.skipped}, "
            f"lost lease {summary.lost_lease}, reclaimed {summary.reclaimed} "
            f"of {summary.due} due notification(s)."
        )
        if summary.stopped_early:
            output += " (stopped at the time limit)"
        self.stdout.write(output)

    def _run_loop(self, *, limit: int, max_seconds: int, interval: int) -> None:
        previous_handler = signal.getsignal(signal.SIGTERM)
        try:
            signal.signal(signal.SIGTERM, _stop_on_sigterm)
            self.stdout.write(
                f"Draining notifications every {interval}s; stop with SIGTERM "
                "or Ctrl-C."
            )
            while True:
                summary = drain_due(limit=limit, max_seconds=max_seconds)
                if summary.due or summary.reclaimed or summary.lost_lease:
                    self._report(summary)
                time.sleep(interval)
        except KeyboardInterrupt:
            self.stdout.write("Stopped the notification drain.")
        finally:
            signal.signal(signal.SIGTERM, previous_handler)
