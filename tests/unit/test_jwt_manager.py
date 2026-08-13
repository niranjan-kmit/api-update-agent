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
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")

    with pytest.raises(pyjwt.InvalidTokenError):
        manager.verify_token(tampered)
