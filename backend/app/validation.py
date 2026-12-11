"""Parse API input and convert monetary amounts at the ledger boundary."""
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .security import new_id


class AppError(Exception):
    def __init__(self, status, message, code=None):
        super().__init__(message)
        self.status = status
        self.code = code

    def payload(self):
        result = {"error": str(self)}
        if self.code:
            result["code"] = self.code
        return result


def text_field(data, key, label, limit=100, default=""):
    value = data.get(key, default)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise AppError(400, f"Enter a {label} of up to {limit} characters.")
    return value.strip()


def optional_text(data, key, label, limit, default=""):
    value = data.get(key, default)
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise AppError(400, f"Enter a {label} of up to {limit} characters.")
    return value.strip()


def timestamp():
    return datetime.now(timezone.utc).isoformat()


CENT = Decimal("0.01")


def minor_units(value, label="amount", maximum=1_000_000_000_000):
    """Parse a positive amount in naira into integer kobo."""
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number <= 0 or number > maximum:
            raise InvalidOperation
        result = int(number.quantize(CENT, rounding=ROUND_HALF_UP) * 100)
        if result == 0:
            raise InvalidOperation
        return result
    except (InvalidOperation, ValueError, TypeError):
        raise AppError(400, f"Enter a valid {label} between 0.01 and {maximum:,}.") from None


def major_units(kobo):
    return kobo / 100


def email_address(data):
    email = text_field(data, "email", "valid email address", 254).lower()
    if email.count("@") != 1 or not all(email.split("@")) or any(c.isspace() for c in email):
        raise AppError(400, "Enter a valid email address.")
    return email


def credentials(data, registering):
    email = email_address(data)
    password = password_field(data)
    if registering and ("firstName" in data or "lastName" in data):
        first, last = person_names(data)
        if password != data.get("confirmPassword"):
            raise AppError(400, "The passwords must match.")
        return first + " " + last, email, password
    name = text_field(data, "name", "name", 80, "PaySplit member") if registering else None
    return name, email, password


def password_field(data):
    password = data.get("password")
    if not isinstance(password, str) or not 10 <= len(password) <= 1024:
        raise AppError(400, "Enter a password between 10 and 1024 characters.")
    return password


def person_names(data):
    return (text_field(data, "firstName", "first name", 40),
            text_field(data, "lastName", "last name", 40))


def phone_number(data):
    number = re.sub(r"[\s()-]", "", text_field(data, "phone", "phone number", 32))
    if re.fullmatch(r"0[789][0-9]{9}", number):
        number = "+234" + number[1:]
    if not re.fullmatch(r"\+234[789][0-9]{9}", number):
        raise AppError(400, "Enter a Nigerian mobile number, for example +234 801 234 5678.")
    return number


def whole_number(value, minimum, maximum, label):
    number = str(value)
    if len(number) > len(str(maximum)) or not number.isascii() or not number.isdigit() or not minimum <= int(number) <= maximum:
        raise AppError(400, f"Enter a whole-number {label} between {minimum} and {maximum}.")
    return int(number)


def boolean_field(data, key, label, default):
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise AppError(400, f"Choose whether to {label}.")
    return value


def wallet_fields(data, *, legacy=False):
    target = data.get("target")
    return (text_field(data, "name", "wallet name", 80),
            text_field(data, "category", "wallet category", 40, "Other" if legacy else ""),
            None if target in (None, "") else minor_units(target, "target amount"),
            optional_text(data, "description", "Wallet description", 300))


def account_number(data):
    account = text_field(data, "account", "bank account number", 10)
    if len(account) != 10 or not account.isascii() or not account.isdigit():
        raise AppError(400, "Enter a 10-digit bank account number.")
    return account


def bank_code(data):
    code = text_field(data, "bankCode", "bank selection", 16)
    if not code.isascii() or not code.isdigit():
        raise AppError(400, "Choose a bank from the list.")
    return code


def beneficiary_fields(data):
    name = text_field(data, "name", "beneficiary name", 80)
    bank = text_field(data, "bank", "bank name", 80)
    return name, bank, account_number(data)


def rule_fields(data, *, legacy=False):
    kind = data.get("type")
    if kind not in ("fixed", "percent", "savings"):
        raise AppError(400, "Choose a fixed, percentage, or savings rule.")
    name = text_field(data, "name", "rule name", 80)
    value = minor_units(data.get("value"), "rule value", 100 if kind == "percent" else 1_000_000_000_000)
    destination = text_field({"destination": data.get("destination") or "Savings"}, "destination", "destination")
    priority = whole_number(data.get("priority", 100 if legacy else None), 1, 999 if legacy else 10, "priority")
    return name, kind, value, destination, priority


def payin_fields(data):
    amount = minor_units(data.get("amount"), "pay-in amount", 100_000_000)
    reference = text_field(data, "reference", "payment reference", 120, new_id())
    return amount, reference


def split_fields(data):
    income = minor_units(data.get("amount"), "salary amount")
    cycle = text_field(data, "cycle", "pay cycle reference", 40, timestamp()[:7])
    return income, cycle
