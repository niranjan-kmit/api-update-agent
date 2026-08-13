import time
import pytest
import jwt as pyjwt
from src.auth.jwt_manager import JWTManager

def test_create_and_verify_token_round_trip():
    manager = JWTManager(secret="test-secret")
    token = manager.create_token(subject="system", scopes=["repo:read"])

    payload = manager.verify_token(token)
    assert payload["sub"] == "system"
    assert payload["scopes"] == ["repo:read"]

def test_expired_token_raises():
    manager = JWTManager(secret="test-secret", token_expiry_minutes=-1)
    token = manager.create_token(subject="system", scopes=[])

    with pytest.raises(pyjwt.ExpiredSignatureError):
        manager.verify_token(token)

def test_tampered_token_raises():
    manager = JWTManager(secret="test-secret")
    token = manager.create_token(subject="system", scopes=[])
    # Flip a character in the middle of the token rather than the last one:
    # the final base64url character of a SHA-256 HMAC signature encodes 4
    # content bits plus 2 unused padding bits, so tampering it can land on
    # those padding bits and leave the decoded signature bytes unchanged,
    # making the test flaky depending on the token's random content (jti).
    middle = len(token) // 2
    tampered = token[:middle] + ("A" if token[middle] != "A" else "B") + token[middle + 1:]

    with pytest.raises(pyjwt.InvalidTokenError):
        manager.verify_token(tampered)
