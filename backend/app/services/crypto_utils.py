"""
Symmetric encryption helper for sensitive broker credentials at rest.
Uses Fernet (AES-128-CBC + HMAC-SHA256) with a dedicated ENCRYPTION_KEY.
Supports read-only legacy decryption fallback (for previously stored ciphertexts
encrypted under SUPABASE_JWT_SECRET or SUPABASE_SERVICE_KEY, plus legacy plaintext),
while refusing all hardcoded fallback keys.
"""

import base64
import hashlib
import logging
from cryptography.fernet import Fernet, InvalidToken
from app.config import settings

logger = logging.getLogger(__name__)

_PREFIX = "enc:v1:"
_PLACEHOLDER_SEEDS = {
    "replace-with-random-32-byte-secret",
    "your-jwt-secret",
    "your-supabase-jwt-secret",
    "your-service-role-key",
    "your-supabase-service-role-key",
}


def _derive_fernet(seed: str) -> Fernet:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _is_valid_seed(seed: str) -> bool:
    s = (seed or "").strip()
    return bool(s) and s not in _PLACEHOLDER_SEEDS and len(s) >= 16


def validate_encryption_config() -> None:
    """Verify ENCRYPTION_KEY is configured and non-placeholder on startup."""
    if not _is_valid_seed(settings.encryption_key):
        raise RuntimeError(
            "ENCRYPTION_KEY must be set to a random secret (>= 16 chars) in backend/.env. "
            "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(32))\""
        )


def _get_primary_fernet() -> Fernet:
    validate_encryption_config()
    return _derive_fernet(settings.encryption_key.strip())


def _get_decryption_fernets() -> list[Fernet]:
    """Return ordered candidate Fernet keys: primary ENCRYPTION_KEY first, then legacy rotation fallbacks."""
    seeds = []
    for candidate in (
        settings.encryption_key,
        settings.supabase_jwt_secret,
        settings.supabase_service_key,
    ):
        clean = (candidate or "").strip()
        if _is_valid_seed(clean) and clean not in seeds:
            seeds.append(clean)
    if not seeds:
        validate_encryption_config()
    return [_derive_fernet(s) for s in seeds]


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret string for database storage. Fails closed if key is invalid."""
    if not plaintext:
        return ""
    if plaintext.startswith(_PREFIX):
        return plaintext
    token = _get_primary_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")
    return f"{_PREFIX}{token}"


def decrypt_secret(stored: str) -> str:
    """Decrypt a stored secret, supporting key rotation and legacy plaintext cleanly."""
    if not stored:
        return ""
    if not stored.startswith(_PREFIX):
        return stored
    token = stored[len(_PREFIX):].encode("utf-8")
    for fernet in _get_decryption_fernets():
        try:
            return fernet.decrypt(token).decode("utf-8")
        except InvalidToken:
            continue
        except Exception as e:
            logger.warning(f"Decryption attempt error: {e}")
            continue
    logger.warning("Failed to decrypt stored credential with configured keys")
    return ""
