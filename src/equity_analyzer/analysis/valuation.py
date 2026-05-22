"""
Valuation Analysis Engine (20% weight).

Analyzes:
- Relative valuation (P/E, EV/EBITDA, P/B, PEG)
- DCF valuation with sensitivity analysis
- Margin of safety calculation
"""

import logging
from typing import Any

import numpy as np

from equity_analyzer.config import get_settings
from equity_analyzer.features.peer_selection import PeerSelector


logger = logging.getLogger(__name__)


class ValuationAnalyzer:
    """
    Valuation Analysis Engine.
    
    Weight: 20% of combined score
    
    Methods:
    - Relative Valuation (P/E, EV/EBITDA, P/B, PEG vs peers & history)
    - DCF Valuation with sensitivity table
    - Margin of safety calculation
    """
    
    WEIGHT = 0.20
    
    def __init__(self):
        self.settings = get_settings()
        self.peer_selector = PeerSelector()
    
    def analyze(
        self,
        stock_data: dict[str, Any],
        historical_data: list[dict[str, Any]],
        peers: list[dict[str, Any]],
        risk_free_rate: float | None = None,
        fund_score: float = 50.0,
        risk_score: float = 50.0,
        market_cap_bucket: str = "UNKNOWN",
    ) -> dict[str, Any]:
        """
        Perform valuation analysis on a stock.
        
        Args:
            stock_data: Current stock data with price, EPS, etc.
            historical_data: Historical data for growth estimates
            peers: Peer companies for relative valuation
            risk_free_rate: 10Y G-Sec yield (from RBI)
            fund_score: Fundamental score (0-100) for survivability adjustment
            risk_score: Risk score (0-100) for survivability adjustment
            market_cap_bucket: LARGE_CAP, MID_CAP, SMALL_CAP, MICRO_CAP
        
        Returns:
            Analysis result with fair value estimates and score
        """
        val_config = self.settings.valuation_eligibility
        
        analysis = {
            "score": 0,
            "max_score": 100,
            "current_price": stock_data.get("current_price"),
            "fair_value": None,
            "upside_pct": None,
            "effective_upside_pct": None,
            "valuation_eligible": True,
            "relative_valuation": {},
            "dcf_valuation": {},
            "breakdown": {},
            "warnings": [],
            "positives": [],
        }
        
        # Check valuation eligibility
        eligible, ineligible_reason = self._is_valuation_eligible(stock_data, market_cap_bucket)
        analysis["valuation_eligible"] = eligible
        
        if not eligible:
            analysis["warnings"].append(f"DCF disabled: {ineligible_reason}")
        
        # Component scores
        component_scores = {}
        
        # 1. Relative Valuation Score (always run)
        relative_result = self._relative_valuation(stock_data, peers, historical_data)
        component_scores["relative"] = relative_result
        analysis["relative_valuation"] = relative_result.get("metrics", {})
        
        # 2. DCF Valuation Score (only if eligible)
        if risk_free_rate is None:
            risk_free_rate = 7.0  # Default
        
        if eligible:
            dcf_result = self._dcf_valuation(stock_data, historical_data, risk_free_rate)
            component_scores["dcf"] = dcf_result
            analysis["dcf_valuation"] = dcf_result.get("metrics", {})
        else:
            # DCF disabled, use neutral score
            component_scores["dcf"] = {"score": 50, "fair_value": None, "positives": [], "warnings": []}
        
        # Calculate component-based score
        if eligible:
            component_score = 0.50 * component_scores["relative"]["score"] + 0.50 * component_scores["dcf"]["score"]
        else:
            # Ineligible: Cap at max
            component_score = min(component_scores["relative"]["score"], val_config.ineligible_max_valuation_score)
        
        # Calculate blended fair value using tiered hierarchy
        fair_value, upside_pct, valuation_method = self._calculate_fair_value_tiered(
            stock_data,
            relative_result,
            historical_data,
            component_scores["dcf"] if eligible else None
        )
        
        analysis["fair_value"] = fair_value
        analysis["upside_pct"] = upside_pct
        if valuation_method:
            analysis["positives"].append(f"Valuation based on {valuation_method}")

        # Compute EFFECTIVE upside (adjusted for survivability)
        raw_upside_pct = analysis["upside_pct"]
        if raw_upside_pct is not None:
            effective_upside_pct = self._compute_effective_upside(raw_upside_pct, fund_score, risk_score)
            analysis["effective_upside_pct"] = round(effective_upside_pct, 1)
        
        # === KEY FIX: Calculate final score using upside-based scoring ===
        # Blend upside-based score (60%) with component analysis (40%)
        # This ensures clear upside is properly rewarded
        upside_score = self._score_from_upside(upside_pct)
        base_score = 0.60 * upside_score + 0.40 * component_score
        
        # Apply Large-Cap Floor
        if market_cap_bucket == "LARGE_CAP":
            base_score = self._apply_large_cap_floor(stock_data, historical_data, base_score)
        
        analysis["score"] = round(min(100, max(0, base_score)), 1)
        analysis["breakdown"] = component_scores
        analysis["breakdown"]["upside_score"] = upside_score  # For debugging
        
        # Collect positives and warnings from component dicts only
        for key, comp in component_scores.items():
            if isinstance(comp, dict):  # Skip upside_score which is an int
                analysis["positives"].extend(comp.get("positives", []))
                analysis["warnings"].extend(comp.get("warnings", []))
        
        return analysis

    def _calculate_fair_value_tiered(
        self,
        stock_data: dict[str, Any],
        relative_result: dict[str, Any],
        historical_data: list[dict[str, Any]],
        dcf_result: dict[str, Any] | None
    ) -> tuple[float | None, float | None, str | None]:
        """
        Calculate Fair Value using a strict tiered hierarchy.
        
        Tier 1: Peer-Based Valuation (Primary)
        Tier 2: Own-History Valuation (Secondary)
        Tier 3: Fundamental Heuristic (Tertiary - Quality High ROE)
        Tier 4: Neutral / DCF (Last Resort)
        """
        eps = stock_data.get("eps")
        current_price = stock_data.get("current_price")
        roe = stock_data.get("roe", 0)
        book_value = stock_data.get("book_value")
        pe_ratio = stock_data.get("pe_ratio")
        
        if not current_price or current_price <= 0:
            return None, None, None

        # --- Tier 1: Peer-Based Valuation ---
        if relative_result.get("fair_value"):
            fv = relative_result["fair_value"]
            upside = (fv - current_price) / current_price * 100
            return fv, round(upside, 1), "Peer Comparison"

        # --- Tier 2: Own-History Valuation ---
        # Use median P/E from history if available
        if historical_data and eps and eps > 0:
            historical_pes = [
                h.get("pe_ratio") for h in historical_data 
                if h.get("pe_ratio") and h.get("pe_ratio") > 0
            ]
            if len(historical_pes) >= 3:
                median_pe = np.median(historical_pes)
                fv = eps * median_pe
                # Cap upside to avoid outliers from cycle peaks
                upside = (fv - current_price) / current_price * 100
                upside = max(min(upside, 50), -50)  # Cap at ±50%
                fv = current_price * (1 + upside/100)
                return round(fv, 2), round(upside, 1), "Historical P/E Median"

        # --- Tier 3: Fundamental Heuristic (Quality-Aware) ---
        # For high quality companies (ROE > 15), justify higher P/E
        if eps and eps > 0 and roe and roe > 15:
            # User suggested: max(15, ROE * 0.8)
            target_pe = max(15, roe * 0.8)
            target_pe = min(target_pe, 40)  # Hard cap P/E at 40
            
            fv = eps * target_pe
            upside = (fv - current_price) / current_price * 100
            
            # Apply strict bounds for heuristic method
            upside = max(min(upside, 30), -30)  # Cap at ±30%
            fv = current_price * (1 + upside/100)
            
            return round(fv, 2), round(upside, 1), f"Quality Heuristic (ROE {roe:.0f}%)"

        # --- Tier 4: DCF (if eligible) ---
        if dcf_result and dcf_result.get("fair_value"):
            fv = dcf_result["fair_value"]
            upside = (fv - current_price) / current_price * 100
            return fv, round(upside, 1), "DCF Model"

        # --- Tier 5: Neutral ---
        return None, None, None
    
    def _is_valuation_eligible(
        self,
        data: dict[str, Any],
        market_cap_bucket: str,
    ) -> tuple[bool, str]:
        """Check if DCF valuation should be enabled."""
        val_config = self.settings.valuation_eligibility
        
        if market_cap_bucket == "MICRO_CAP":
            return False, "Microcap stock"
        
        debt_equity = data.get("debt_to_equity")
        if debt_equity is not None and debt_equity > val_config.max_debt_equity:
            return False, f"High leverage (D/E={debt_equity:.2f})"
        
        int_cov = data.get("interest_coverage")
        if int_cov is not None and int_cov < val_config.min_interest_coverage:
            return False, f"Low interest coverage ({int_cov:.2f})"
        
        # Future: check negative CFO in 2/3 years (requires historical data parsing)
        
        return True, ""
    
    def _compute_effective_upside(
        self,
        raw_upside: float,
        fund_score: float,
        risk_score: float,
    ) -> float:
        """Apply survivability adjustment to raw upside."""
        survivability = (fund_score / 100.0) * (risk_score / 100.0)
        return raw_upside * survivability
    
    def _apply_large_cap_floor(
        self,
        data: dict[str, Any],
        historical_data: list[dict[str, Any]],
        current_score: float,
    ) -> float:
        """
        Ensure large-cap stocks aren't overly penalized for fair valuation.
        
        Apply floor if EITHER:
        - P/E is within 25% of historical median, OR
        - FCF is positive (strong cash generation)
        """
        val_config = self.settings.valuation_eligibility
        floor_value = val_config.large_cap_min_valuation_floor
        
        pe_ratio = data.get("pe_ratio")
        fcf = data.get("fcf")
        revenue = data.get("revenue")
        
        # Check if PE is stable (within 25% of historical median)
        pe_is_stable = False
        if pe_ratio and pe_ratio > 0 and historical_data:
            hist_pes = [h.get("pe_ratio") for h in historical_data if h.get("pe_ratio") and h.get("pe_ratio") > 0]
            if hist_pes:
                median_pe = np.median(hist_pes)
                pe_deviation = abs(pe_ratio - median_pe) / median_pe if median_pe > 0 else 1.0
                pe_is_stable = pe_deviation <= 0.25
        
        # Check strong FCF (positive)
        strong_fcf = fcf is not None and fcf > 0
        
        # For large caps, also consider reasonable PE range as stable (15-40 for mature companies)
        reasonable_pe = pe_ratio is not None and 10 <= pe_ratio <= 50
        
        # Apply floor if ANY stability signal is present
        should_apply_floor = strong_fcf or pe_is_stable or reasonable_pe
        
        if should_apply_floor and current_score < floor_value:
            return floor_value
        
        return current_score
    
    def _score_from_upside(self, upside_pct: float | None) -> float:
        """
        Convert upside percentage to valuation score.
        
        Centered scale: 0% upside = 50 (center of 0-100 scale)
        Positive upside rewards investment opportunity.
        Negative upside penalizes overvaluation.
        
        Returns:
            Score between 0-100
        """
        if upside_pct is None:
            return 50.0  # Neutral for unknown
        
        # Centered at 50 when upside is 0%
        if upside_pct >= 40:
            return 85
        if upside_pct >= 30:
            return 78
        if upside_pct >= 20:
            return 70
        if upside_pct >= 10:
            return 60
        if upside_pct >= 0:
            return 50  # Fair value = center of scale
        if upside_pct >= -10:
            return 45
        if upside_pct >= -20:
            return 38
        return 30  # Significantly overvalued
    
    
    def _relative_valuation(
        self,
        data: dict[str, Any],
        peers: list[dict[str, Any]],
        historical: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Perform relative valuation analysis."""
        result = {
            "score": 50,
            "fair_value": None,
            "metrics": {},
            "positives": [],
            "warnings": [],
        }
        
        current_price = data.get("current_price", 0)
        eps = data.get("eps", 0)
        book_value = data.get("book_value")
        
        pe_ratio = data.get("pe_ratio")
        pb_ratio = data.get("pb_ratio")
        ev_ebitda = data.get("ev_ebitda")
        
        valuation_points = 50
        fair_value_estimates = []
        
        # P/E Analysis
        if pe_ratio is not None and peers:
            peer_pes = [p.get("pe_ratio") for p in peers if p.get("pe_ratio") is not None and p.get("pe_ratio") > 0]
            
            if peer_pes:
                peer_median_pe = np.median(peer_pes)
                result["metrics"]["pe_ratio"] = pe_ratio
                result["metrics"]["peer_median_pe"] = peer_median_pe
                
                pe_premium = (pe_ratio - peer_median_pe) / peer_median_pe * 100 if peer_median_pe else 0
                result["metrics"]["pe_premium_pct"] = pe_premium
                
                if pe_premium < -30:
                    valuation_points += 25
                    result["positives"].append(f"Significant P/E discount vs peers ({pe_premium:.0f}%)")
                elif pe_premium < -15:
                    valuation_points += 15
                    result["positives"].append(f"P/E discount vs peers ({pe_premium:.0f}%)")
                elif pe_premium > 30:
                    valuation_points -= 20
                    result["warnings"].append(f"P/E premium vs peers ({pe_premium:.0f}%)")
                elif pe_premium > 15:
                    valuation_points -= 10
                
                # Fair value based on peer median P/E
                if eps and eps > 0:
                    fv_pe = eps * peer_median_pe
                    fair_value_estimates.append(fv_pe)
        
        # Historical P/E comparison
        if pe_ratio is not None and historical:
            historical_pes = []
            for h in historical:
                h_pe = h.get("pe_ratio")
                if h_pe is not None and h_pe > 0:
                    historical_pes.append(h_pe)
            
            if historical_pes:
                hist_median_pe = np.median(historical_pes)
                result["metrics"]["historical_median_pe"] = hist_median_pe
                
                hist_premium = (pe_ratio - hist_median_pe) / hist_median_pe * 100 if hist_median_pe else 0
                
                if hist_premium < -20:
                    valuation_points += 15
                    result["positives"].append("Trading below historical average P/E")
                elif hist_premium > 30:
                    valuation_points -= 10
                    result["warnings"].append("Trading above historical average P/E")
                
                # Fair value based on historical P/E (Fallback)
                if eps and eps > 0:
                    fv_hist = eps * hist_median_pe
                    # Only add if we don't have enough peer estimates, or to diversify
                    fair_value_estimates.append(fv_hist)
        
        # EV/EBITDA Analysis
        if ev_ebitda is not None and peers:
            peer_ev_ebitda = [p.get("ev_ebitda") for p in peers if p.get("ev_ebitda") is not None and p.get("ev_ebitda") > 0]
            
            if peer_ev_ebitda:
                peer_median_ev = np.median(peer_ev_ebitda)
                result["metrics"]["ev_ebitda"] = ev_ebitda
                result["metrics"]["peer_median_ev_ebitda"] = peer_median_ev
                
                ev_premium = (ev_ebitda - peer_median_ev) / peer_median_ev * 100 if peer_median_ev else 0
                
                if ev_premium < -20:
                    valuation_points += 10
                    result["positives"].append(f"EV/EBITDA discount vs peers")
                elif ev_premium > 25:
                    valuation_points -= 10
        
        # P/B Analysis (especially for financials)
        if pb_ratio is not None and book_value and book_value > 0:
            result["metrics"]["pb_ratio"] = pb_ratio
            
            if pb_ratio < 1.0:
                valuation_points += 15
                result["positives"].append(f"Trading below book value (P/B = {pb_ratio:.2f})")
                fair_value_estimates.append(book_value)  # Book value as floor
            elif pb_ratio < 1.5:
                valuation_points += 5
            elif pb_ratio > 5:
                valuation_points -= 10
                result["warnings"].append(f"High P/B ratio: {pb_ratio:.2f}")
        
        # PEG Ratio
        earnings_growth = data.get("earnings_growth_5y") or data.get("revenue_cagr_3y")
        if pe_ratio and earnings_growth and earnings_growth > 0:
            peg = pe_ratio / earnings_growth
            result["metrics"]["peg_ratio"] = peg
            
            if peg < 1.0:
                valuation_points += 15
                result["positives"].append(f"Attractive PEG ratio: {peg:.2f}")
            elif peg < 1.5:
                valuation_points += 5
            elif peg > 2.5:
                valuation_points -= 10
                result["warnings"].append(f"High PEG ratio: {peg:.2f}")
        
        result["score"] = min(100, max(0, valuation_points))
        
        if fair_value_estimates:
            result["fair_value"] = np.median(fair_value_estimates)
        
        return result
    
    def _dcf_valuation(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]],
        risk_free_rate: float,
    ) -> dict[str, Any]:
        """Perform DCF valuation analysis."""
        result = {
            "score": 50,
            "fair_value": None,
            "metrics": {},
            "sensitivity_table": {},
            "positives": [],
            "warnings": [],
        }
        
        current_price = data.get("current_price", 0)
        fcf = data.get("fcf")
        shares_outstanding = data.get("shares_outstanding")
        beta = data.get("beta", 1.0)
        
        dcf_config = self.settings.dcf
        
        # Calculate WACC
        erp = dcf_config.equity_risk_premium
        cost_of_equity = risk_free_rate / 100 + beta * erp
        
        # Simplified WACC (assume 100% equity for simplicity)
        # In production, would calculate from capital structure
        wacc = cost_of_equity
        result["metrics"]["wacc"] = wacc
        result["metrics"]["risk_free_rate"] = risk_free_rate
        result["metrics"]["beta"] = beta
        result["metrics"]["erp"] = erp
        
        # Terminal growth rate
        terminal_growth = min(
            dcf_config.terminal_growth_max,
            erp / 2
        )
        terminal_growth = max(dcf_config.terminal_growth_min, terminal_growth)
        result["metrics"]["terminal_growth"] = terminal_growth
        
        valuation_points = 50
        
        if not fcf or fcf <= 0:
            result["warnings"].append("Negative FCF - DCF not applicable")
            result["score"] = 20  # Penalize for negative FCF
            return result
        
        if not shares_outstanding or shares_outstanding <= 0:
            # Estimate from market cap and price
            market_cap = data.get("market_cap")
            if market_cap and current_price:
                shares_outstanding = market_cap / current_price
            else:
                result["warnings"].append("Shares outstanding unavailable")
                return result
        
        # Estimate FCF growth
        historical_fcfs = [h.get("fcf") for h in historical if h.get("fcf") is not None and h.get("fcf") > 0]
        
        if historical_fcfs:
            fcf_growth = self._estimate_growth_rate(historical_fcfs, fcf)
        else:
            # Use revenue growth as proxy
            fcf_growth = data.get("revenue_cagr_3y", 10) / 100
        
        fcf_growth = min(0.25, max(0, fcf_growth))  # Cap at 25%
        result["metrics"]["fcf_growth_estimate"] = fcf_growth
        
        # 10-year DCF
        horizon = dcf_config.horizon_years
        
        try:
            intrinsic_value = self._calculate_dcf(
                fcf=fcf,
                growth_rate=fcf_growth,
                terminal_growth=terminal_growth,
                wacc=wacc,
                horizon=horizon,
                shares=shares_outstanding,
            )
            
            result["fair_value"] = intrinsic_value
            result["metrics"]["intrinsic_value_per_share"] = intrinsic_value
            
            # Calculate margin of safety
            if current_price and current_price > 0:
                margin_of_safety = (intrinsic_value - current_price) / intrinsic_value * 100
                result["metrics"]["margin_of_safety"] = margin_of_safety
                result["metrics"]["upside_pct"] = (intrinsic_value - current_price) / current_price * 100
                
                if margin_of_safety > 40:
                    valuation_points += 35
                    result["positives"].append(f"Large margin of safety: {margin_of_safety:.0f}%")
                elif margin_of_safety > 25:
                    valuation_points += 25
                    result["positives"].append(f"Good margin of safety: {margin_of_safety:.0f}%")
                elif margin_of_safety > 10:
                    valuation_points += 10
                elif margin_of_safety < -20:
                    valuation_points -= 20
                    result["warnings"].append(f"Trading above intrinsic value ({-margin_of_safety:.0f}% overvalued)")
                elif margin_of_safety < 0:
                    valuation_points -= 10
            
            # Generate sensitivity table
            result["sensitivity_table"] = self._generate_sensitivity_table(
                fcf=fcf,
                growth_rate=fcf_growth,
                base_wacc=wacc,
                base_terminal_growth=terminal_growth,
                horizon=horizon,
                shares=shares_outstanding,
            )
            
        except Exception as e:
            logger.warning(f"DCF calculation error: {e}")
            result["warnings"].append("DCF calculation failed")
        
        result["score"] = min(100, max(0, valuation_points))
        
        return result
    
    def _calculate_dcf(
        self,
        fcf: float,
        growth_rate: float,
        terminal_growth: float,
        wacc: float,
        horizon: int,
        shares: float,
    ) -> float:
        """Calculate intrinsic value per share using DCF."""
        # Project FCF for each year
        projected_fcfs = []
        current_fcf = fcf
        
        for year in range(1, horizon + 1):
            # Fade growth rate towards terminal growth
            fade_factor = year / horizon
            year_growth = growth_rate * (1 - fade_factor) + terminal_growth * fade_factor
            
            current_fcf = current_fcf * (1 + year_growth)
            projected_fcfs.append(current_fcf)
        
        # Discount projected FCFs
        present_value_fcfs = sum(
            fcf / ((1 + wacc) ** year)
            for year, fcf in enumerate(projected_fcfs, 1)
        )
        
        # Terminal value
        terminal_fcf = projected_fcfs[-1] * (1 + terminal_growth)
        terminal_value = terminal_fcf / (wacc - terminal_growth)
        present_value_terminal = terminal_value / ((1 + wacc) ** horizon)
        
        # Enterprise value
        enterprise_value = present_value_fcfs + present_value_terminal
        
        # Equity value per share
        intrinsic_value = enterprise_value / shares
        
        return round(intrinsic_value, 2)
    
    def _generate_sensitivity_table(
        self,
        fcf: float,
        growth_rate: float,
        base_wacc: float,
        base_terminal_growth: float,
        horizon: int,
        shares: float,
    ) -> dict[str, Any]:
        """Generate DCF sensitivity table for WACC and terminal growth variations."""
        wacc_range = [base_wacc - 0.01, base_wacc, base_wacc + 0.01]
        tg_range = [base_terminal_growth - 0.01, base_terminal_growth, base_terminal_growth + 0.01]
        
        # Ensure positive values
        wacc_range = [max(0.05, w) for w in wacc_range]
        tg_range = [max(0.01, min(0.04, t)) for t in tg_range]
        
        table = {}
        
        for wacc in wacc_range:
            wacc_key = f"wacc_{wacc:.1%}"
            table[wacc_key] = {}
            
            for tg in tg_range:
                if tg >= wacc:
                    continue  # Invalid combination
                
                tg_key = f"tg_{tg:.1%}"
                try:
                    value = self._calculate_dcf(
                        fcf=fcf,
                        growth_rate=growth_rate,
                        terminal_growth=tg,
                        wacc=wacc,
                        horizon=horizon,
                        shares=shares,
                    )
                    table[wacc_key][tg_key] = value
                except:
                    table[wacc_key][tg_key] = None
        
        return table
    
    def _estimate_growth_rate(
        self,
        historical_values: list[float],
        current_value: float,
    ) -> float:
        """Estimate growth rate from historical data."""
        if not historical_values:
            return 0.10  # Default 10%
        
        all_values = historical_values + [current_value]
        all_values = [v for v in all_values if v is not None and v > 0]
        
        if len(all_values) < 2:
            return 0.10
        
        # CAGR
        start = all_values[0]
        end = all_values[-1]
        years = len(all_values) - 1
        
        if start <= 0 or years <= 0:
            return 0.10
        
        cagr = (end / start) ** (1 / years) - 1
        
        return cagr
