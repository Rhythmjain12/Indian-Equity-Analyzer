"""
Long-Term Compounder Screen.

A classification filter (not a score) that identifies companies capable of
long-term profit compounding across cycles.

Output:
- Compounder_Flag: TRUE / FALSE
- Compounder_Strength: WEAK / MODERATE / STRONG
- Compounder_Type: STRUCTURAL / CYCLICAL / OPTIONALITY
- Compounder_Notes: List of explanations
"""

import logging
from typing import Any

import numpy as np


logger = logging.getLogger(__name__)


# Sector classifications
FAVORABLE_SECTORS = {
    "pharmaceuticals", "pharma", "healthcare",
    "it services", "information technology", "technology", "software",
    "consumer staples", "consumer defensive", "fmcg",
    "financial services", "exchanges", "asset management",
    "consumer goods", "personal products",
}

SKEPTICAL_SECTORS = {
    "metals", "mining", "steel", "aluminium", "aluminum",
    "power", "utilities", "electricity",
    "cement", "building materials",
    "sugar", "agri commodities", "agricultural",
    "shipping", "marine", "logistics",
    "oil & gas", "energy", "coal",
    "commodity processing", "basic materials",
}


class CompounderClassifier:
    """
    Classifies stocks as long-term compounders.
    
    This is a FILTER, not a score.
    - Does NOT modify existing scores
    - Does NOT consider valuation/upside
    - Does NOT depend on recent performance
    
    Criteria (7 checks):
    1. ROCE Consistency (primary gate)
    2. Cash Flow Dominance
    3. Reinvestment Quality
    4. Balance Sheet Resilience
    5. Margin Stability
    6. Capex Character
    7. Sector Structure
    """
    
    # Thresholds
    MIN_ROCE_AVG = 15.0
    ROCE_VOLATILITY_MAX = 0.4  # std <= 0.4 * mean
    ROCE_HARD_FAIL = 12.0  # Below this = auto CYCLICAL
    
    CFO_PAT_RATIO_MIN = 0.9
    REV_CAGR_MIN = 8.0
    
    NET_DEBT_EBITDA_MAX = 1.0
    INTEREST_COVERAGE_MIN = 4.0
    
    MARGIN_VOLATILITY_MAX = 0.3  # std <= 0.3 * mean
    CAPEX_CFO_RATIO_MAX = 0.6
    
    MIN_YEARS_PREFERRED = 5
    
    def classify(
        self,
        stock_data: dict[str, Any],
        historical_data: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Classify a stock as a compounder.
        
        Args:
            stock_data: Current stock data with ratios
            historical_data: Multi-year historical data
            
        Returns:
            Classification result with Flag, Strength, Type, Notes
        """
        # Initialize
        passed_checks = 0
        notes = []
        
        # Default classification
        compounder_flag = False
        compounder_strength = "WEAK"
        compounder_type = "CYCLICAL"
        
        # Extract sector
        sector = (stock_data.get("sector") or "").lower()
        industry = (stock_data.get("industry") or "").lower()
        
        # Check data availability
        years_available = len(historical_data) if historical_data else 0
        
        # Determine confidence
        if years_available >= 5:
            confidence = "HIGH"
        elif years_available >= 3:
            confidence = "MEDIUM"
        else:
            confidence = "LOW"
            
        if years_available < 3:
            notes.append(f"Limited historical data ({years_available} years)")
        
        # ===== 1. ROCE CONSISTENCY (PRIMARY GATE) =====
        roce_result = self._check_roce_consistency(stock_data, historical_data)
        if roce_result["passed"]:
            passed_checks += 1
        notes.append(roce_result["note"])
        
        # Hard fail if ROCE too low
        if roce_result.get("hard_fail"):
            notes.append("⛔ ROCE below minimum threshold - classified as CYCLICAL")
            return {
                "Compounder_Flag": False,
                "Compounder_Strength": "WEAK",
                "Compounder_Type": "CYCLICAL",
                "Compounder_Notes": notes,
                "Passed_Checks": passed_checks,
            }
        
        # ===== 2. CASH FLOW DOMINANCE =====
        cfo_result = self._check_cash_flow_dominance(stock_data, historical_data)
        if cfo_result["passed"]:
            passed_checks += 1
        notes.append(cfo_result["note"])
        
        # ===== 3. REINVESTMENT QUALITY =====
        reinvest_result = self._check_reinvestment_quality(stock_data, historical_data)
        if reinvest_result["passed"]:
            passed_checks += 1
        notes.append(reinvest_result["note"])
        
        # ===== 4. BALANCE SHEET RESILIENCE =====
        balance_result = self._check_balance_sheet(stock_data)
        if balance_result["passed"]:
            passed_checks += 1
        notes.append(balance_result["note"])
        
        # ===== 5. MARGIN STABILITY =====
        margin_result = self._check_margin_stability(stock_data, historical_data)
        if margin_result["passed"]:
            passed_checks += 1
        notes.append(margin_result["note"])
        
        # ===== 6. CAPEX CHARACTER =====
        capex_result = self._check_capex_character(stock_data, historical_data)
        if capex_result["passed"]:
            passed_checks += 1
        notes.append(capex_result["note"])
        
        # ===== 7. SECTOR STRUCTURE =====
        sector_result = self._check_sector_structure(sector, industry)
        if sector_result["passed"]:
            passed_checks += 1
        notes.append(sector_result["note"])
        is_skeptical_sector = sector_result.get("skeptical", False)
        
        # ===== CLASSIFICATION LOGIC =====
        
        # Compounder Flag
        if passed_checks >= 4:
            compounder_flag = True
        
        # Compounder Strength
        if passed_checks >= 6:
            compounder_strength = "STRONG"
        elif passed_checks >= 4:
            compounder_strength = "MODERATE"
        else:
            compounder_strength = "WEAK"
        
        # Compounder Type
        if compounder_flag:
            if is_skeptical_sector:
                compounder_type = "OPTIONALITY"
            else:
                compounder_type = "STRUCTURAL"
        else:
            compounder_type = "CYCLICAL"
        
        return {
            "Compounder_Flag": compounder_flag,
            "Compounder_Strength": compounder_strength,
            "Compounder_Type": compounder_type,
            "Compounder_Confidence": confidence,
            "Compounder_Notes": notes,
            "Passed_Checks": passed_checks,
        }
    
    def _check_roce_consistency(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        """Check ROCE consistency over time."""
        # Extract ROCE series
        roce_series = []
        
        # Current ROCE
        current_roce = data.get("roce") or data.get("roe")
        if current_roce:
            roce_series.append(current_roce)
        
        # Historical ROCE
        if historical:
            for h in historical:
                roce = h.get("roce") or h.get("roe")
                if roce is not None:
                    roce_series.append(roce)
        
        if len(roce_series) < 1:
            return {"passed": False, "note": "Insufficient ROCE data"}
        
        avg_roce = np.mean(roce_series)
        
        # Single data point - use absolute threshold only
        if len(roce_series) == 1:
            if avg_roce >= self.MIN_ROCE_AVG:
                return {
                    "passed": True,
                    "note": f"✓ ROCE high ({avg_roce:.1f}%) [single year]",
                }
            elif avg_roce >= self.ROCE_HARD_FAIL:
                return {
                    "passed": False,
                    "note": f"ROCE marginal ({avg_roce:.1f}%)",
                }
            else:
                return {
                    "passed": False,
                    "note": f"ROCE below threshold ({avg_roce:.1f}%)",
                    "hard_fail": True,
                }
        
        roce_std = np.std(roce_series)
        
        # Hard fail check
        if avg_roce < self.ROCE_HARD_FAIL:
            return {
                "passed": False,
                "note": f"ROCE avg {avg_roce:.1f}% below {self.ROCE_HARD_FAIL}%",
                "hard_fail": True,
            }
        
        # Consistency check
        if avg_roce >= self.MIN_ROCE_AVG and roce_std <= self.ROCE_VOLATILITY_MAX * avg_roce:
            return {
                "passed": True,
                "note": f"✓ ROCE consistently high ({avg_roce:.1f}% avg, {roce_std:.1f}% std)",
            }
        elif avg_roce >= self.MIN_ROCE_AVG:
            return {
                "passed": False,
                "note": f"ROCE high but volatile ({avg_roce:.1f}% avg, {roce_std:.1f}% std)",
            }
        else:
            return {
                "passed": False,
                "note": f"ROCE below threshold ({avg_roce:.1f}% avg)",
            }
    
    def _check_cash_flow_dominance(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        """Check if profits are backed by cash."""
        # Extract CFO and PAT series
        cfo_series = []
        pat_series = []
        
        # Current values
        cfo = data.get("cfo") or data.get("operating_cash_flow")
        pat = data.get("net_profit") or data.get("pat")
        
        if cfo:
            cfo_series.append(cfo)
        if pat:
            pat_series.append(pat)
        
        # Historical values
        if historical:
            for h in historical:
                h_cfo = h.get("cfo") or h.get("operating_cash_flow")
                h_pat = h.get("net_profit") or h.get("pat")
                if h_cfo is not None:
                    cfo_series.append(h_cfo)
                if h_pat is not None:
                    pat_series.append(h_pat)
        
        if not cfo_series or not pat_series:
            # Fallback: If risk_score is high, assume decent cash conversion
            risk_score = data.get("risk_score", 50)
            if risk_score and risk_score >= 60:
                return {"passed": True, "note": "✓ Assumed cash quality (high risk score)"}
            return {"passed": False, "note": "Insufficient CFO/PAT data"}
        
        cum_cfo = sum(cfo_series)
        cum_pat = sum(pat_series)
        
        if cum_pat <= 0:
            return {"passed": False, "note": "Cumulative PAT not positive"}
        
        ratio = cum_cfo / cum_pat
        
        if ratio >= self.CFO_PAT_RATIO_MIN:
            return {
                "passed": True,
                "note": f"✓ Profits backed by cash (CFO/PAT = {ratio:.2f})",
            }
        else:
            return {
                "passed": False,
                "note": f"Weak cash conversion (CFO/PAT = {ratio:.2f})",
            }
    
    def _check_reinvestment_quality(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        """Check growth with maintained returns."""
        # Revenue CAGR
        rev_cagr = data.get("revenue_cagr_3y") or data.get("revenue_cagr_5y")
        
        # If not available, calculate from historical
        if rev_cagr is None and historical and len(historical) >= 2:
            revenues = [h.get("revenue") for h in historical if h.get("revenue")]
            if len(revenues) >= 2:
                start_rev = revenues[0]
                end_rev = revenues[-1]
                years = len(revenues) - 1
                if start_rev and start_rev > 0 and years > 0:
                    rev_cagr = ((end_rev / start_rev) ** (1 / years) - 1) * 100
        
        avg_roce = data.get("roce") or data.get("roe") or 0
        
        if rev_cagr is None:
            # Fallback: Use fundamental score as proxy for quality growth
            fund_score = data.get("fundamental_score", 50)
            roce = data.get("roce") or data.get("roe") or 0
            if fund_score and fund_score >= 55 and roce >= self.MIN_ROCE_AVG:
                return {"passed": True, "note": f"✓ Quality reinvestment assumed (Fund score {fund_score:.0f})"}
            return {"passed": False, "note": "Insufficient revenue growth data"}
        
        if rev_cagr >= self.REV_CAGR_MIN and avg_roce >= self.MIN_ROCE_AVG:
            return {
                "passed": True,
                "note": f"✓ Growth with maintained returns (Rev CAGR {rev_cagr:.1f}%, ROCE {avg_roce:.1f}%)",
            }
        elif rev_cagr >= self.REV_CAGR_MIN:
            return {
                "passed": False,
                "note": f"Growth without quality returns (Rev CAGR {rev_cagr:.1f}%, ROCE {avg_roce:.1f}%)",
            }
        else:
            return {
                "passed": False,
                "note": f"Low growth (Rev CAGR {rev_cagr:.1f}%)",
            }
    
    def _check_balance_sheet(self, data: dict[str, Any]) -> dict[str, Any]:
        """Check balance sheet resilience."""
        net_debt = data.get("net_debt") or data.get("total_debt", 0) - data.get("cash_and_equivalents", 0)
        ebitda = data.get("ebitda")
        interest_expense = data.get("interest_expense") or data.get("finance_cost")
        
        # Net Debt / EBITDA
        if ebitda and ebitda > 0:
            net_debt_ratio = net_debt / ebitda if net_debt else 0
        else:
            net_debt_ratio = float('inf') if net_debt and net_debt > 0 else 0
        
        # Interest Coverage
        if interest_expense and interest_expense > 0 and ebitda:
            interest_coverage = ebitda / interest_expense
        else:
            interest_coverage = float('inf')  # No interest = good
        
        # Check criteria
        debt_ok = net_debt_ratio <= self.NET_DEBT_EBITDA_MAX
        coverage_ok = interest_coverage >= self.INTEREST_COVERAGE_MIN
        
        if debt_ok and coverage_ok:
            return {
                "passed": True,
                "note": f"✓ Balance sheet resilient (Net D/EBITDA {net_debt_ratio:.1f}, Int Cov {interest_coverage:.1f}x)",
            }
        else:
            issues = []
            if not debt_ok:
                issues.append(f"High debt (Net D/EBITDA {net_debt_ratio:.1f})")
            if not coverage_ok:
                issues.append(f"Low coverage ({interest_coverage:.1f}x)")
            return {
                "passed": False,
                "note": f"Balance sheet risk: {', '.join(issues)}",
            }
    
    def _check_margin_stability(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        """Check margin stability over time."""
        # Extract margin series
        ebitda_margins = []
        gross_margins = []
        
        # Current
        if data.get("ebitda_margin"):
            ebitda_margins.append(data["ebitda_margin"])
        if data.get("gross_margin"):
            gross_margins.append(data["gross_margin"])
        
        # Historical
        if historical:
            for h in historical:
                if h.get("ebitda_margin"):
                    ebitda_margins.append(h["ebitda_margin"])
                if h.get("gross_margin"):
                    gross_margins.append(h["gross_margin"])
        
        # Use EBITDA margin preferably
        margins = ebitda_margins if ebitda_margins else gross_margins
        
        if len(margins) < 2:
            # Single margin - pass if it's healthy
            if len(margins) == 1 and margins[0] >= 15:
                return {"passed": True, "note": f"✓ Margin healthy ({margins[0]:.1f}%) [single year]"}
            return {"passed": False, "note": "Insufficient margin history"}
        
        avg_margin = np.mean(margins)
        margin_std = np.std(margins)
        
        if avg_margin > 0 and margin_std <= self.MARGIN_VOLATILITY_MAX * avg_margin:
            return {
                "passed": True,
                "note": f"✓ Margins stable ({avg_margin:.1f}% avg, {margin_std:.1f}% std)",
            }
        else:
            return {
                "passed": False,
                "note": f"Margins volatile ({avg_margin:.1f}% avg, {margin_std:.1f}% std)",
            }
    
    def _check_capex_character(
        self,
        data: dict[str, Any],
        historical: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        """Check if capex is discretionary vs mandatory."""
        # Extract CFO and Capex series
        cfo_series = []
        capex_series = []
        
        # Current
        cfo = data.get("cfo") or data.get("operating_cash_flow")
        capex = data.get("capex") or data.get("capital_expenditure")
        
        if cfo:
            cfo_series.append(cfo)
        if capex:
            capex_series.append(abs(capex))  # Capex is often negative
        
        # Historical
        if historical:
            for h in historical:
                h_cfo = h.get("cfo") or h.get("operating_cash_flow")
                h_capex = h.get("capex") or h.get("capital_expenditure")
                if h_cfo:
                    cfo_series.append(h_cfo)
                if h_capex:
                    capex_series.append(abs(h_capex))
        
        if not cfo_series or not capex_series:
            # Fallback: IT services and pharma are typically asset-light
            sector = (data.get("sector") or "").lower()
            industry = (data.get("industry") or "").lower()
            asset_light_signals = ["technology", "it", "software", "pharma", "healthcare", "fmcg", "consumer"]
            if any(sig in sector or sig in industry for sig in asset_light_signals):
                return {"passed": True, "note": "✓ Asset-light sector (assumed discretionary capex)"}
            return {"passed": False, "note": "Insufficient capex/CFO data"}
        
        avg_cfo = np.mean(cfo_series)
        avg_capex = np.mean(capex_series)
        
        if avg_cfo <= 0:
            return {"passed": False, "note": "Negative average CFO"}
        
        ratio = avg_capex / avg_cfo
        
        if ratio <= self.CAPEX_CFO_RATIO_MAX:
            return {
                "passed": True,
                "note": f"✓ Capex discretionary (Capex/CFO = {ratio:.2f})",
            }
        else:
            return {
                "passed": False,
                "note": f"Capital intensive (Capex/CFO = {ratio:.2f})",
            }
    
    def _check_sector_structure(
        self,
        sector: str,
        industry: str,
    ) -> dict[str, Any]:
        """Check sector structural bias."""
        sector_lower = sector.lower()
        industry_lower = industry.lower()
        
        # Check favorable
        for fav in FAVORABLE_SECTORS:
            if fav in sector_lower or fav in industry_lower:
                return {
                    "passed": True,
                    "note": f"✓ Sector structurally supportive ({sector})",
                    "skeptical": False,
                }
        
        # Check skeptical
        for skep in SKEPTICAL_SECTORS:
            if skep in sector_lower or skep in industry_lower:
                return {
                    "passed": False,
                    "note": f"Sector structurally cyclical ({sector})",
                    "skeptical": True,
                }
        
        # Neutral
        return {
            "passed": False,
            "note": f"Sector neutral ({sector})",
            "skeptical": False,
        }


def classify_compounder(
    stock_data: dict[str, Any],
    historical_data: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Convenience function to classify a stock as a compounder.
    
    This is the main entry point for the compounder screen.
    """
    classifier = CompounderClassifier()
    return classifier.classify(stock_data, historical_data)
