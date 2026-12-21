from pydantic import BaseModel
from typing import List, Optional


class TravelPlan(BaseModel):
    user_name: str
    destination: str
    activities: List[str]
    accommodation: str
    transportation: str
    estimated_budget: str
    travel_dates: Optional[str] = None
    notes: Optional[str] = None