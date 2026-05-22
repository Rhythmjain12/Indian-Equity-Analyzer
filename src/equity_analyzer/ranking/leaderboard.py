"""
Leaderboard generation for ranked stock analysis.

Primary output of the analysis system.
"""

import json
import logging
from datetime import datetime
from typing import Any

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


class LeaderboardGenerator:
    """
    Generate ranked leaderboards from analysis results.
    
    Produces:
    - Overall leaderboard (sorted by Combined Score)
    - Sector-wise leaderboards
    - Top/Bottom deciles
    - Alternative views (value, quality, low-risk)
    """
    
    def __init__(self):
        self.settings = get_settings()
    
    def generate(
        self,
        analysis_results: list[dict[str, Any]],
        sort_by: str = "combined_score",
        ascending: bool = False,
    ) -> dict[str, Any]:
        """
        Generate a ranked leaderboard from analysis results.
        
        Args:
            analysis_results: List of stock analysis results
            sort_by: Field to sort by
            ascending: Sort order
        
        Returns:
            Leaderboard with rankings and statistics
        """
        if not analysis_results:
            return {
                "leaderboard": [],
                "statistics": {},
                "generated_at": datetime.utcnow().isoformat() + "Z",
            }
        
        # Sort results
        sorted_results = sorted(
            analysis_results,
            key=lambda x: x.get(sort_by, 0) or 0,
            reverse=not ascending,
        )
        
        # Assign ranks
        leaderboard = []
        for rank, result in enumerate(sorted_results, 1):
            entry = self._create_leaderboard_entry(rank, result)
            leaderboard.append(entry)
        
        # Calculate statistics
        statistics = self._calculate_statistics(leaderboard)
        
        return {
            "leaderboard": leaderboard,
            "statistics": statistics,
            "sort_by": sort_by,
            "sort_order": "ascending" if ascending else "descending",
            "total_stocks": len(leaderboard),
            "generated_at": datetime.utcnow().isoformat() + "Z",
        }
    
    def _create_leaderboard_entry(
        self,
        rank: int,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        """Create a single leaderboard entry."""
        # Get rating info
        rating = result.get("rating", {})
        
        return {
            "rank": rank,
            "ticker": result.get("ticker"),
            "company_name": result.get("company_name"),
            "combined_score": result.get("combined_score"),
            "pillar_scores": {
                "fundamental": result.get("fundamental_score"),
                "competitive": result.get("competitive_score"),
                "risk": result.get("risk_score"),
                "valuation": result.get("valuation_score"),
                "forecast": result.get("forecast_score"),
            },
            "rating": rating.get("label"),
            "rating_emoji": rating.get("emoji"),
            "upside_pct": result.get("upside_pct"),
            "current_price": result.get("current_price"),
            "fair_value": result.get("fair_value"),
            "sector": result.get("sector"),
            "industry": result.get("industry"),
            "market_cap": result.get("market_cap"),
            "data_confidence": result.get("data_confidence"),
            "data_completeness": result.get("data_completeness"),
            "requires_review": result.get("requires_human_review", False),
            # Provenance
            "analysis_date": result.get("analysis_date"),
            "raw_fetch_ids": result.get("raw_fetch_ids", []),
        }
    
    def _calculate_statistics(
        self,
        leaderboard: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Calculate leaderboard statistics."""
        if not leaderboard:
            return {}
        
        import numpy as np
        
        scores = [e["combined_score"] for e in leaderboard if e["combined_score"] is not None]
        
        if not scores:
            return {}
        
        return {
            "mean_score": round(np.mean(scores), 1),
            "median_score": round(np.median(scores), 1),
            "std_score": round(np.std(scores), 1),
            "max_score": round(max(scores), 1),
            "min_score": round(min(scores), 1),
            "rating_distribution": self._get_rating_distribution(leaderboard),
            "sector_distribution": self._get_sector_distribution(leaderboard),
            "confidence_distribution": self._get_confidence_distribution(leaderboard),
        }
    
    def _get_rating_distribution(
        self,
        leaderboard: list[dict[str, Any]],
    ) -> dict[str, int]:
        """Get distribution of ratings."""
        distribution = {}
        for entry in leaderboard:
            rating = entry.get("rating", "Unknown")
            distribution[rating] = distribution.get(rating, 0) + 1
        return distribution
    
    def _get_sector_distribution(
        self,
        leaderboard: list[dict[str, Any]],
    ) -> dict[str, int]:
        """Get distribution by sector."""
        distribution = {}
        for entry in leaderboard:
            sector = entry.get("sector", "Unknown")
            distribution[sector] = distribution.get(sector, 0) + 1
        return distribution
    
    def _get_confidence_distribution(
        self,
        leaderboard: list[dict[str, Any]],
    ) -> dict[str, int]:
        """Get distribution by data confidence."""
        distribution = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
        for entry in leaderboard:
            confidence = entry.get("data_confidence", "MEDIUM")
            distribution[confidence] = distribution.get(confidence, 0) + 1
        return distribution
    
    def get_sector_leaderboards(
        self,
        leaderboard: dict[str, Any],
    ) -> dict[str, list[dict[str, Any]]]:
        """Split leaderboard by sector."""
        entries = leaderboard.get("leaderboard", [])
        
        sector_boards = {}
        for entry in entries:
            sector = entry.get("sector", "Unknown")
            if sector not in sector_boards:
                sector_boards[sector] = []
            sector_boards[sector].append(entry)
        
        # Re-rank within each sector
        for sector, entries in sector_boards.items():
            entries.sort(key=lambda x: x.get("combined_score", 0), reverse=True)
            for i, entry in enumerate(entries, 1):
                entry["sector_rank"] = i
        
        return sector_boards
    
    def get_deciles(
        self,
        leaderboard: dict[str, Any],
    ) -> dict[str, list[dict[str, Any]]]:
        """Get top and bottom deciles."""
        entries = leaderboard.get("leaderboard", [])
        
        if not entries:
            return {"top_decile": [], "bottom_decile": []}
        
        n = len(entries)
        decile_size = max(1, n // 10)
        
        return {
            "top_decile": entries[:decile_size],
            "bottom_decile": entries[-decile_size:],
        }
    
    def get_alternative_views(
        self,
        analysis_results: list[dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]]]:
        """
        Generate alternative ranking views.
        
        Views:
        - Value: High upside, low P/E
        - Quality: High fundamental + competitive scores
        - Low Risk: High risk score
        """
        views = {}
        
        # Value view: sorted by upside_pct
        value_sorted = sorted(
            [r for r in analysis_results if r.get("upside_pct") is not None],
            key=lambda x: x.get("upside_pct", 0),
            reverse=True,
        )
        views["value"] = self.generate(value_sorted[:20], sort_by="upside_pct")
        
        # Quality view: average of fundamental and competitive scores
        for r in analysis_results:
            fund = r.get("fundamental_score", 50)
            comp = r.get("competitive_score", 50)
            r["_quality_score"] = (fund + comp) / 2
        
        quality_sorted = sorted(
            analysis_results,
            key=lambda x: x.get("_quality_score", 0),
            reverse=True,
        )
        views["quality"] = self.generate(quality_sorted[:20], sort_by="_quality_score")
        
        # Low risk view: sorted by risk score
        risk_sorted = sorted(
            analysis_results,
            key=lambda x: x.get("risk_score", 0),
            reverse=True,
        )
        views["low_risk"] = self.generate(risk_sorted[:20], sort_by="risk_score")
        
        return views
    
    def to_json(
        self,
        leaderboard: dict[str, Any],
        indent: int = 2,
    ) -> str:
        """Export leaderboard to JSON string."""
        return json.dumps(leaderboard, indent=indent, default=str)
