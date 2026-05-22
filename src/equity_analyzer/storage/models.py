"""
SQLAlchemy database models for the Indian Equity Analyzer.

Provides models for storing stock data, financial metrics, analysis results,
and raw fetch provenance.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Generator

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Session,
    relationship,
    sessionmaker,
)

from equity_analyzer.config import get_settings


class Base(DeclarativeBase):
    """Base class for all database models."""
    pass


class Stock(Base):
    """Stock master data."""
    
    __tablename__ = "stocks"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    ticker = Column(String(50), unique=True, nullable=False, index=True)
    company_name = Column(String(255), nullable=False)
    isin = Column(String(20), unique=True, nullable=True)
    bse_code = Column(String(20), nullable=True)
    nse_symbol = Column(String(50), nullable=True)
    sector = Column(String(100), nullable=True)
    industry = Column(String(100), nullable=True)
    market_cap = Column(Float, nullable=True)
    market_cap_category = Column(String(20), nullable=True)  # Large/Mid/Small
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    financial_data = relationship("FinancialData", back_populates="stock", cascade="all, delete-orphan")
    price_data = relationship("PriceData", back_populates="stock", cascade="all, delete-orphan")
    analysis_results = relationship("AnalysisResult", back_populates="stock", cascade="all, delete-orphan")
    raw_fetches = relationship("RawFetch", back_populates="stock", cascade="all, delete-orphan")
    
    __table_args__ = (
        Index("idx_stock_sector", "sector"),
        Index("idx_stock_industry", "industry"),
        Index("idx_stock_market_cap", "market_cap"),
    )
    
    def __repr__(self) -> str:
        return f"<Stock(ticker={self.ticker}, company_name={self.company_name})>"


class FinancialData(Base):
    """Financial statements and metrics for a stock."""
    
    __tablename__ = "financial_data"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_id = Column(Integer, ForeignKey("stocks.id"), nullable=False)
    fiscal_year = Column(Integer, nullable=False)
    fiscal_quarter = Column(Integer, nullable=True)  # None for annual
    period_type = Column(String(20), default="annual")  # annual, quarterly, ttm
    
    # Income Statement
    revenue = Column(Float, nullable=True)
    ebitda = Column(Float, nullable=True)
    ebit = Column(Float, nullable=True)
    net_profit = Column(Float, nullable=True)
    eps = Column(Float, nullable=True)
    
    # Balance Sheet
    total_assets = Column(Float, nullable=True)
    total_liabilities = Column(Float, nullable=True)
    total_equity = Column(Float, nullable=True)
    total_debt = Column(Float, nullable=True)
    cash_and_equivalents = Column(Float, nullable=True)
    working_capital = Column(Float, nullable=True)
    
    # Cash Flow
    cfo = Column(Float, nullable=True)  # Cash from Operations
    cfi = Column(Float, nullable=True)  # Cash from Investing
    cff = Column(Float, nullable=True)  # Cash from Financing
    capex = Column(Float, nullable=True)
    fcf = Column(Float, nullable=True)  # Free Cash Flow
    
    # Ratios
    roe = Column(Float, nullable=True)
    roce = Column(Float, nullable=True)
    roic = Column(Float, nullable=True)
    roa = Column(Float, nullable=True)
    ebitda_margin = Column(Float, nullable=True)
    net_margin = Column(Float, nullable=True)
    asset_turnover = Column(Float, nullable=True)
    debt_to_equity = Column(Float, nullable=True)
    current_ratio = Column(Float, nullable=True)
    interest_coverage = Column(Float, nullable=True)
    
    # Ownership
    promoter_holding = Column(Float, nullable=True)
    promoter_pledge = Column(Float, nullable=True)
    fii_holding = Column(Float, nullable=True)
    dii_holding = Column(Float, nullable=True)
    
    # Provenance
    raw_fetch_id = Column(Integer, ForeignKey("raw_fetches.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    stock = relationship("Stock", back_populates="financial_data")
    raw_fetch = relationship("RawFetch")
    
    __table_args__ = (
        Index("idx_financial_stock_year", "stock_id", "fiscal_year"),
        Index("idx_financial_period", "period_type"),
    )
    
    def __repr__(self) -> str:
        return f"<FinancialData(stock_id={self.stock_id}, year={self.fiscal_year})>"


class PriceData(Base):
    """Historical price data for a stock."""
    
    __tablename__ = "price_data"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_id = Column(Integer, ForeignKey("stocks.id"), nullable=False)
    date = Column(DateTime, nullable=False)
    
    open = Column(Float, nullable=True)
    high = Column(Float, nullable=True)
    low = Column(Float, nullable=True)
    close = Column(Float, nullable=False)
    adj_close = Column(Float, nullable=True)
    volume = Column(Float, nullable=True)
    
    # Provenance
    raw_fetch_id = Column(Integer, ForeignKey("raw_fetches.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    stock = relationship("Stock", back_populates="price_data")
    raw_fetch = relationship("RawFetch")
    
    __table_args__ = (
        Index("idx_price_stock_date", "stock_id", "date"),
    )
    
    def __repr__(self) -> str:
        return f"<PriceData(stock_id={self.stock_id}, date={self.date}, close={self.close})>"


class RawFetch(Base):
    """
    Immutable record of raw data fetches with full provenance.
    
    Every piece of data in the system should be traceable back to a raw fetch.
    """
    
    __tablename__ = "raw_fetches"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_id = Column(Integer, ForeignKey("stocks.id"), nullable=True)
    
    # Source identification
    source_name = Column(String(50), nullable=False)  # nse, bse, yahoo, screener, etc.
    source_url = Column(Text, nullable=True)
    
    # Compliance
    terms_checked = Column(Boolean, default=True)
    robots_respected = Column(Boolean, default=True)
    
    # Fetch metadata
    fetched_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    fetch_duration_ms = Column(Integer, nullable=True)
    http_status = Column(Integer, nullable=True)
    success = Column(Boolean, default=True)
    error_message = Column(Text, nullable=True)
    
    # Raw data storage
    raw_file_path = Column(Text, nullable=True)  # Path to immutable raw file
    raw_content_hash = Column(String(64), nullable=True)  # SHA256 hash
    content_type = Column(String(50), nullable=True)  # json, html, csv
    byte_size = Column(Integer, nullable=True)
    
    # Extraction info
    parser_version = Column(String(20), nullable=True)
    extraction_snippet = Column(Text, nullable=True)  # First 1000 chars or key excerpt
    
    # Relationships
    stock = relationship("Stock", back_populates="raw_fetches")
    
    __table_args__ = (
        Index("idx_raw_fetch_source", "source_name"),
        Index("idx_raw_fetch_time", "fetched_at"),
        Index("idx_raw_fetch_stock", "stock_id"),
    )
    
    def __repr__(self) -> str:
        return f"<RawFetch(source={self.source_name}, fetched_at={self.fetched_at})>"


class AnalysisResult(Base):
    """
    Complete analysis results for a stock including all pillar scores.
    
    This is the main output table containing the Combined Investment Score
    and all supporting data.
    """
    
    __tablename__ = "analysis_results"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_id = Column(Integer, ForeignKey("stocks.id"), nullable=False)
    analysis_date = Column(DateTime, default=datetime.utcnow, nullable=False)
    analysis_version = Column(String(20), default="1.0.0")
    
    # Combined Score
    combined_score = Column(Float, nullable=False)
    
    # Pillar Scores (0-100)
    fundamental_score = Column(Float, nullable=True)
    competitive_score = Column(Float, nullable=True)
    risk_score = Column(Float, nullable=True)
    valuation_score = Column(Float, nullable=True)
    forecast_score = Column(Float, nullable=True)
    
    # Data Quality
    data_completeness = Column(Float, nullable=True)  # 0-100
    data_confidence = Column(String(10), nullable=True)  # HIGH, MEDIUM, LOW
    
    # Rating
    rating_category = Column(String(20), nullable=True)  # Strong Buy, Buy, Hold, etc.
    rating_emoji = Column(String(20), nullable=True)
    
    # Valuation
    fair_value = Column(Float, nullable=True)
    current_price = Column(Float, nullable=True)
    upside_pct = Column(Float, nullable=True)
    
    # Detailed breakdown (JSON)
    fundamental_breakdown = Column(Text, nullable=True)  # JSON
    competitive_breakdown = Column(Text, nullable=True)  # JSON
    risk_breakdown = Column(Text, nullable=True)  # JSON
    valuation_breakdown = Column(Text, nullable=True)  # JSON
    forecast_breakdown = Column(Text, nullable=True)  # JSON
    
    # Qualitative
    rationale = Column(Text, nullable=True)
    top_positives = Column(Text, nullable=True)  # JSON array
    top_risks = Column(Text, nullable=True)  # JSON array
    key_assumptions = Column(Text, nullable=True)  # JSON array
    
    # Peer info
    peer_list = Column(Text, nullable=True)  # JSON array of tickers
    peer_fallback_used = Column(Boolean, default=False)
    
    # AI Summary
    ai_summary = Column(Text, nullable=True)
    ai_evidence = Column(Text, nullable=True)  # JSON array
    
    # Data gaps
    data_gaps = Column(Text, nullable=True)  # JSON array of missing items
    imputation_flags = Column(Text, nullable=True)  # JSON
    
    # Flags
    requires_human_review = Column(Boolean, default=False)
    review_reason = Column(Text, nullable=True)
    
    # Relationships
    stock = relationship("Stock", back_populates="analysis_results")
    
    __table_args__ = (
        Index("idx_analysis_stock_date", "stock_id", "analysis_date"),
        Index("idx_analysis_score", "combined_score"),
        Index("idx_analysis_rating", "rating_category"),
    )
    
    def get_fundamental_breakdown(self) -> dict[str, Any]:
        """Parse fundamental breakdown JSON."""
        return json.loads(self.fundamental_breakdown) if self.fundamental_breakdown else {}
    
    def get_competitive_breakdown(self) -> dict[str, Any]:
        """Parse competitive breakdown JSON."""
        return json.loads(self.competitive_breakdown) if self.competitive_breakdown else {}
    
    def get_risk_breakdown(self) -> dict[str, Any]:
        """Parse risk breakdown JSON."""
        return json.loads(self.risk_breakdown) if self.risk_breakdown else {}
    
    def get_valuation_breakdown(self) -> dict[str, Any]:
        """Parse valuation breakdown JSON."""
        return json.loads(self.valuation_breakdown) if self.valuation_breakdown else {}
    
    def get_forecast_breakdown(self) -> dict[str, Any]:
        """Parse forecast breakdown JSON."""
        return json.loads(self.forecast_breakdown) if self.forecast_breakdown else {}
    
    def __repr__(self) -> str:
        return f"<AnalysisResult(stock_id={self.stock_id}, score={self.combined_score})>"


class LLMAuditLog(Base):
    """Audit log for all LLM/Gemini API calls."""
    
    __tablename__ = "llm_audit_log"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_id = Column(Integer, ForeignKey("stocks.id"), nullable=True)
    
    # Request
    prompt = Column(Text, nullable=False)
    sanitized_input = Column(Text, nullable=True)
    model = Column(String(50), nullable=False)
    
    # Response
    raw_response = Column(Text, nullable=True)
    parsed_response = Column(Text, nullable=True)  # JSON
    
    # Metadata
    called_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    response_time_ms = Column(Integer, nullable=True)
    tokens_used = Column(Integer, nullable=True)
    success = Column(Boolean, default=True)
    error_message = Column(Text, nullable=True)
    
    __table_args__ = (
        Index("idx_llm_log_stock", "stock_id"),
        Index("idx_llm_log_time", "called_at"),
    )
    
    def __repr__(self) -> str:
        return f"<LLMAuditLog(id={self.id}, called_at={self.called_at})>"


class SavedScreen(Base):
    """User-saved screening filters."""
    
    __tablename__ = "saved_screens"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    filters = Column(Text, nullable=False)  # JSON
    created_at = Column(DateTime, default=datetime.utcnow)
    last_run_at = Column(DateTime, nullable=True)
    
    def get_filters(self) -> dict[str, Any]:
        """Parse filters JSON."""
        return json.loads(self.filters) if self.filters else {}
    
    def __repr__(self) -> str:
        return f"<SavedScreen(name={self.name})>"


# Database engine singleton
_engine = None
_SessionLocal = None


def create_database(db_path: str | None = None) -> None:
    """Create the database and all tables."""
    global _engine, _SessionLocal
    
    if db_path is None:
        settings = get_settings()
        db_path = settings.storage.database_path
    
    # Ensure directory exists
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    
    _engine = create_engine(
        f"sqlite:///{db_path}",
        echo=False,
        connect_args={"check_same_thread": False},
    )
    
    # Enable foreign keys for SQLite
    @event.listens_for(_engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
    
    Base.metadata.create_all(_engine)
    _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine)


def get_session() -> Generator[Session, None, None]:
    """Get a database session."""
    global _SessionLocal
    
    if _SessionLocal is None:
        create_database()
    
    session = _SessionLocal()
    try:
        yield session
    finally:
        session.close()


def get_engine():
    """Get the database engine."""
    global _engine
    if _engine is None:
        create_database()
    return _engine


class _EngineProxy:
    """Lazy proxy for engine to allow 'from models import engine'."""
    def __getattr__(self, name):
        return getattr(get_engine(), name)
    
    def __bool__(self):
        return get_engine() is not None


# Engine proxy for direct import
engine = _EngineProxy()
