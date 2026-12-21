from pydantic import BaseModel
from typing import Optional


class UserProfile(BaseModel):
    name: str
    current_location: str
    preferences: str
    budget: Optional[str] = None
    available_time: Optional[str] = None