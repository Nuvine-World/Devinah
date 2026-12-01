"""Provision accounts from a trusted terminal, or generate a bootstrap password hash."""

import argparse
import re
import sqlite3
from getpass import getpass

from devinah.core.config import Settings
from devinah.core.security import hash_password
from devinah.core.store import Store


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--create", metavar="USERNAME", help="create a user in the configured DB")
    action.add_argument("--print-hash", action="store_true", help="print a bootstrap password hash")
    args = parser.parse_args()
    if args.create and not re.fullmatch(r"[A-Za-z0-9_.\-]{3,40}", args.create):
        parser.error("Use 3–40 letters, digits, underscores, dots, or hyphens for the username.")
    password = getpass("Password: ")
    if not 8 <= len(password) <= 256:
        parser.error("The password must be 8–256 characters.")
    if password != getpass("Confirm password: "):
        parser.error("The passwords did not match.")
    stored = hash_password(password)
    if args.print_hash:
        print(stored)
        return
    try:
        with Store(Settings().state_dir / "devinah.sqlite3").transaction() as conn:
            conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)", (args.create, stored)
            )
    except sqlite3.IntegrityError:
        parser.error("That username already exists.")
    print(f"Created account {args.create}.")


if __name__ == "__main__":
    main()
