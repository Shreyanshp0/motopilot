"""Bounded streaming output capture for subprocess stdout/stderr."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import IO


@dataclass
class BoundedStreamBuffer:
    """Collects bytes from a stream up to max_bytes while draining excess to avoid pipe deadlock."""

    max_bytes: int
    _chunks: list[bytes]
    _total_kept: int = 0
    truncated: bool = False

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max(0, max_bytes)
        self._chunks = []
        self._total_kept = 0
        self.truncated = False

    def append(self, data: bytes) -> None:
        if not data:
            return
        remaining = self.max_bytes - self._total_kept
        if remaining > 0:
            slice_bytes = data[:remaining]
            self._chunks.append(slice_bytes)
            self._total_kept += len(slice_bytes)
            if len(data) > remaining:
                self.truncated = True
        else:
            self.truncated = True

    def text(self) -> str:
        raw = b"".join(self._chunks).decode("utf-8", errors="replace")
        if self.truncated:
            return raw + "\n...[truncated]"
        return raw


def start_stream_reader(
    stream: IO[bytes] | None, max_bytes: int
) -> tuple[BoundedStreamBuffer, threading.Thread | None]:
    """Start a daemon thread that reads stream in 4 KiB chunks into a BoundedStreamBuffer."""
    buf = BoundedStreamBuffer(max_bytes=max_bytes)
    if stream is None:
        return buf, None

    def _reader() -> None:
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                buf.append(chunk)
        except OSError:
            pass
        finally:
            try:
                stream.close()
            except OSError:
                pass

    thread = threading.Thread(target=_reader, daemon=True)
    thread.start()
    return buf, thread
