"""Alerts and analyst verdicts. SQLite by default; set DATABASE_URL to use another database."""
import datetime as dt
import os
from pathlib import Path

from sqlalchemy import JSON, BigInteger, DateTime, Float, Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

URL = os.environ.get("DATABASE_URL", f"sqlite:///{Path(__file__).resolve().parent / 'finshield.db'}")
engine = create_engine(URL)
Session = sessionmaker(engine, expire_on_commit=False)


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

    def row(self):
        return {"id": self.id, "transaction_id": self.transaction_id, "bank": self.bank, "step": self.step,
                "risk": self.risk, "decision": self.decision, "verdict": self.verdict}


Base.metadata.create_all(engine)
