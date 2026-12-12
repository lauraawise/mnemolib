"""Local, persistent request budget and metadata-only usage audit (no prompts/keys)."""
import asyncio
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent / "logs" / "api_usage.sqlite3"


class LocalRateLimit(Exception):
    """Local budget exhausted; no provider request has been started."""
    def __init__(self, window, retry_after):
        self.window = window
        self.retry_after = max(1, int(retry_after + 0.999999))
        super().__init__(f"Local {window} budget exhausted")


class UsageMeter:
    def __init__(self, path=DEFAULT_DB, rpm=12, rpd=450, clock=time.time):
        if not (1 <= rpm <= 15 and 1 <= rpd <= 500):
            raise ValueError("Local budget must be within 1..15 RPM and 1..500 RPD")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.rpm, self.rpd, self.clock = rpm, rpd, clock
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY, started REAL NOT NULL, model TEXT NOT NULL,
                outcome TEXT NOT NULL, http_code INTEGER, prompt_tokens INTEGER,
                output_tokens INTEGER, total_tokens INTEGER)""")
            db.execute("CREATE INDEX IF NOT EXISTS requests_started ON requests(started)")

    @classmethod
    def from_env(cls):
        return cls(rpm=int(os.getenv("MNEMOLIB_RPM", "12")),
                   rpd=int(os.getenv("MNEMOLIB_RPD", "450")))

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=3)
        try:
            with db:
                yield db
        finally:
            db.close()

    def reserve(self, model):
        # One write transaction protects the check-and-increment across local CLI processes.
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            for seconds, limit, window in ((86400, self.rpd, "RPD"), (60, self.rpm, "RPM")):
                count, oldest = db.execute(
                    "SELECT COUNT(*), MIN(started) FROM requests WHERE started > ?",
                    (now - seconds,)).fetchone()
                if count >= limit:
                    # If a limit was lowered, more than one reservation might need to expire.
                    release = db.execute(
                        "SELECT started FROM requests WHERE started > ? ORDER BY started, id LIMIT 1 OFFSET ?",
                        (now - seconds, count - limit)).fetchone()[0]
                    raise LocalRateLimit(window, release + seconds - now)
            cur = db.execute("INSERT INTO requests(started,model,outcome) VALUES(?,?,?)",
                             (now, model, "STARTED"))
            return cur.lastrowid

    def finish(self, request_id, outcome, metadata=None, http_code=None):
        def count(name):
            value = getattr(metadata, name, None)
            return value if isinstance(value, int) and value >= 0 else None
        with self._connect() as db:
            db.execute("""UPDATE requests SET outcome=?, http_code=?, prompt_tokens=?,
                          output_tokens=?, total_tokens=? WHERE id=?""",
                       (outcome, http_code, count("prompt_token_count"),
                        count("candidates_token_count"), count("total_token_count"), request_id))

    def stats(self):
        now = self.clock()
        with self._connect() as db:
            minute = db.execute("SELECT COUNT(*) FROM requests WHERE started > ?", (now-60,)).fetchone()[0]
            day = db.execute("""SELECT COUNT(*), COALESCE(SUM(prompt_tokens),0),
                COALESCE(SUM(output_tokens),0), COALESCE(SUM(total_tokens),0), COUNT(total_tokens)
                FROM requests WHERE started > ?""", (now-86400,)).fetchone()
            outcomes = dict(db.execute("SELECT outcome,COUNT(*) FROM requests WHERE started > ? GROUP BY outcome",
                                       (now-86400,)).fetchall())
        return {"requests_last_60s": minute, "rpm_limit": self.rpm,
                "requests_last_24h": day[0], "rpd_limit": self.rpd,
                "known_prompt_tokens_last_24h": day[1], "known_output_tokens_last_24h": day[2],
                "known_total_tokens_last_24h": day[3], "requests_with_total_tokens": day[4],
                "outcomes_last_24h": outcomes}


async def metered_call(meter, model, call):
    """Reserve before dispatch; failed/cancelled calls also consume local budget."""
    request_id = meter.reserve(model)
    try:
        response = await call()
    except asyncio.CancelledError:
        meter.finish(request_id, "CANCELLED")
        raise
    except Exception as exc:
        code = getattr(exc, "code", None)
        meter.finish(request_id, "ERROR", http_code=code if isinstance(code, int) else None)
        raise
    meter.finish(request_id, "OK", getattr(response, "usage_metadata", None))
    return response


if __name__ == "__main__":
    import json
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name(".env"))
    print(json.dumps(UsageMeter.from_env().stats(), indent=2))
