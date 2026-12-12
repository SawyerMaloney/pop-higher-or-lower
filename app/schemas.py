from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ScoreCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    player_name: str = Field(min_length=1, max_length=100)
    streak: int = Field(ge=0)


class PlayerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime


class ScoreRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    player_id: int
    player: PlayerRead
    streak: int
    created_at: datetime
