"""Action log: one JSON line per event, plus a JPEG of each screenshot."""
import base64
import json
import os
import time


class Logger:
    def __init__(self, root: str = "nous_logs"):
        self.dir = os.path.join(root, time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, "log.jsonl")
        self._n = 0

    def event(self, event_type: str, **data) -> None:
        rec = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event_type, **data}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def screenshot(self, b64: str, media_type: str = "image/png") -> str:
        self._n += 1
        ext = "png" if "png" in media_type else "jpg"
        name = f"shot_{self._n:03d}.{ext}"
        with open(os.path.join(self.dir, name), "wb") as f:
            f.write(base64.b64decode(b64))
        return name
