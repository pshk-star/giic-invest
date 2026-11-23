"""Modelos ORM. Persisten la cartera, operaciones, dividendos y ajustes del usuario."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (Date, DateTime, Float, ForeignKey, Integer, String,
                        Text, UniqueConstraint, LargeBinary, func)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class InstrumentRow(Base):
    __tablename__ = "instruments"

    ticker: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    asset_class: Mapped[str] = mapped_column(String(16), default="equity")  # equity|etf|cash
    exchange: Mapped[str] = mapped_column(String(16), default="US")
    country: Mapped[str] = mapped_column(String(8), default="US")
    sector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD")


class PositionRow(Base):
    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("instruments.ticker"), index=True)
    quantity: Mapped[float] = mapped_column(Float, default=0.0)
    avg_cost: Mapped[float] = mapped_column(Float, default=0.0)
    opened_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    instrument: Mapped[InstrumentRow] = relationship(lazy="joined")


class TransactionRow(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("instruments.ticker"), index=True)
    side: Mapped[str] = mapped_column(String(4))  # buy|sell
    quantity: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    fees: Mapped[float] = mapped_column(Float, default=0.0)
    executed_at: Mapped[date] = mapped_column(Date)


class DividendRow(Base):
    __tablename__ = "dividends"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("instruments.ticker"), index=True)
    amount: Mapped[float] = mapped_column(Float)
    paid_at: Mapped[date] = mapped_column(Date)


class UserRow(Base):
    """Usuario de la plataforma. Autenticación obligatoria para toda la API."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PriceBarRow(Base):
    """Caché incremental de precios diarios ajustados por instrumento."""
    __tablename__ = "price_bars"
    __table_args__ = (UniqueConstraint("ticker", "bar_date", name="uix_ticker_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    bar_date: Mapped[date] = mapped_column(Date, index=True)
    close: Mapped[float] = mapped_column(Float)


class FundamentalsCacheRow(Base):
    """Caché de fundamentales (payload JSON) con marca de actualización."""
    __tablename__ = "fundamentals_cache"

    ticker: Mapped[str] = mapped_column(String(32), primary_key=True)
    payload_json: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SettingsRow(Base):
    """Fila única (id=1) con las restricciones y parámetros del inversor."""
    __tablename__ = "portfolio_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    base_currency: Mapped[str] = mapped_column(String(8), default="USD")
    capital_available: Mapped[float] = mapped_column(Float, default=0.0)
    monthly_contribution: Mapped[float] = mapped_column(Float, default=0.0)
    risk_tolerance: Mapped[str] = mapped_column(String(16), default="moderate")
    horizon_years: Mapped[float] = mapped_column(Float, default=15.0)
    max_weight_per_asset: Mapped[float] = mapped_column(Float, default=0.25)
    max_weight_per_sector: Mapped[float] = mapped_column(Float, default=0.40)
    min_cash: Mapped[float] = mapped_column(Float, default=0.0)


class FinancialResearchSourceRow(Base):
    """Original public document, content addressed. Used by the local verification API."""
    __tablename__ = "financial_research_sources"
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    url: Mapped[str] = mapped_column(Text)
    captured_at: Mapped[datetime] = mapped_column(DateTime)
    media_type: Mapped[str] = mapped_column(String(80))
    content: Mapped[bytes] = mapped_column(LargeBinary)


class FinancialResearchSnapshotRow(Base):
    """Append-only research artifact; never a governing full-universe publication."""
    __tablename__ = "financial_research_snapshots"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ResearchWorkspacePositionRow(Base):
    """User-declared local research positions. Never brokerage execution."""
    __tablename__ = "research_workspace_positions"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32), primary_key=True)
    quantity: Mapped[float] = mapped_column(Float)
    average_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    declared_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ResearchWorkspaceAccountRow(Base):
    __tablename__ = "research_workspace_accounts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    cash_usd: Mapped[float | None] = mapped_column(Float, nullable=True)


class ResearchWorkspaceHypothesisRow(Base):
    """Private diagnostic hypotheses; never governing or actionable valuations."""
    __tablename__ = "research_workspace_hypotheses"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("financial_research_snapshots.id"))
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ResearchBatchRow(Base):
    """Durable local research queue, separate from governed valuation publications."""
    __tablename__ = "research_batches"
    id: Mapped[str] = mapped_column(String(36),primary_key=True)
    requested_json: Mapped[str] = mapped_column(Text)
    as_of: Mapped[str] = mapped_column(String(10))
    force: Mapped[int] = mapped_column(Integer,default=0)
    status: Mapped[str] = mapped_column(String(24),default="queued",index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime,server_default=func.now())


class ResearchTaskRow(Base):
    __tablename__ = "research_tasks"
    batch_id: Mapped[str] = mapped_column(ForeignKey("research_batches.id"),primary_key=True)
    ticker: Mapped[str] = mapped_column(String(32),primary_key=True)
    status: Mapped[str] = mapped_column(String(24),default="queued",index=True)
    attempts: Mapped[int] = mapped_column(Integer,default=0)
    lease_until: Mapped[float | None] = mapped_column(Float,nullable=True)
    result_json: Mapped[str | None] = mapped_column(Text,nullable=True)
    error: Mapped[str | None] = mapped_column(Text,nullable=True)


class ResearchUniverseEntryRow(Base):
    __tablename__ = "research_universe_entries"
    ticker: Mapped[str] = mapped_column(String(32),primary_key=True)
    active_batch_id: Mapped[str] = mapped_column(ForeignKey("research_batches.id"))
    status: Mapped[str] = mapped_column(String(24),default="queued")
    snapshot_id: Mapped[str | None] = mapped_column(ForeignKey("financial_research_snapshots.id"),nullable=True)
    assessment_json: Mapped[str | None] = mapped_column(Text,nullable=True)
    catalog_json: Mapped[str | None] = mapped_column(Text,nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime,server_default=func.now())
