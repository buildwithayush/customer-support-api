import hashlib
import secrets

from pwdlib import PasswordHash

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