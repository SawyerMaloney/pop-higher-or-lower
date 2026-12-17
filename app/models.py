from datetime import datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Country(Base):
    __tablename__ = "countries"
    __table_args__ = (
        CheckConstraint("population > 0", name="ck_countries_population_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    population: Mapped[int] = mapped_column(Integer, nullable=False)
    flag_file_path: Mapped[str] = mapped_column(String(255), nullable=False)
    continent: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    # Land area for the Africa game (ranked largest->smallest); NULL for
    # countries outside that game.
    area_km2: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    africa_hint: Mapped["AfricaHint | None"] = relationship(
        back_populates="country", cascade="all, delete-orphan", uselist=False
    )


class AfricaHint(Base):
    """Hint card fields for one African country in the Africa game.

    Seeded from africa_hints.json (repo root). neighbors_a/neighbors_b
    are the country's African neighbors split in half (either may be
    empty: single-neighbor countries leave b empty, island nations
    leave both empty and use `nearest` instead).
    """

    __tablename__ = "africa_hints"

    country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.id", ondelete="CASCADE"), primary_key=True
    )
    region: Mapped[str] = mapped_column(String(32), nullable=False)
    geography: Mapped[str] = mapped_column(String(255), nullable=False)
    neighbors_a: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    neighbors_b: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    nearest: Mapped[list | None] = mapped_column(JSON, nullable=True)

    country: Mapped["Country"] = relationship(back_populates="africa_hint")


class AfricaGame(Base):
    """One Africa-game run. `game_id` is the UUID handle the frontend
    stores; all progress state lives here + africa_guesses so the
    frontend can bootstrap from GET status alone."""

    __tablename__ = "africa_games"
    __table_args__ = (
        CheckConstraint("hint_level >= 0 AND hint_level <= 4", name="ck_africa_games_hint_level"),
        CheckConstraint("status IN ('in_progress', 'complete')", name="ck_africa_games_status"),
    )

    game_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    visitor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    current_country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.id"), nullable=False, index=True
    )
    hint_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="in_progress")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
    )

    guesses: Mapped[list["AfricaGuess"]] = relationship(
        back_populates="game", cascade="all, delete-orphan"
    )


class AfricaGuess(Base):
    """One submitted guess within an Africa game. Wrong guesses on the
    current target are the step's miss history; correct guesses in
    rank order are the player's progress."""

    __tablename__ = "africa_guesses"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    game_id: Mapped[str] = mapped_column(
        ForeignKey("africa_games.game_id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.id"), nullable=False, index=True
    )
    guessed_country_id: Mapped[int] = mapped_column(
        ForeignKey("countries.id"), nullable=False, index=True
    )
    correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    hint_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp(), index=True
    )

    game: Mapped["AfricaGame"] = relationship(back_populates="guesses")


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )

    scores: Mapped[list["Score"]] = relationship(
        back_populates="player", cascade="all, delete-orphan"
    )
    events: Mapped[list["Event"]] = relationship(back_populates="player")


class Score(Base):
    __tablename__ = "scores"
    __table_args__ = (CheckConstraint("streak >= 0", name="ck_scores_streak_nonnegative"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    player_id: Mapped[int] = mapped_column(
        ForeignKey("players.id", ondelete="CASCADE"), nullable=False, index=True
    )
    streak: Mapped[int] = mapped_column(Integer, nullable=False)
    set_slug: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )

    player: Mapped["Player"] = relationship(back_populates="scores")
    events: Mapped[list["Event"]] = relationship(back_populates="score")


class DailyAttempt(Base):
    """One visitor's run at a day's themed, disjoint country pairs.

    `pairs` is a snapshot: list of {country_a_id, country_b_id} dicts
    (app.schemas.CountryPair) generated when the attempt starts, so a run
    started before Eastern midnight finishes on that day's list.
    `is_ranked` marks the day's one ranked attempt; later starts are practice.
    """

    __tablename__ = "daily_attempts"
    __table_args__ = (
        CheckConstraint("correct_count >= 0", name="ck_daily_attempts_correct_nonnegative"),
        CheckConstraint("current_index >= 0", name="ck_daily_attempts_index_nonnegative"),
        CheckConstraint(
            "status IN ('in_progress', 'lost', 'perfect')",
            name="ck_daily_attempts_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    eastern_date: Mapped[str] = mapped_column(String(10), nullable=False, index=True)  # YYYY-MM-DD (Eastern)
    theme_slug: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    visitor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    is_ranked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    player_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    pairs: Mapped[list] = mapped_column(JSON, nullable=False)
    current_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="in_progress")
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Event(Base):
    """Telemetry/event log row. `details` holds event-specific JSON."""

    __tablename__ = "events"
    __table_args__ = (CheckConstraint("streak IS NULL OR streak >= 0", name="ck_events_streak_nonnegative"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp(), index=True
    )
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id", ondelete="SET NULL"), nullable=True, index=True
    )
    score_id: Mapped[int | None] = mapped_column(
        ForeignKey("scores.id", ondelete="SET NULL"), nullable=True, index=True
    )
    streak: Mapped[int | None] = mapped_column(Integer, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    player: Mapped["Player | None"] = relationship(back_populates="events")
    score: Mapped["Score | None"] = relationship(back_populates="events")
