from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ScoreCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    player_name: str = Field(min_length=1, max_length=100)
    streak: int = Field(ge=0)
    session_id: str | None = Field(default=None, max_length=64)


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


class CountryPublic(BaseModel):
    """A country as shown before a guess — population deliberately absent."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    flag_file_path: str


class CountryReveal(CountryPublic):
    """A country after a guess, with its population revealed."""

    population: int


class GuessRequest(BaseModel):
    selected_country_id: int
    other_country_id: int
    selected_rounds_on_screen: int = Field(default=0, ge=0)
    other_rounds_on_screen: int = Field(default=0, ge=0)
    session_id: str | None = Field(default=None, max_length=64)
    streak_before: int = Field(default=0, ge=0)


class GuessResponse(BaseModel):
    correct: bool
    selected: CountryReveal
    other: CountryReveal
    replacement: CountryPublic | None
    replaced_country_id: int | None = None


class StartResponse(BaseModel):
    session_id: str
    countries: list[CountryPublic]


class TelemetryCreate(BaseModel):
    event_type: Literal["page_viewed", "session_ended", "client_error"]
    session_id: str | None = Field(default=None, max_length=64)
    details: dict[str, Any] | None = None


class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    created_at: datetime
    session_id: str | None
    player_id: int | None
    score_id: int | None
    streak: int | None
    details: dict[str, Any] | None
