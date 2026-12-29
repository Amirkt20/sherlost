"""One JSON object per line, so a log collector can search it."""
from __future__ import annotations

import json
import logging
import sys
import time
from contextvars import ContextVar

request_id: ContextVar[str] = ContextVar("request_id", default="")


class Json(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        line = {"at": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(r.created)) + f".{int(r.msecs):03d}Z", "level": r.levelname.lower(), "from": r.name, "message": r.getMessage()}
        if request_id.get():
            line["request"] = request_id.get()
        if r.exc_info:
            line["error"] = self.formatException(r.exc_info)
        return json.dumps(line, ensure_ascii=False)


def start(level=logging.INFO):
    out = logging.StreamHandler(sys.stdout)
    out.setFormatter(Json())
    logging.basicConfig(level=level, handlers=[out], force=True)
    for noisy in ("httpx", "httpcore", "botocore", "aiobotocore", "uvicorn.access", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
