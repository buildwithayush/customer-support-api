import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from customer_support_management_api.core.config import settings

# Argon2id hasher instance
password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Uses Argon2id to hash the plain password"""
    return password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify User Entered Password to Saved DB Hash Password"""
    return password_hasher.verify(plain_password, hashed_password)


def generate_otp(length: int = 6) -> str:
    """
    Generates a cryptographically secure random numeric OTP.
    """
    digits = "0123456789"
    return "".join(secrets.choice(digits) for _ in range(length))


def hash_otp(otp: str) -> str:
    """
    Hashes the OTP using SHA-256 for secure storage.
    """
    return hashlib.sha256(otp.encode("utf-8")).hexdigest()


# JWT access token helper
def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """
    Create a signed JWT access token with user claims (e.g., subject and role).
    """
    to_encode = data.copy()

    if expires_delta:
        expire = datetime.now(UTC) + expires_delta
    else:
        expire = datetime.now(UTC) + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        )

    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(
        to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM
    )
    return encoded_jwt
