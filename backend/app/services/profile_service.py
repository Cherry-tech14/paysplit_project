from ..auth import confirm_current_password
from ..database import transaction
from ..models import audit, user
from ..validation import AppError, boolean_field, person_names, timestamp, whole_number
from . import regions


def update(req):
    data = req.data
    current = req.user
    next_names = person_names(data) if "firstName" in data or "lastName" in data else None
    country = data.get("country", current["country"])
    phone = regions.validate_phone(req.settings, country, data) if "phone" in data else current["phone"]
    identity_changed = bool(
        (next_names and current["first_name"] and next_names != (current["first_name"], current["last_name"]))
        or (current["country"] and country != current["country"])
    )
    sensitive = identity_changed or (current["phone"] and phone != current["phone"])
    if sensitive and not req.settings.legacy_demo:
        confirm_current_password(req)
    with transaction(req.db):
        row = req.db.execute("SELECT * FROM users WHERE id = ?", (req.uid,)).fetchone()
        if row is None or row["closed_at"]:
            raise AppError(401, "Sign in to continue.")
        if any(row[key] != current[key] for key in ("first_name", "last_name", "country", "phone", "password_hash")):
            raise AppError(409, "Your profile changed in another request. Reload it before saving.")
        first, last, name = row["first_name"], row["last_name"], row["name"]
        if next_names:
            first, last = next_names
            name = first + " " + last
        if "country" in data or "phone" in data:
            if not isinstance(country, str) or country not in regions.supported(req.settings) or not phone:
                raise AppError(400, "Enter a supported country and mobile number.")
            if country != row["country"] and "phone" not in data:
                raise AppError(400, "Enter your phone number for the newly selected country.")
        if identity_changed:
            if req.db.execute("""SELECT 1 FROM salary_accounts WHERE user_id = ? AND integration IN ('paystack', 'hepaid')
                                  AND (account_number IS NOT NULL OR provision_lease > ?)""", (req.uid, timestamp())).fetchone():
                raise AppError(409, "Contact support to change identity details tied to your provider salary account.")
            req.db.execute("UPDATE users SET kyc = 0, identity_method = NULL WHERE id = ?", (req.uid,))
            req.db.execute("""UPDATE kyc_checks SET status = 'incomplete', review_state = 'profile_changed',
                              identity_passed = 0, liveness_passed = 0, updated_at = ? WHERE user_id = ?""",
                           (timestamp(), req.uid))
            audit.record(req.db, req.uid, "verification_profile_changed")
        day = row["salary_day"]
        if "salaryDay" in data:
            day = None if data["salaryDay"] in (None, "") else whole_number(data["salaryDay"], 1, 31, "salary day")
        email = boolean_field(data, "emailNotifications", "receive automatic email alerts", bool(row["email_notifications"]))
        req.db.execute(
            """UPDATE users SET name = ?, first_name = ?, last_name = ?, country = ?, phone = ?,
               salary_day = ?, email_notifications = ? WHERE id = ?""", (name, first, last, country, phone, day, email, req.uid),
        )
        audit.record(req.db, req.uid, "profile_updated")
        return user.onboarding(req.db.execute("SELECT * FROM users WHERE id = ?", (req.uid,)).fetchone())
