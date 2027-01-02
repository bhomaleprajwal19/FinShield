"""Alerts and analyst verdicts. SQLite by default; set DATABASE_URL to use another database."""
import datetime as dt
import os
from pathlib import Path

from sqlalchemy import JSON, BigInteger, DateTime, Float, Integer, String, Text, create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

URL = os.environ.get("DATABASE_URL", f"sqlite:///{Path(__file__).resolve().parent / 'finshield.db'}")
engine = create_engine(URL)
Session = sessionmaker(engine, expire_on_commit=False)


def iso_utc(value):
    if value is None:
        return None
    return (value.replace(tzinfo=dt.timezone.utc) if value.tzinfo is None else value.astimezone(dt.timezone.utc)).isoformat()


class Base(DeclarativeBase):
    pass


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    bank: Mapped[str] = mapped_column(String(40))
    step: Mapped[int] = mapped_column(Integer)
    risk: Mapped[float] = mapped_column(Float)
    decision: Mapped[str] = mapped_column(String(10))
    details: Mapped[dict] = mapped_column(JSON)
    verdict: Mapped[str | None] = mapped_column(String(10), default=None)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=lambda: dt.datetime.now(dt.timezone.utc))
    investigation_status: Mapped[str] = mapped_column(String(40), default="Pending Review", nullable=False)
    analyst: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    verified_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    cleared_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    def row(self):
        return {"id": self.id, "transaction_id": self.transaction_id, "bank": self.bank, "step": self.step,
                "risk": self.risk, "decision": self.decision, "verdict": self.verdict,
                "investigation_status": self.investigation_status, "analyst": self.analyst,
                "decision_reason": self.decision_reason,
                "verified_at": iso_utc(self.verified_at),
                "verified_by": self.verified_by,
                "feedback_eligible": bool(self.verdict and self.verified_at),
                "cleared_at": iso_utc(self.cleared_at),
                "history": self.history or [], "report": self.report}


Base.metadata.create_all(engine)

# SQLite's create_all does not add columns to existing tables. Keep this small
# idempotent migration here so existing alert databases continue to work.
with engine.begin() as connection:
    existing = {column["name"] for column in inspect(engine).get_columns("alerts")}
    additions = {
        "investigation_status": "VARCHAR(40) NOT NULL DEFAULT 'Pending Review'",
        "analyst": "VARCHAR(120)",
        "decision_reason": "TEXT",
        "verified_at": "DATETIME",
        "verified_by": "VARCHAR(120)",
        "history": "JSON NOT NULL DEFAULT '[]'",
        "report": "JSON",
        "cleared_at": "DATETIME",
    }
    for name, declaration in additions.items():
        if name not in existing:
            connection.exec_driver_sql(f"ALTER TABLE alerts ADD COLUMN {name} {declaration}")
