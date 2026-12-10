"""Run pending salary splits or a single pay cycle using the same checks as the API."""
import argparse
import json

from ..config import Settings
from ..database import connect, initialize
from ..services.salary_splits import run_pending
from ..services.split_engine import run
from ..validation import AppError, split_fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pending", action="store_true", help="Run confirmed salary splits still waiting to complete")
    parser.add_argument("--user-id")
    parser.add_argument("--amount", help="Salary in NGN")
    parser.add_argument("--cycle", help="Defaults to the current UTC month")
    args = parser.parse_args()
    if args.pending:
        if any((args.user_id, args.amount, args.cycle)):
            parser.error("--pending takes no user, amount or cycle")
    elif not (args.user_id and args.amount):
        parser.error("--user-id and --amount are required for a single cycle")
    settings = Settings.from_env()
    initialize(settings.database)
    data = {"amount": args.amount}
    if args.cycle:
        data["cycle"] = args.cycle
    try:
        with connect(settings.database) as db:
            result = run_pending(db, settings) if args.pending else run(db, settings, args.user_id, *split_fields(data))
    except AppError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
