"""Tiny HTTP health page so a host that needs an open port (Render web service) stays awake.

UptimeRobot (or any monitor) pings  https://<your-app>.onrender.com/  every 5 minutes; free Render web services
sleep after 15 minutes without traffic, and a sleeping service stops polling Telegram.
Plain asyncio, no extra dependency. Answers GET and HEAD with 200 and a short status line. Reveals no secrets.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time

log = logging.getLogger(__name__)
STARTED = time.time()


def status_text(bots: list[str]) -> str:
    up = int(time.time() - STARTED)
    return ("Vyapar Sahayak is running.\n"
            f"Bots: {', '.join(bots) or 'none'}\n"
            f"Uptime: {up // 3600}h {(up % 3600) // 60}m\n")


async def _handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, bots: list[str]) -> None:
    try:
        line = await asyncio.wait_for(reader.readline(), timeout=5)
        method = line.split(b" ")[0].decode("ascii", "ignore").upper()
        while True:  # drain headers
            h = await asyncio.wait_for(reader.readline(), timeout=5)
            if h in (b"\r\n", b"\n", b""):
                break
        body = status_text(bots).encode("utf-8")
        if method not in ("GET", "HEAD"):
            head = b"HTTP/1.1 405 Method Not Allowed\r\nAllow: GET, HEAD\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            writer.write(head)
        else:
            head = (b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\n"
                    b"Content-Length: " + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n")
            writer.write(head + (b"" if method == "HEAD" else body))
        await writer.drain()
    except Exception:  # a bad client must never take the bots down
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def start(bots: list[str], port: int | None = None) -> asyncio.AbstractServer | None:
    """Start the health server when a PORT is provided (Render sets it). Returns None when not needed."""
    port = port or int(os.getenv("PORT", "0") or 0)
    if not port:
        return None
    server = await asyncio.start_server(lambda r, w: _handle(r, w, bots), host="0.0.0.0", port=port)
    log.info("Health page on port %s", port)
    return server
