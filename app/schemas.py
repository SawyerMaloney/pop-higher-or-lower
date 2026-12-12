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


class GuessResponse(BaseModel):
    correct: bool
    selected: CountryReveal
    other: CountryReveal
    replacement: CountryPublic | None
    replaced_country_id: int | None = None
