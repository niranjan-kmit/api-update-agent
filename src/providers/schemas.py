from pydantic import BaseModel


class ChangeEvent(BaseModel):
    provider: str
    event_id: str
    change_type: str
    api_construct: str
    old_pattern: str
    new_pattern: str
    description: str
    raw_payload: dict
