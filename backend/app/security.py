import hashlib
import hmac
import secrets


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    derived = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return f"{salt}:{derived.hex()}"


def password_matches(password, saved):
    if ":" not in saved:
        return False
    salt, _ = saved.split(":", 1)
    return hmac.compare_digest(password_hash(password, salt), saved)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_id():
    return secrets.token_hex(12)
