import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


class SignedPayloadInvalid(Exception):
    pass


class CredentialDecryptionError(Exception):
    pass


def random_urlsafe(byte_count: int = 32) -> str:
    return secrets.token_urlsafe(byte_count)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    try:
        return base64.urlsafe_b64decode(value + padding)
    except (ValueError, TypeError, binascii.Error) as exc:
        raise SignedPayloadInvalid from exc


class SignedPayloadCodec:
    def __init__(self, secret: str) -> None:
        self._secret = secret.encode("utf-8")

    def seal(self, purpose: str, payload: dict[str, Any], lifetime_seconds: int) -> str:
        envelope = {
            "purpose": purpose,
            "expires_at": int(time.time()) + lifetime_seconds,
            "payload": payload,
        }
        body = json.dumps(envelope, separators=(",", ":"), sort_keys=True).encode("utf-8")
        encoded = _b64encode(body)
        signature = _b64encode(
            hmac.new(self._secret, encoded.encode("ascii"), hashlib.sha256).digest()
        )
        return f"{encoded}.{signature}"

    def open(self, token: str, purpose: str) -> dict[str, Any]:
        if len(token) > 8192 or not token.isascii():
            raise SignedPayloadInvalid
        try:
            encoded, supplied_signature = token.split(".", 1)
        except ValueError as exc:
            raise SignedPayloadInvalid from exc
        expected_signature = _b64encode(
            hmac.new(self._secret, encoded.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(supplied_signature, expected_signature):
            raise SignedPayloadInvalid
        try:
            envelope = json.loads(_b64decode(encoded))
            if not isinstance(envelope, dict):
                raise SignedPayloadInvalid
            if envelope.get("purpose") != purpose:
                raise SignedPayloadInvalid
            expires_at = envelope.get("expires_at")
            payload = envelope.get("payload")
            if not isinstance(expires_at, int) or expires_at <= int(time.time()):
                raise SignedPayloadInvalid
            if not isinstance(payload, dict):
                raise SignedPayloadInvalid
            return payload
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
            raise SignedPayloadInvalid from exc


class CredentialCipher:
    def __init__(self, key: str) -> None:
        self._fernet = Fernet(key.encode("ascii"))

    def encrypt(self, value: str) -> bytes:
        return self._fernet.encrypt(value.encode("utf-8"))

    def decrypt(self, value: bytes) -> str:
        try:
            return self._fernet.decrypt(value).decode("utf-8")
        except (InvalidToken, UnicodeDecodeError) as exc:
            raise CredentialDecryptionError from exc
