"""Durable local registry-write intent and bounded interruption handling."""
from __future__ import annotations

import json
import os
import signal
import tempfile
from contextlib import contextmanager
from pathlib import Path


class JournalFailure(RuntimeError):
    """No further registry mutation is safe after a failed checkpoint."""


class PromotionInterrupted(RuntimeError):
    """TERM/INT is an ordinary failed promotion, with uncertain writes recorded."""


def atomic_json(path: Path, document: dict) -> None:
    """Replace a same-directory JSON file and persist both bytes and rename."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".journal-", delete=False) as output:
            temporary = Path(output.name)
            json.dump(document, output, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
        descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Journal:
    def __init__(self, path: Path, writer=atomic_json):
        self.path, self.writer, self.blocked = path, writer, False

    def checkpoint(self, report: dict, event: str, **details) -> None:
        if self.blocked:
            raise JournalFailure("Registry writes disabled after checkpoint failure")
        report.setdefault("checkpoints", []).append({"sequence": len(report.get("checkpoints", [])) + 1,
                                                      "event": event, **details})
        try:
            self.writer(self.path, report)
        except (OSError, ValueError, TypeError) as error:
            self.blocked = True
            raise JournalFailure("Recovery checkpoint could not be persisted") from error


@contextmanager
def termination_signals():
    def interrupt(number, frame):
        raise PromotionInterrupted("Promotion interrupted by " + signal.Signals(number).name)

    previous = {number: signal.signal(number, interrupt) for number in (signal.SIGTERM, signal.SIGINT)}
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
