"""账号密码、会话与人员字段校验。

密码使用带盐 PBKDF2 摘要保存，会话通过随机令牌及服务端哈希校验，
初始密码、人员姓名和部门长度统一在此约束，避免各入口规则不一致。
"""

import hashlib
import re
import secrets
from datetime import datetime, timedelta

from .models import AuthSession, User


PASSWORD_ITERATIONS = 210_000
SESSION_HOURS = 12


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PASSWORD_ITERATIONS).hex()
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${digest}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
        return secrets.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def validate_new_password(password: str) -> bool:
    return bool(
        8 <= len(password) <= 16
        and re.search(r"[A-Z]", password)
        and re.search(r"[a-z]", password)
        and re.search(r"\d", password)
        and re.search(r"[^A-Za-z0-9]", password)
    )


def validate_person_text(value: str, max_units: int) -> bool:
    """一个汉字计两个字符单位，其他 Unicode 字符计一个单位。"""
    if not value.strip():
        return False
    units = sum(2 if "\u4e00" <= char <= "\u9fff" else 1 for char in value.strip())
    return units <= max_units


def create_session(db, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.query(AuthSession).filter(AuthSession.expires_at < datetime.utcnow()).delete()
    db.add(AuthSession(
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        user_id=user.id,
        expires_at=datetime.utcnow() + timedelta(hours=SESSION_HOURS),
    ))
    return token


def user_from_authorization(db, authorization: str):
    if not authorization.startswith("Bearer "):
        return None
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    session = db.query(AuthSession).filter(AuthSession.token_hash == token_hash).first()
    if not session or session.expires_at <= datetime.utcnow():
        return None
    user = db.get(User, session.user_id)
    return user if user and user.active else None


def public_user(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "name": user.name,
        "department": user.department,
        "role": user.role,
        "active": user.active,
        "must_change_password": user.must_change_password,
        "last_login": user.last_login.isoformat() if user.last_login else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }
