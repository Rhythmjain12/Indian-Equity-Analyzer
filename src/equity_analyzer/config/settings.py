"""
Settings management for the Indian Equity Analyzer.

Loads configuration from defaults.yaml and allows environment variable overrides.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings


class DCFSettings(BaseModel):
    """DCF valuation settings."""
    
    horizon_years: int = 10
    terminal_growth_default: float = 0.03
    terminal_growth_min: float = 0.01
    terminal_growth_max: float = 0.035
    wacc_seed: float = 0.09
    equity_risk_premium: float = 0.065
    risk_free_rate_tenor: str = "10Y"


class ForecastSettings(BaseModel):
    """Forecasting settings."""
    
    price_horizon_days: int = 90
    fundamental_horizon_years: int = 3
    models: list[str] = Field(default_factory=lambda: ["arima", "prophet"])
    min_data_points: int = 252
    confidence_threshold: float = 0.7
    max_mape_for_full_score: float = 0.15


class PeerSettings(BaseModel):
    """Peer selection settings."""
    
    min_peers: int = 3
    marketcap_window: tuple[float, float] = (0.5, 5.0)
    marketcap_window_fallback: tuple[float, float] = (0.2, 10.0)


class MarketCapBucketSettings(BaseModel):
    """Market cap bucket thresholds (in Crores INR)."""
    
    large_cap_min: float = 50_000  # >= 50,000 Cr
    mid_cap_min: float = 10_000   # >= 10,000 Cr
    small_cap_min: float = 2_000  # >= 2,000 Cr
    # Anything below small_cap_min is MICRO_CAP


class InvestabilityGateSettings(BaseModel):
    """Hard gates for investability classification."""
    
    min_fundamental_score: float = 45.0
    min_risk_score: float = 55.0
    uninvestable_max_combined_score: float = 40.0


class ValuationEligibilitySettings(BaseModel):
    """Criteria for DCF valuation eligibility."""
    
    max_debt_equity: float = 1.5
    min_interest_coverage: float = 1.5
    max_negative_cfo_years: int = 2  # out of last 3 years
    ineligible_max_valuation_score: float = 35.0
    large_cap_min_valuation_floor: float = 50.0


class WeightSettings(BaseModel):
    """Scoring weight settings."""
    
    fundamental: float = 0.30
    competitive: float = 0.20
    risk: float = 0.20
    valuation: float = 0.20
    forecast: float = 0.10
    
    def validate_sum(self) -> bool:
        """Validate that weights sum to 1.0."""
        total = self.fundamental + self.competitive + self.risk + self.valuation + self.forecast
        return abs(total - 1.0) < 0.001


class RatingConfig(BaseModel):
    """Single rating configuration."""
    
    min: int
    max: int
    emoji: str
    label: str


class RatingSettings(BaseModel):
    """Rating thresholds."""
    
    strong_buy: RatingConfig = RatingConfig(min=80, max=100, emoji="⭐⭐⭐⭐⭐", label="Strong Buy")
    buy: RatingConfig = RatingConfig(min=65, max=79, emoji="⭐⭐⭐⭐", label="Buy")
    hold: RatingConfig = RatingConfig(min=50, max=64, emoji="⭐⭐⭐", label="Hold")
    avoid: RatingConfig = RatingConfig(min=35, max=49, emoji="⭐", label="Avoid")
    high_risk: RatingConfig = RatingConfig(min=0, max=34, emoji="❌", label="High Risk")


class DataConfidenceSettings(BaseModel):
    """Data confidence thresholds."""
    
    high: dict[str, float] = Field(default_factory=lambda: {"min_completeness": 85})
    medium: dict[str, float] = Field(default_factory=lambda: {"min_completeness": 60})
    low: dict[str, float] = Field(default_factory=lambda: {"min_completeness": 0})


class SourceConfig(BaseModel):
    """Single source configuration."""
    
    enabled: bool = True
    priority: int = 1
    rate_limit_per_minute: int = 30
    base_url: str | None = None
    terms_checked: bool = True
    robots_respected: bool = True


class SourceSettings(BaseModel):
    """Data source settings."""
    
    nse: SourceConfig = Field(default_factory=SourceConfig)
    bse: SourceConfig = Field(default_factory=SourceConfig)
    yahoo_finance: SourceConfig = Field(default_factory=SourceConfig)
    screener: SourceConfig = Field(default_factory=SourceConfig)
    rbi: SourceConfig = Field(default_factory=SourceConfig)
    moneycontrol: SourceConfig = Field(default_factory=SourceConfig)


class RetrySettings(BaseModel):
    """Retry configuration."""
    
    max_attempts: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 60.0
    exponential_base: float = 2.0


class CircuitBreakerSettings(BaseModel):
    """Circuit breaker configuration."""
    
    failure_threshold: int = 5
    reset_timeout_seconds: int = 300


class StorageSettings(BaseModel):
    """Storage paths configuration."""
    
    raw_data_dir: str = "data/raw"
    cache_dir: str = "data/cache"
    reports_dir: str = "data/reports"
    database_path: str = "data/equity_analyzer.db"
    full_universe_path: str = "data/cache/market_scan/qualified_tickers_2000cr.json"


class GeminiSettings(BaseModel):
    """Gemini AI configuration."""
    
    model: str = "gemini-2.0-flash"
    max_tokens: int = 2048
    temperature: float = 0.3
    max_calls_per_run: int = 50
    batch_delay_seconds: float = 1.0


class BatchSettings(BaseModel):
    """Batch processing settings."""
    
    checkpoint_interval: int = 10
    timeout_per_stock_seconds: int = 300
    max_workers: int = 4


class PenaltySettings(BaseModel):
    """Penalty configuration for scoring adjustments."""
    
    cfo_accrual_penalty: float = 10.0
    negative_fcf_penalty: float = 15.0
    high_pledge_penalty: float = 20.0
    audit_qualification_penalty: float = 25.0
    low_data_completeness_penalty: float = 10.0


class Settings(BaseSettings):
    """Main settings class for the Indian Equity Analyzer."""
    
    # Core settings
    currency: str = "INR"
    index: str = "NIFTY50"
    timezone: str = "Asia/Kolkata"
    
    # Environment
    environment: str = "development"
    log_level: str = "INFO"
    
    # API Keys
    gemini_api_key: str = ""
    
    # Nested settings
    dcf: DCFSettings = Field(default_factory=DCFSettings)
    forecast: ForecastSettings = Field(default_factory=ForecastSettings)
    peers: PeerSettings = Field(default_factory=PeerSettings)
    weights: WeightSettings = Field(default_factory=WeightSettings)
    ratings: RatingSettings = Field(default_factory=RatingSettings)
    data_confidence: DataConfidenceSettings = Field(default_factory=DataConfidenceSettings)
    sources: SourceSettings = Field(default_factory=SourceSettings)
    retry: RetrySettings = Field(default_factory=RetrySettings)
    circuit_breaker: CircuitBreakerSettings = Field(default_factory=CircuitBreakerSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    gemini: GeminiSettings = Field(default_factory=GeminiSettings)
    batch: BatchSettings = Field(default_factory=BatchSettings)
    penalties: PenaltySettings = Field(default_factory=PenaltySettings)
    market_cap_buckets: MarketCapBucketSettings = Field(default_factory=MarketCapBucketSettings)
    investability_gates: InvestabilityGateSettings = Field(default_factory=InvestabilityGateSettings)
    valuation_eligibility: ValuationEligibilitySettings = Field(default_factory=ValuationEligibilitySettings)
    
    # Required metrics for completeness
    required_metrics: dict[str, list[str]] = Field(default_factory=dict)
    
    # Canonical universe
    canonical_universe: list[str] = Field(default_factory=list)
    
    # Disclaimer
    disclaimer: str = ""
    
    class Config:
        env_prefix = ""
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"
    
    @classmethod
    def from_yaml(cls, yaml_path: Path | str) -> "Settings":
        """Load settings from a YAML file."""
        yaml_path = Path(yaml_path)
        if not yaml_path.exists():
            return cls()
        
        with open(yaml_path, "r") as f:
            yaml_data = yaml.safe_load(f) or {}
        
        # Handle nested configurations
        return cls._parse_yaml_data(yaml_data)
    
    @classmethod
    def _parse_yaml_data(cls, data: dict[str, Any]) -> "Settings":
        """Parse YAML data into Settings object."""
        # Convert list format for marketcap_window to tuple
        if "peers" in data:
            if "marketcap_window" in data["peers"]:
                data["peers"]["marketcap_window"] = tuple(data["peers"]["marketcap_window"])
            if "marketcap_window_fallback" in data["peers"]:
                data["peers"]["marketcap_window_fallback"] = tuple(
                    data["peers"]["marketcap_window_fallback"]
                )
        
        return cls(**data)


def find_project_root() -> Path:
    """Find the project root directory."""
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "defaults.yaml").exists():
            return parent
        if (parent / "pyproject.toml").exists():
            return parent
    return Path.cwd()


@lru_cache
def get_settings() -> Settings:
    """
    Get the application settings.
    
    Loads from defaults.yaml and applies environment variable overrides.
    Results are cached for performance.
    """
    project_root = find_project_root()
    defaults_path = project_root / "defaults.yaml"
    
    # Load from YAML first
    settings = Settings.from_yaml(defaults_path)
    
    # Override with environment variables
    env_gemini_key = os.getenv("GEMINI_API_KEY", "")
    if env_gemini_key:
        settings.gemini_api_key = env_gemini_key
    
    env_log_level = os.getenv("LOG_LEVEL", "")
    if env_log_level:
        settings.log_level = env_log_level
    
    env_environment = os.getenv("ENVIRONMENT", "")
    if env_environment:
        settings.environment = env_environment
    
    return settings


def reload_settings() -> Settings:
    """Force reload settings (clears cache)."""
    get_settings.cache_clear()
    return get_settings()
