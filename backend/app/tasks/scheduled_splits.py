"""Run one pay cycle from a scheduler using the same checks as the API."""
import argparse
import json

from ..config import Settings
from ..database import connect, initialize
from ..services.split_engine import run
from ..validation import AppError, split_fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", required=True)
    parser.add_argument("--amount", required=True, help="Salary in NGN")
    parser.add_argument("--cycle", help="Defaults to the current UTC month")
    args = parser.parse_args()
    settings = Settings.from_env()
    initialize(settings.database)
    data = {"amount": args.amount}
    if args.cycle:
        data["cycle"] = args.cycle
    try:
        with connect(settings.database) as db:
            result = run(db, settings, args.user_id, *split_fields(data))
    except AppError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
