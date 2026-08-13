import hashlib
import hmac

class WebhookSecurity:
    def verify(self, secret: str, payload: bytes, signature_header: str) -> bool:
        if not signature_header or not signature_header.startswith("sha256="):
            return False

        expected_digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        expected_header = f"sha256={expected_digest}"

        return hmac.compare_digest(expected_header, signature_header)
