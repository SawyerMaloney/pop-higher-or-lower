from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# --- semantic scalar types ---------------------------------------------------
# Bare ints/strings carry meaning in this app (which country, which attempt,
# which visitor); alias them once with their constraints instead of passing
# untyped primitives around.
CountryId = Annotated[int, Field(gt=0)]
AttemptId = Annotated[int, Field(gt=0)]
VisitorId = Annotated[str, Field(min_length=1, max_length=64)]
SessionId = Annotated[str, Field(min_length=1, max_length=64)]
ThemeSlug = Annotated[str, Field(pattern=r"^[a-z0-9-]+$")]


class CountryPair(BaseModel):
    """A two-country pairing by id (slot order matters for display)."""

    model_config = ConfigDict(frozen=True)

    country_a_id: CountryId
    country_b_id: CountryId

    @model_validator(mode="after")
    def _distinct_countries(self):
        if self.country_a_id == self.country_b_id:
            raise ValueError("a pair needs two different countries")
        return self


class ScoreCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    player_name: str = Field(min_length=1, max_length=100)
    streak: int = Field(ge=0)
    session_id: SessionId | None = None
    visitor_id: VisitorId | None = None
    set_slug: str | None = None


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
    set_slug: str = "world"
    created_at: datetime

    @field_validator("set_slug", mode="before")
    @classmethod
    def _set_slug_world_if_null(cls, v: object) -> object:
        return v or "world"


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
    selected_country_id: CountryId
    other_country_id: CountryId
    selected_rounds_on_screen: int = Field(default=0, ge=0)
    other_rounds_on_screen: int = Field(default=0, ge=0)
    session_id: SessionId | None = None
    visitor_id: VisitorId | None = None
    streak_before: int = Field(default=0, ge=0)
    set_slug: str | None = None


class GuessResponse(BaseModel):
    correct: bool
    selected: CountryReveal
    other: CountryReveal
    score: int = 0
    finished: bool = False
    perfect: bool = False
    next_pair: list[CountryPublic] | None = None


class StartResponse(BaseModel):
    session_id: str
    countries: list[CountryPublic]


class SetRead(BaseModel):
    slug: str
    label: str
    country_count: int


class TelemetryCreate(BaseModel):
    event_type: Literal["page_viewed", "session_ended", "client_error"]
    session_id: SessionId | None = None
    visitor_id: VisitorId | None = None
    details: dict[str, Any] | None = None


# --- daily mode ------------------------------------------------------------


class DailyThemePublic(BaseModel):
    slug: ThemeSlug
    title: str
    blurb: str
    pair_count: int = Field(ge=0)
    country_count: int = Field(ge=0)


class DailyStartRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    visitor_id: VisitorId
    session_id: SessionId | None = None


class DailyStartResponse(BaseModel):
    attempt_id: AttemptId
    session_id: str
    eastern_date: date
    theme: DailyThemePublic
    ranked: bool
    pair_index: int = Field(ge=0)
    total_pairs: int = Field(ge=0)
    slots: list[CountryPublic]


class DailyGuessRequest(BaseModel):
    attempt_id: AttemptId
    visitor_id: VisitorId
    selected_country_id: CountryId


class DailyGuessResponse(BaseModel):
    correct: bool
    selected: CountryReveal
    other: CountryReveal
    score: int = Field(ge=0)
    total_pairs: int = Field(ge=0)
    pair_index: int = Field(ge=0)
    next_pair: list[CountryPublic] | None = None
    finished: bool = False
    perfect: bool = False
    ranked: bool = False
    rank: int | None = None
    # Ranked attempts only, on the finishing guess: percentage (0-100) of
    # today's other finished ranked attempts with a worse run (fewer
    # correct pairs, or same correct count but slower). None when there
    # are no other finished ranked attempts to compare against.
    better_than_pct: int | None = Field(default=None, ge=0, le=100)
    # Seconds from attempt start to the finishing guess; None until finished.
    duration_seconds: float | None = None


class DailyAttemptSummary(BaseModel):
    attempt_id: AttemptId
    status: Literal["in_progress", "lost", "perfect"]
    correct_count: int = Field(ge=0)
    total_pairs: int = Field(ge=0)
    ranked: bool = False
    rank: int | None = None


class DailyStatusResponse(BaseModel):
    available: bool
    eastern_date: date
    theme: DailyThemePublic | None = None
    attempt: DailyAttemptSummary | None = None


class DailyNameRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    visitor_id: VisitorId
    player_name: str = Field(min_length=1, max_length=100)


class DailyNameResponse(BaseModel):
    attempt_id: AttemptId
    player_name: str
    rank: int | None = None


class DailyLeaderboardEntry(BaseModel):
    attempt_id: AttemptId
    player_name: str | None = None
    correct_count: int = Field(ge=0)
    total_pairs: int = Field(ge=0)
    duration_seconds: float = Field(ge=0)
    finished_at: datetime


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
