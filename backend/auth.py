import hashlib, hmac, os
try:
    import bcrypt
except ImportError:
    bcrypt = None
from datetime import datetime, timedelta, timezone
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from fastapi import Depends, HTTPException, Header
from .database import get_db

SECRET = os.getenv("RECIPE_SECRET", "CHANGE-THIS-SECRET-BEFORE-DEPLOYMENT")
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
    return serializer.dumps({"uid": user_id})

def get_current_user(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Требуется авторизация")
    token = authorization.split(" ", 1)[1]
    try:
        data = serializer.loads(token, max_age=60 * 60 * 24 * 7)
        uid = int(data["uid"])
    except (BadSignature, SignatureExpired, KeyError, ValueError):
        raise HTTPException(401, "Сессия недействительна или истекла")
    db = get_db()
    try:
        user = db.execute("SELECT UserID, Login, Email, LastName, FirstName, MiddleName, RoleName, RegistrationDate FROM Users WHERE UserID=?", (uid,)).fetchone()
        if not user:
            raise HTTPException(401, "Пользователь не найден")
        return dict(user)
    finally:
        db.close()

def require_roles(*roles):
    def checker(user=Depends(get_current_user)):
        if user["RoleName"] not in roles:
            raise HTTPException(403, "Недостаточно прав")
        return user
    return checker
