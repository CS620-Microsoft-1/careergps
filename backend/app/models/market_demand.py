"""Market demand snapshots computed from the job analysis tables (migration b6a6dbe64b1f). Named
MarketDemandRecord because app.schemas.skill_gap_web.MarketDemandSnapshot is the API shape.

snapshot has the shape of app/services/skill_gaps/data/market_snapshot.json and provenance the shape of
market_provenance.json; the API reads the newest row (app/services/skill_gaps/market.py) and falls back
to those files while the table is empty. Rows are written by scripts/build_demand_snapshot.py.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MarketDemandRecord(Base):
    __tablename__ = "market_demand_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"),
                                                   nullable=False, index=True)
    # The replay fingerprint: same rules and same sampled postings give the same value.
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    provenance: Mapped[dict] = mapped_column(JSONB, nullable=False)
