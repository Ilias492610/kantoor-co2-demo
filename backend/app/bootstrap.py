"""Lokaal de eerste beheerder en de apparaatsleutels klaarzetten."""

import argparse
import os
import secrets
from contextlib import ExitStack, closing
from getpass import getpass
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import ValidationError

from . import accounts, db
from .models import UserCreate
from .security import is_secret, token_hash
from .settings import Settings


def add_account(conn, args):
    password = getpass("Kies een wachtwoord (12–128 tekens): ")
    if password != getpass("Herhaal het wachtwoord: "):
        raise ValueError("De wachtwoorden komen niet overeen.")
    try:
        data = UserCreate(email=args.email, password=password, role=args.role)
    except ValidationError:
        raise ValueError("Vul een geldig e-mailadres en wachtwoord in.") from None
    encoded = accounts.password_hash(password)
    with db.write(conn):
        if accounts.user_by_email(conn, data.email):
            raise ValueError("Dit account bestaat al.")
        user = accounts.create_user(conn, data, encoded)
    print(f"{args.role} aangemaakt: {user['id']}")


def provision_device(conn, args):
    key_file = args.generate_key_file
    if key_file:
        key_file = key_file.expanduser().resolve()
        product = Path(__file__).resolve().parents[2]
        if key_file.is_relative_to(product.parent) or any((parent / ".git").exists() for parent in key_file.parents):
            raise ValueError("Bewaar de sleutel in een lokale map buiten de projectmap.")
        key = secrets.token_hex(32)
    else:
        key = getpass("Voer een willekeurige apparaatsleutel van 64 hex-tekens in: ").lower()
        if not is_secret(key):
            raise ValueError("De sleutel moet 64 hex-tekens bevatten.")

    digest = token_hash(key)
    with ExitStack() as cleanup:
        with db.write(conn):
            if conn.execute("SELECT 1 FROM devices WHERE key_hash = ?", (digest,)).fetchone():
                raise ValueError("Deze sleutel is al in gebruik.")
            if args.command == "rotate-device":
                device_id = str(args.device_id)
                updated = conn.execute("UPDATE devices SET key_hash = ? WHERE id = ?", (digest, device_id))
                if updated.rowcount != 1:
                    raise ValueError("Dit toestel bestaat niet.")
            else:
                owner = accounts.user_by_email(conn, args.owner_email)
                if not owner or not owner["active"]:
                    raise ValueError("De eigenaar moet een actief account hebben.")
                name = args.name.strip()
                if not 1 <= len(name) <= 64:
                    raise ValueError("Voer een toestelnaam van 1–64 tekens in.")
                device_id = str(uuid4())
                conn.execute("INSERT INTO devices VALUES (?, ?, ?, ?, 1)", (device_id, owner["id"], name, digest))
                conn.execute(
                    "INSERT INTO configurations VALUES (?, 1, 1000, strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                    (device_id,),
                )
            if key_file:
                key_file.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                cleanup.callback(key_file.unlink, missing_ok=True)
                with os.fdopen(fd, "w", encoding="ascii") as stream:
                    stream.write(key + "\n")
        cleanup.pop_all()
    print(f"Toestel-ID: {device_id}")
    if key_file:
        print(f"Sleutel opgeslagen in {key_file}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("admin", help="Voeg lokaal een account toe.")
    admin.add_argument("email")
    admin.add_argument("--role", choices=("USER", "ADMIN"), default="ADMIN")
    device = commands.add_parser("device", help="Registreer lokaal een toestel.")
    device.add_argument("name")
    device.add_argument("owner_email")
    rotate = commands.add_parser("rotate-device", help="Vervang de sleutel van een toestel.")
    rotate.add_argument("device_id", type=UUID)
    for command in (device, rotate):
        command.add_argument("--generate-key-file", type=Path, metavar="PAD",
                             help="Genereer een sleutel en schrijf die in een nieuw lokaal bestand buiten het project.")
    args = parser.parse_args()
    try:
        settings = Settings.from_env()
        db.migrate(settings.path)
        with closing(db.connect(settings.path)) as conn:
            if args.command == "admin":
                add_account(conn, args)
            else:
                provision_device(conn, args)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
