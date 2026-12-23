import hashlib, hmac, os, secrets
try:
    import bcrypt
except ImportError:
    bcrypt = None
from datetime import datetime, timedelta, timezone
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from fastapi import Depends, HTTPException, Header
from .database import get_db

ROLE_CLIENT = "авторизованный клиент"
ROLE_MODERATOR = "модератор"
ROLE_ADMIN = "администратор"
VALID_ROLES = frozenset({ROLE_CLIENT, ROLE_MODERATOR, ROLE_ADMIN})

INSECURE_DEFAULT_SECRET = "CHANGE-THIS-SECRET-BEFORE-DEPLOYMENT"
MIN_PRODUCTION_SECRET_LENGTH = 32
WEAK_SECRET_VALUES = frozenset({
    INSECURE_DEFAULT_SECRET.lower(),
    "change-me",
    "changeme",
    "secret",
    "secret-key",
    "secretkey",
    "password",
    "password123",
    "test",
    "test-secret",
    "development",
    "dev-secret",
    "recipe-secret",
})

_ENVIRONMENT_ALIASES = {
    "local": "development",
    "dev": "development",
    "development": "development",
    "test": "testing",
    "testing": "testing",
    "prod": "production",
    "production": "production",
    "staging": "production",
}


def _normalise_environment(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    normalised = _ENVIRONMENT_ALIASES.get(value.strip().lower())
    if normalised is None:
        raise RuntimeError("RECIPE_ENV and APP_ENV must be development, testing, or production")
    return normalised


def _load_environment() -> str:
    configured = [
        _normalise_environment(os.getenv("RECIPE_ENV")),
        _normalise_environment(os.getenv("APP_ENV")),
    ]
    configured = [value for value in configured if value is not None]
    if len(set(configured)) > 1:
        raise RuntimeError("RECIPE_ENV and APP_ENV must resolve to the same environment")
    return configured[0] if configured else "development"


def _is_weak_secret(value: str | None) -> bool:
    if not value or not value.strip():
        return True
    secret = value.strip()
    return (
        len(secret) < MIN_PRODUCTION_SECRET_LENGTH
        or secret.lower() in WEAK_SECRET_VALUES
        or len(set(secret)) < 8
        or secret.isdigit()
    )


_configured_secret = os.getenv("RECIPE_SECRET")
ENVIRONMENT = _load_environment()
IS_PRODUCTION = ENVIRONMENT == "production"
_secret_is_weak = _is_weak_secret(_configured_secret)

if IS_PRODUCTION and _secret_is_weak:
    raise RuntimeError(
        "RECIPE_SECRET must be a non-weak value of at least 32 characters in production"
    )

# Local development remains usable without configuration, but weak or missing
# values are never used to sign tokens.
SECRET = _configured_secret.strip() if not _secret_is_weak else secrets.token_urlsafe(32)
serializer = URLSafeTimedSerializer(SECRET, salt="recipe-auth")

def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 240000)
    return "pbkdf2$240000$" + salt.hex() + "$" + digest.hex()

def verify_password(password: str, stored: str) -> bool:
    try:
        if stored.startswith("pbkdf2$"):
            _, rounds, salt, digest = stored.split("$", 3)
            actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds)).hex()
            return hmac.compare_digest(actual, digest)
        if stored.startswith(("$2a$", "$2b$", "$2y$")) and bcrypt is not None:
            return bcrypt.checkpw(password.encode(), stored.encode())
    except (ValueError, TypeError):
        return False
    return False

def create_token(user_id: int) -> str:
    if _is_weak_secret(SECRET):
        raise RuntimeError("RECIPE_SECRET is not safe for token generation")
    return serializer.dumps({"uid": user_id})

def get_current_user(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Требуется авторизация")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(401, "Сессия недействительна или истекла")
    try:
        data = serializer.loads(token, max_age=60 * 60 * 24 * 7)
        if not isinstance(data, dict):
            raise ValueError("Некорректный payload")
        raw_uid = data.get("uid")
        if isinstance(raw_uid, bool):
            raise ValueError("Некорректный UserID")
        if isinstance(raw_uid, int):
            uid = raw_uid
        elif isinstance(raw_uid, str) and raw_uid.isdecimal():
            uid = int(raw_uid)
        else:
            raise ValueError("Некорректный UserID")
        if uid <= 0 or uid > 9223372036854775807:
            raise ValueError("Некорректный UserID")
    except (BadSignature, SignatureExpired, KeyError, TypeError, ValueError, OverflowError):
        raise HTTPException(401, "Сессия недействительна или истекла")
    db = get_db()
    try:
        user = db.execute("SELECT UserID, Login, Email, LastName, FirstName, MiddleName, RoleName, RegistrationDate FROM Users WHERE UserID=?", (uid,)).fetchone()
        if not user:
            raise HTTPException(401, "Пользователь не найден")
        if user["RoleName"] not in VALID_ROLES:
            raise HTTPException(401, "Роль пользователя недействительна")
        return dict(user)
    finally:
        db.close()

def require_roles(*roles):
    def checker(user=Depends(get_current_user)):
        if user["RoleName"] not in roles:
            raise HTTPException(403, "Недостаточно прав")
        return user
    return checker
