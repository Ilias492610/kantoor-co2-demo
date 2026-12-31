import hashlib
import re
from threading import Lock
from time import monotonic

SECRET = re.compile(r"[0-9a-fA-F]{64}")


def token_hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def is_secret(value: str | None) -> bool:
    return value is not None and SECRET.fullmatch(value) is not None


class MinuteLimiter:
    """Fixed per-client counters for a single app process."""

    def __init__(self, limit: int):
        self.limit = limit
        self.clients: dict[str, tuple[float, int]] = {}
        self.lock = Lock()
        self.sweep_after = 0.0

    def take(self, client: str) -> int:
        """Return 0 when admitted, otherwise seconds until retry."""
        now = monotonic()
        with self.lock:
            if self.sweep_after <= now:
                self.clients = {key: value for key, value in self.clients.items() if value[0] > now}
                self.sweep_after = now + 60
            deadline, count = self.clients.get(client, (now + 60, 0))
            if now >= deadline:
                deadline, count = now + 60, 0
            if count >= self.limit:
                return max(1, int(deadline - now) + 1)
            self.clients[client] = (deadline, count + 1)
            return 0

    def forgive(self, client: str) -> None:
        with self.lock:
            current = self.clients.get(client)
            if current is not None:
                self.clients[client] = (current[0], max(0, current[1] - 1))
