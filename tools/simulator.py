"""Stuur enkele duidelijk gemarkeerde demo-metingen via HTTPS."""

import argparse
from datetime import datetime, timezone
from getpass import GetPassWarning, getpass
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
from uuid import UUID, uuid4
import warnings


DEMO_READINGS = [(650, 21.1), (1100, 21.4), (1350, 21.8), (820, 21.5), (680, 21.2)]
CONFIG_PATH = "/api/v1/device/config"
MEASUREMENTS_PATH = "/api/v1/device/measurements"


class SimulatorError(Exception):
    pass


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def origin(raw):
    if not raw or any(ord(char) < 33 for char in raw) or any(char in raw for char in "\\?#"):
        raise ValueError("Gebruik een HTTPS-adres met alleen een host en eventueel een poort.")
    address = urlsplit(raw)
    host = address.hostname
    port = address.port
    if (address.scheme != "https" or not host or address.path not in ("", "/")
            or address.username is not None or not re.fullmatch(r"[A-Za-z0-9.:-]+", host)):
        raise ValueError("Gebruik een HTTPS-adres met alleen een host en eventueel een poort.")
    host = f"[{host}]" if ":" in host else host
    return f"https://{host}" if port is None else f"https://{host}:{port}"


def simulator_id(raw):
    value = UUID(raw)
    if value.version != 4:
        raise ValueError("Gebruik de UUID van het simulatietoestel.")
    return value


def build_https_opener(ca_file):
    context = ssl.create_default_context(cafile=ca_file)
    return build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirects())


class Simulator:
    def __init__(self, api_origin, device_id, key, opener):
        self.origin = origin(api_origin)
        self.device_id = device_id
        self.key = key
        self.opener = opener

    def request(self, path, body=None):
        data = None if body is None else json.dumps(body, allow_nan=False).encode("utf-8")
        request = Request(self.origin + path, data=data, headers={
            "Authorization": f"ApiKey {self.key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })
        try:
            with self.opener.open(request, timeout=6) as response:
                raw = response.read(4097)
                if len(raw) > 4096:
                    raise SimulatorError("De API gaf een te groot antwoord.")
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    raise SimulatorError("De API gaf geen JSON-object terug.")
                return response.status, payload
        except HTTPError as error:
            error.close()
            raise SimulatorError(f"De API weigerde het verzoek (HTTP {error.code}).") from None
        except (URLError, OSError, HTTPException):
            raise SimulatorError("De API is onbereikbaar of het TLS-certificaat kon niet worden geverifieerd.") from None
        except (ValueError, UnicodeError):
            raise SimulatorError("De API gaf geen geldige JSON terug.") from None

    def run(self, count, interval):
        status, config = self.request(CONFIG_PATH)
        if status != 200 or config.get("device_id") != str(self.device_id):
            raise SimulatorError("De sleutel hoort bij een ander toestel dan het gekozen simulatietoestel.")
        if config.get("enabled") is not True:
            raise SimulatorError("Het simulatietoestel is uitgeschakeld.")

        boot_id = str(uuid4())
        for sequence in range(count):
            ppm, temperature = DEMO_READINGS[sequence % len(DEMO_READINGS)]
            body = {
                "boot_id": boot_id,
                "sequence": sequence,
                "measured_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                "sensor_status": "ok",
                "temp_c": temperature,
                "co2_ppm": ppm,
                "sensor_error": None,
                "simulated": True,
            }
            status, result = self.request(MEASUREMENTS_PATH, body)
            measurement_id = result.get("measurement_id")
            if (status not in (200, 201) or result.get("accepted") is not True
                    or type(measurement_id) is not int or measurement_id < 1):
                raise SimulatorError("De API bevestigde de opslag van de meting niet.")
            print(f"Simulatie {sequence + 1}/{count} · {ppm} ppm · {temperature:.1f} °C", flush=True)
            if sequence + 1 < count:
                time.sleep(interval)


def read_key(key_file):
    if key_file is not None:
        try:
            key = key_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            raise SimulatorError("Het bestand met de simulatorsleutel kan niet worden gelezen.") from None
    elif "SIMULATOR_API_KEY" in os.environ:
        key = os.environ["SIMULATOR_API_KEY"].strip()
    elif sys.stdin.isatty():
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            try:
                key = getpass("Sleutel van het simulatietoestel: ").strip()
            except (GetPassWarning, EOFError, OSError):
                raise SimulatorError("De sleutel kan hier niet worden ingevoerd zonder echo.") from None
    else:
        raise SimulatorError("Geef een sleutelbestand op of start in een interactieve terminal.")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", key):
        raise SimulatorError("De simulatorsleutel moet uit 64 hextekens bestaan.")
    return key


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default=os.getenv("APP_ORIGIN", "https://localhost"))
    parser.add_argument("--device-id", default=os.getenv("SIMULATION_DEVICE_ID"), help="UUID van het simulatietoestel")
    parser.add_argument("--ca-file", type=Path, help="Vertrouwd rootcertificaat van de lokale Caddy-instantie")
    parser.add_argument("--key-file", type=Path, help="Bestand met de simulatorsleutel buiten de repo")
    parser.add_argument("--count", type=int, default=5, metavar="1..20")
    parser.add_argument("--interval", type=int, default=10, metavar="1..60", help="Aantal seconden tussen metingen")
    args = parser.parse_args(argv)
    if not args.device_id:
        parser.error("Geef de UUID van het simulatietoestel op met --device-id.")
    if not 1 <= args.count <= 20 or not 1 <= args.interval <= 60:
        parser.error("Gebruik 1 tot 20 metingen en een interval van 1 tot 60 seconden.")
    try:
        api_origin = origin(args.origin)
        device_id = simulator_id(args.device_id)
    except ValueError:
        parser.error("Gebruik een geldig HTTPS-adres en de UUIDv4 van het simulatietoestel.")

    try:
        key = read_key(args.key_file)
        try:
            opener = build_https_opener(args.ca_file)
        except (OSError, ValueError):
            raise SimulatorError("Het opgegeven CA-certificaat kan niet worden geladen.") from None
        Simulator(api_origin, device_id, key, opener).run(args.count, args.interval)
    except SimulatorError as error:
        print(f"Simulatie afgebroken. {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nSimulatie gestopt.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
