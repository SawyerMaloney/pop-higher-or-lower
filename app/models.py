from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Integer, String, func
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
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )

    player: Mapped["Player"] = relationship(back_populates="scores")
    events: Mapped[list["Event"]] = relationship(back_populates="score")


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
