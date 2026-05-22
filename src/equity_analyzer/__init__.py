"""
Indian Equity Analyzer - Five-Pillar Fundamental Analysis System

A comprehensive equity analysis system for Indian NIFTY 500 stocks 
using deterministic scoring, multi-source data aggregation, and 
controlled AI enhancement.

Usage:
    CLI: equity-analyzer analyze RELIANCE
    API: uvicorn equity_analyzer.api.app:app
    Python: from equity_analyzer import AnalysisPipeline
"""

__version__ = "1.0.0"
__author__ = "Indian Equity Analyzer Team"

# Core orchestration
from equity_analyzer.orchestration.pipeline import AnalysisPipeline
from equity_analyzer.orchestration.batch_processor import BatchProcessor
from equity_analyzer.orchestration.data_fetcher import DataFetcher

# Configuration
from equity_analyzer.config import get_settings, Settings

# Analysis engines
from equity_analyzer.analysis import (
    FundamentalAnalyzer,
    CompetitiveAnalyzer,
    RiskAnalyzer,
    ValuationAnalyzer,
    ForecastingAnalyzer,
)

# Scoring
from equity_analyzer.scoring import (
    CombinedScoreCalculator,
    DataQualityAssessor,
    Scorer,
)

# Ranking
from equity_analyzer.ranking import (
    LeaderboardGenerator,
    RatingAssigner,
)

# Screening
from equity_analyzer.screening import (
    ScreeningEngine,
    ScreenPresets,
)

# Features
from equity_analyzer.features import (
    DerivedMetricsCalculator,
    PeerSelector,
)

__all__ = [
    # Version
    "__version__",
    
    # Core
    "AnalysisPipeline",
    "BatchProcessor",
    "DataFetcher",
    
    # Config
    "get_settings",
    "Settings",
    
    # Analysis
    "FundamentalAnalyzer",
    "CompetitiveAnalyzer",
    "RiskAnalyzer",
    "ValuationAnalyzer",
    "ForecastingAnalyzer",
    
    # Scoring
    "CombinedScoreCalculator",
    "DataQualityAssessor",
    "Scorer",
    
    # Ranking
    "LeaderboardGenerator",
    "RatingAssigner",
    
    # Screening
    "ScreeningEngine",
    "ScreenPresets",
    
    # Features
    "DerivedMetricsCalculator",
    "PeerSelector",
]
