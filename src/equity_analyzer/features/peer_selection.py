"""
Peer selection algorithm for relative comparisons.

Implements deterministic peer selection based on industry and market cap.
"""

import logging
from typing import Any

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


class PeerSelector:
    """
    Peer Selection Algorithm.
    
    Algorithm:
    1. Same Screener industry tag
    2. Market cap within 0.5× to 5× of subject
    3. If <3 peers, widen to 0.2× to 10×
    4. If still insufficient, use sector median fallback
    """
    
    def __init__(self):
        self.settings = get_settings()
        self.min_peers = self.settings.peers.min_peers
        self.window = self.settings.peers.marketcap_window
        self.window_fallback = self.settings.peers.marketcap_window_fallback
    
    def select_peers(
        self,
        subject: dict[str, Any],
        universe: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Select peer companies for a subject stock.
        
        Args:
            subject: Subject stock data with ticker, industry, market_cap
            universe: List of all stocks in the universe
        
        Returns:
            Dictionary with peers list, selection rationale, and fallback flag
        """
        subject_ticker = subject.get("ticker")
        subject_industry = subject.get("industry")
        subject_sector = subject.get("sector")
        subject_market_cap = subject.get("market_cap", 0)
        
        result = {
            "peers": [],
            "selection_rationale": [],
            "fallback_used": False,
            "fallback_type": None,
        }
        
        if not subject_market_cap or subject_market_cap <= 0:
            result["selection_rationale"].append("Subject market cap unavailable")
            result["fallback_used"] = True
            result["fallback_type"] = "no_market_cap"
            return result
        
        # Step 1: Filter by same industry
        industry_peers = self._filter_by_industry(
            subject_ticker,
            subject_industry,
            universe,
        )
        
        result["selection_rationale"].append(
            f"Found {len(industry_peers)} stocks in industry '{subject_industry}'"
        )
        
        # Step 2: Filter by market cap window (primary)
        market_cap_min = subject_market_cap * self.window[0]
        market_cap_max = subject_market_cap * self.window[1]
        
        peers = self._filter_by_market_cap(
            industry_peers,
            market_cap_min,
            market_cap_max,
        )
        
        result["selection_rationale"].append(
            f"Primary window ({self.window[0]}x-{self.window[1]}x): {len(peers)} peers"
        )
        
        # Step 3: If not enough peers, widen market cap window
        if len(peers) < self.min_peers:
            market_cap_min = subject_market_cap * self.window_fallback[0]
            market_cap_max = subject_market_cap * self.window_fallback[1]
            
            peers = self._filter_by_market_cap(
                industry_peers,
                market_cap_min,
                market_cap_max,
            )
            
            result["selection_rationale"].append(
                f"Widened window ({self.window_fallback[0]}x-{self.window_fallback[1]}x): {len(peers)} peers"
            )
        
        # Step 4: If still not enough, use sector fallback
        if len(peers) < self.min_peers and subject_sector:
            sector_peers = self._filter_by_sector(
                subject_ticker,
                subject_sector,
                universe,
            )
            
            sector_peers_filtered = self._filter_by_market_cap(
                sector_peers,
                subject_market_cap * self.window_fallback[0],
                subject_market_cap * self.window_fallback[1],
            )
            
            if len(sector_peers_filtered) >= self.min_peers:
                peers = sector_peers_filtered
                result["fallback_used"] = True
                result["fallback_type"] = "sector_fallback"
                result["selection_rationale"].append(
                    f"Using sector fallback: {len(peers)} peers from sector '{subject_sector}'"
                )
        
        # Step 5: If still not enough, just take closest by market cap
        if len(peers) < self.min_peers:
            all_others = [
                s for s in universe
                if s.get("ticker") != subject_ticker
                and s.get("market_cap", 0) > 0
            ]
            
            # Sort by market cap proximity
            all_others.sort(
                key=lambda x: abs(x.get("market_cap", 0) - subject_market_cap)
            )
            
            peers = all_others[:self.min_peers]
            result["fallback_used"] = True
            result["fallback_type"] = "market_cap_proximity"
            result["selection_rationale"].append(
                f"Final fallback: using {len(peers)} closest by market cap"
            )
        
        # Sort final peers by market cap
        peers.sort(key=lambda x: x.get("market_cap", 0), reverse=True)
        
        result["peers"] = peers
        
        return result
    
    def _filter_by_industry(
        self,
        subject_ticker: str,
        industry: str | None,
        universe: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Filter stocks by same industry."""
        if not industry:
            return []
        
        return [
            s for s in universe
            if s.get("ticker") != subject_ticker
            and s.get("industry") == industry
        ]
    
    def _filter_by_sector(
        self,
        subject_ticker: str,
        sector: str | None,
        universe: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Filter stocks by same sector."""
        if not sector:
            return []
        
        return [
            s for s in universe
            if s.get("ticker") != subject_ticker
            and s.get("sector") == sector
        ]
    
    def _filter_by_market_cap(
        self,
        stocks: list[dict[str, Any]],
        min_cap: float,
        max_cap: float,
    ) -> list[dict[str, Any]]:
        """Filter stocks by market cap range."""
        return [
            s for s in stocks
            if s.get("market_cap", 0) is not None
            and min_cap <= s.get("market_cap", 0) <= max_cap
        ]
    
    def calculate_peer_percentile(
        self,
        subject_value: float | None,
        peer_values: list[float | None],
        higher_is_better: bool = True,
    ) -> float | None:
        """
        Calculate percentile rank of subject value among peers.
        
        Args:
            subject_value: Subject's metric value
            peer_values: List of peer metric values
            higher_is_better: Whether higher values are better
        
        Returns:
            Percentile rank (0-100)
        """
        if subject_value is None:
            return 0  # Treat missing as worst percentile
        
        # Filter valid values
        valid_peers = [v for v in peer_values if v is not None]
        
        if not valid_peers:
            return 50  # No peers to compare, return median
        
        all_values = valid_peers + [subject_value]
        all_values.sort()
        
        if higher_is_better:
            # Count how many values are <= subject_value
            rank = sum(1 for v in all_values if v <= subject_value)
        else:
            # Count how many values are >= subject_value
            rank = sum(1 for v in all_values if v >= subject_value)
        
        percentile = (rank / len(all_values)) * 100
        
        return round(percentile, 1)
    
    def get_peer_medians(
        self,
        peers: list[dict[str, Any]],
        metrics: list[str],
    ) -> dict[str, float | None]:
        """
        Calculate median values for metrics across peers.
        
        Args:
            peers: List of peer stock data
            metrics: List of metric names
        
        Returns:
            Dictionary of metric medians
        """
        import numpy as np
        
        medians = {}
        
        for metric in metrics:
            values = [p.get(metric) for p in peers if p.get(metric) is not None]
            
            if values:
                medians[metric] = float(np.median(values))
            else:
                medians[metric] = None
        
        return medians
