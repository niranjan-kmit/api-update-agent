import uuid
from datetime import datetime, timedelta, timezone
import jwt

class JWTManager:
    def __init__(self, secret: str, token_expiry_minutes: int = 60):
        self.secret = secret
        self.token_expiry_minutes = token_expiry_minutes

    def create_token(self, subject: str, scopes: list[str]) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            "sub": subject,
            "scopes": scopes,
            "iat": now,
            "exp": now + timedelta(minutes=self.token_expiry_minutes),
            "jti": str(uuid.uuid4()),
        }
        return jwt.encode(payload, self.secret, algorithm="HS256")

    def verify_token(self, token: str) -> dict:
        return jwt.decode(token, self.secret, algorithms=["HS256"])
