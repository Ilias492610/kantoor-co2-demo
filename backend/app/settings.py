import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID


@dataclass(frozen=True)
class Settings:
    path: Path
    origin: str
    simulation_enabled: bool = False
    simulation_id: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
        path = Path(os.environ.get("DATABASE_PATH", local / "KantoorCO2" / "data" / "app.sqlite")).expanduser()
        origin = os.environ.get("APP_ORIGIN", "https://localhost")
        url = urlsplit(origin)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.path or url.query or url.fragment or origin != f"https://{url.netloc}"):
            raise ValueError("APP_ORIGIN moet een HTTPS-origin zonder pad zijn, zoals https://localhost.")
        hostname = url.hostname
        if ":" in hostname:
            hostname = f"[{hostname}]"
        else:
            hostname = hostname.encode("idna").decode("ascii").lower()
        authority = hostname if url.port in (None, 443) else f"{hostname}:{url.port}"
        origin = f"https://{authority}"
        enabled_value = os.environ.get("SIMULATION_ENABLED", "false").lower()
        if enabled_value not in {"true", "false"}:
            raise ValueError("SIMULATION_ENABLED moet true of false zijn.")
        enabled = enabled_value == "true"
        raw_id = os.environ.get("SIMULATION_DEVICE_ID")
        simulation_id = None
        if raw_id:
            device = UUID(raw_id)
            if device.version != 4:
                raise ValueError("SIMULATION_DEVICE_ID moet een UUIDv4 zijn.")
            simulation_id = str(device)
        if enabled and not simulation_id:
            raise ValueError("SIMULATION_DEVICE_ID is verplicht als simulatie aanstaat.")
        return cls(path, origin, enabled, simulation_id)
