import pytest
from cryptography.fernet import Fernet

from app.auth.security import (
    CredentialCipher,
    SignedPayloadCodec,
    SignedPayloadInvalid,
    pkce_challenge,
    sha256_hex,
)


def test_signed_payload_rejects_tampering_purpose_and_expiry() -> None:
    codec = SignedPayloadCodec("s" * 32)
    token = codec.seal("oauth", {"state": "state-value"}, 60)

    assert codec.open(token, "oauth") == {"state": "state-value"}
    with pytest.raises(SignedPayloadInvalid):
        codec.open(token[:-1] + ("A" if token[-1] != "A" else "B"), "oauth")
    with pytest.raises(SignedPayloadInvalid):
        codec.open(token, "cursor")

    expired = codec.seal("oauth", {"state": "old"}, 0)
    with pytest.raises(SignedPayloadInvalid):
        codec.open(expired, "oauth")


def test_pkce_and_opaque_hash_are_deterministic_without_exposing_input() -> None:
    verifier = "a" * 64
    assert pkce_challenge(verifier) == pkce_challenge(verifier)
    assert verifier not in pkce_challenge(verifier)
    assert sha256_hex("session-secret") != "session-secret"
    assert len(sha256_hex("session-secret")) == 64


def test_credential_cipher_round_trips_without_plaintext_storage() -> None:
    cipher = CredentialCipher(Fernet.generate_key().decode("ascii"))
    ciphertext = cipher.encrypt("ghu_sensitive_marker")

    assert b"ghu_sensitive_marker" not in ciphertext
    assert cipher.decrypt(ciphertext) == "ghu_sensitive_marker"
