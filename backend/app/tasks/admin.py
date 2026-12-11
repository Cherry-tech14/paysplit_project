"""Create an administrator or reset an existing administrator's password."""
import argparse
from getpass import getpass

from ..admin import set_password
from ..config import Settings
from ..database import connect, initialize, transaction
from ..models import audit, user
from ..security import password_hash
from ..validation import AppError, email_address, password_field, text_field


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name")
    args = parser.parse_args()
    try:
        email = email_address({"email": args.email})
        name = text_field({"name": args.name}, "name", "name", 80) if args.name is not None else None
        password = password_field({"password": getpass("Admin password: ")})
        if password != getpass("Confirm admin password: "):
            raise AppError(400, "The passwords must match.")
        settings = Settings.from_env()
        initialize(settings.database)
        with connect(settings.database) as db, transaction(db):
            account = user.by_email(db, email)
            if account and account["role"] != "admin":
                raise AppError(409, "Use an address that belongs to an administrator or is unused.")
            if account:
                set_password(db, account["id"], password)
                if name:
                    db.execute("UPDATE users SET name = ? WHERE id = ?", (name, account["id"]))
            else:
                account = user.create(db, name or "PaySplit Admin", email, password_hash(password), role="admin")
                audit.record(db, account["id"], "admin_created")
    except AppError as error:
        parser.exit(1, f"{error}\n")
    print("Administrator credentials saved.")


if __name__ == "__main__":
    main()
