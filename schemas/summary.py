from pydantic import BaseModel, field_validator
from typing import List

class SummaryOutput(BaseModel):
    bullet_points: List[str]

    @field_validator("bullet_points")
    @classmethod
    def must_have_three(cls, v: List[str]) -> List[str]:
        if len(v) != 3:
            raise ValueError(f"Expected exactly 3 bullet points, got {len(v)}")
        return v