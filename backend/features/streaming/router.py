from __future__ import annotations

import asyncio
from pathlib import Path
from typing import AsyncIterator

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse


router = APIRouter(prefix="/streaming", tags=["streaming"])


def _sse(data: str, event: str | None = None) -> str:
    """Format a single Server-Sent Event message.

    Parameters
    ----------
    data:
        The payload string.  Multi-line data is split into separate
        ``data:`` lines per the SSE specification.
    event:
        Optional named event type (e.g. ``"chunk"``, ``"done"``).
    """

    lines: list[str] = []
    if event:
        lines.append(f"event: {event}")

    for line in data.splitlines() or [""]:
        lines.append(f"data: {line}")

    return "\n".join(lines) + "\n\n"


@router.get("/notepad")
async def stream_notepad(
    path: str = Query(
        default=str(Path("data/notepad.txt")),
        description="Path to the .txt file to stream. Relative paths are resolved from the backend working directory.",
    ),
    chunk_size: int = Query(default=256, ge=1, le=8192),
    delay_ms: int = Query(default=25, ge=0, le=5000),
) -> StreamingResponse:
    """Stream a ``.txt`` file to the frontend as Server-Sent Events (SSE).

    The generator yields three event types consumed by the frontend client
    (``streaming.ts``):

    * **meta** — file path and total size (sent once at the start).
    * **chunk** — a slice of the file content.
    * **done** — signals that the entire file has been sent.
    """

    file_path = Path(path)
    if not file_path.is_absolute():
        file_path = (Path.cwd() / file_path).resolve()

    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"File not found: {file_path}")

    if file_path.suffix.lower() != ".txt":
        raise HTTPException(
            status_code=400,
            detail=f"Only .txt files are supported, got: {file_path.suffix}",
        )

    async def event_generator() -> AsyncIterator[bytes]:
        """Yield SSE events that progressively stream ``file_path``."""

        file_size = file_path.stat().st_size

        # 1) Meta event with file info
        yield _sse(
            f'{{"path": "{file_path.name}", "size": {file_size}}}',
            event="meta",
        ).encode("utf-8")

        # 2) Stream content in chunks
        with file_path.open("r", encoding="utf-8") as fh:
            while True:
                chunk = fh.read(chunk_size)
                if not chunk:
                    break

                yield _sse(chunk, event="chunk").encode("utf-8")

                if delay_ms > 0:
                    await asyncio.sleep(delay_ms / 1000)

        # 3) Done event
        yield _sse("stream complete", event="done").encode("utf-8")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # Disable proxy buffering (nginx)
        },
    )
