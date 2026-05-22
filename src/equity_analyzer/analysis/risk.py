"""
Risk Analysis Engine (20% weight, inverted).

Higher risk = Lower score.
Analyzes:
- Financial leverage risk
- Earnings volatility
- Governance & promoter risk
- Regulatory risk
- Liquidity risk
"""

import logging
from typing import Any

import numpy as np

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


class RiskAnalyzer:
    """
    Risk Analysis Engine.
    
    Weight: 20% of combined score
    Score is inverted: Risk Score = 100 - (Average Severity × 10)
    
    Risk dimensions analyzed:
    - Financial leverage
    - Earnings volatility
    - Governance & promoter risk
    - Regulatory exposure
    - Industry cyclicality
    - Liquidity risk
    """
    
    WEIGHT = 0.20
    
    def __init__(self):
        self.settings = get_settings()
    
    def analyze(
        self,
        stock_data: dict[str, Any],
        historical_data: list[dict[str, Any]],
        sector_info: dict[str, Any] | None = None,
        news_data: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Perform risk analysis on a stock.
        
        Args:
            stock_data: Current stock data
            historical_data: Historical data for volatility analysis
            sector_info: Sector-level risk information
            news_data: Recent news for regulatory risk detection
        
        Returns:
            Analysis result with risk flags and inverted score
        """
        analysis = {
            "score": 0,  # Will be calculated as inverted
            "max_score": 100,
            "risk_dimensions": {},
            "red_flags": [],
            "warnings": [],
            "breakdown": {},
            "requires_human_review": False,
            "review_reason": None,
        }
        
        # Analyze each risk dimension (severity 1-10)
        risk_scores = {}
        
        # 1. Financial Leverage Risk
        leverage_risk = self._assess_leverage_risk(stock_data)
        risk_scores["leverage"] = leverage_risk
        
        # 2. Earnings Volatility Risk
        volatility_risk = self._assess_volatility_risk(historical_data)
        risk_scores["volatility"] = volatility_risk
        
        # 3. Governance & Promoter Risk
        governance_risk = self._assess_governance_risk(stock_data)
        risk_scores["governance"] = governance_risk
        
        # 4. Regulatory Risk
        regulatory_risk = self._assess_regulatory_risk(stock_data, news_data)
        risk_scores["regulatory"] = regulatory_risk
        
        # 5. Liquidity Risk
        liquidity_risk = self._assess_liquidity_risk(stock_data)
        risk_scores["liquidity"] = liquidity_risk
        
        # Calculate average severity
        severities = [r["severity"] for r in risk_scores.values()]
        avg_severity = np.mean(severities) if severities else 5
        
        # Inverted score: higher risk = lower score
        risk_score = 100 - (avg_severity * 10)
        risk_score = max(0, min(100, risk_score))
        
        analysis["score"] = round(risk_score, 1)
        analysis["risk_dimensions"] = risk_scores
        analysis["breakdown"]["average_severity"] = avg_severity
        
        # Collect red flags and warnings
        for dim_name, dim_result in risk_scores.items():
            if dim_result["severity"] >= 8:
                analysis["red_flags"].append({
                    "dimension": dim_name,
                    "description": dim_result.get("description", ""),
                    "severity": dim_result["severity"],
                    "evidence": dim_result.get("evidence", []),
                })
            
            analysis["warnings"].extend(dim_result.get("warnings", []))
        
        # Check if human review is needed
        if analysis["red_flags"]:
            max_severity = max(rf["severity"] for rf in analysis["red_flags"])
            if max_severity >= 9:
                analysis["requires_human_review"] = True
                analysis["review_reason"] = f"Critical red flag: {analysis['red_flags'][0]['description']}"
        
        return analysis
    
    def _assess_leverage_risk(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Assess financial leverage risk."""
        result = {
            "severity": 3,  # Default low-medium
            "description": "",
            "evidence": [],
            "warnings": [],
        }
        
        debt_equity = data.get("debt_to_equity")
        net_debt_ebitda = data.get("net_debt_ebitda")
        interest_coverage = data.get("interest_coverage")
        
        severity = 3
        
        # Debt/Equity assessment
        if debt_equity is not None:
            result["evidence"].append({
                "metric": "debt_to_equity",
                "value": debt_equity,
            })
            
            if debt_equity > 2.0:
                severity = max(severity, 8)
                result["warnings"].append(f"Very high leverage: D/E = {debt_equity:.2f}")
            elif debt_equity > 1.5:
                severity = max(severity, 6)
                result["warnings"].append(f"High leverage: D/E = {debt_equity:.2f}")
            elif debt_equity > 1.0:
                severity = max(severity, 5)
            elif debt_equity < 0.3:
                severity = min(severity, 2)
        
        # Net Debt/EBITDA assessment
        if net_debt_ebitda is not None:
            result["evidence"].append({
                "metric": "net_debt_ebitda",
                "value": net_debt_ebitda,
            })
            
            if net_debt_ebitda > 4:
                severity = max(severity, 8)
                result["warnings"].append(f"High Net Debt/EBITDA: {net_debt_ebitda:.1f}x")
            elif net_debt_ebitda > 3:
                severity = max(severity, 6)
        
        # Interest Coverage assessment
        if interest_coverage is not None:
            result["evidence"].append({
                "metric": "interest_coverage",
                "value": interest_coverage,
            })
            
            if interest_coverage < 1.5:
                severity = max(severity, 9)
                result["warnings"].append(f"Critical interest coverage: {interest_coverage:.1f}x")
            elif interest_coverage < 2.5:
                severity = max(severity, 7)
                result["warnings"].append(f"Weak interest coverage: {interest_coverage:.1f}x")
        
        result["severity"] = severity
        result["description"] = self._get_severity_description(severity, "leverage")
        
        return result
    
    def _assess_volatility_risk(
        self,
        historical: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Assess earnings and revenue volatility risk."""
        result = {
            "severity": 3,
            "description": "",
            "evidence": [],
            "warnings": [],
        }
        
        # Get historical earnings
        earnings = [h.get("net_profit") for h in historical if h.get("net_profit") is not None]
        revenues = [h.get("revenue") for h in historical if h.get("revenue") is not None]
        
        severity = 3
        
        # Earnings volatility
        if len(earnings) >= 3:
            mean_earnings = np.mean(earnings)
            std_earnings = np.std(earnings)
            cv = std_earnings / abs(mean_earnings) if mean_earnings != 0 else float("inf")
            
            result["evidence"].append({
                "metric": "earnings_cv",
                "value": cv,
            })
            
            if cv > 0.8:
                severity = max(severity, 8)
                result["warnings"].append("Highly volatile earnings")
            elif cv > 0.5:
                severity = max(severity, 6)
                result["warnings"].append("Moderate earnings volatility")
            elif cv < 0.2:
                severity = min(severity, 2)
            
            # Check for losses
            loss_years = sum(1 for e in earnings if e < 0)
            if loss_years >= 2:
                severity = max(severity, 7)
                result["warnings"].append(f"Losses in {loss_years} periods")
        
        # Revenue volatility
        if len(revenues) >= 3:
            mean_rev = np.mean(revenues)
            std_rev = np.std(revenues)
            rev_cv = std_rev / mean_rev if mean_rev > 0 else 0
            
            result["evidence"].append({
                "metric": "revenue_cv",
                "value": rev_cv,
            })
            
            if rev_cv > 0.4:
                severity = max(severity, 6)
                result["warnings"].append("Revenue volatility detected")
        
        result["severity"] = severity
        result["description"] = self._get_severity_description(severity, "volatility")
        
        return result
    
    def _assess_governance_risk(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Assess governance and promoter risk."""
        result = {
            "severity": 3,
            "description": "",
            "evidence": [],
            "warnings": [],
        }
        
        promoter_holding = data.get("promoter_holding")
        promoter_pledge = data.get("promoter_pledge")
        
        severity = 3
        
        # Promoter holding
        if promoter_holding is not None:
            result["evidence"].append({
                "metric": "promoter_holding",
                "value": promoter_holding,
            })
            
            if promoter_holding < 25:
                severity = max(severity, 6)
                result["warnings"].append(f"Low promoter holding: {promoter_holding:.1f}%")
            elif promoter_holding > 70:
                severity = min(severity, 2)
        
        # Promoter pledge - critical metric
        if promoter_pledge is not None:
            result["evidence"].append({
                "metric": "promoter_pledge",
                "value": promoter_pledge,
            })
            
            if promoter_pledge > 50:
                # Apply smooth penalty
                severity = max(severity, 9)
                result["warnings"].append(f"CRITICAL: High promoter pledge: {promoter_pledge:.1f}%")
            elif promoter_pledge > 30:
                severity = max(severity, 7)
                result["warnings"].append(f"High promoter pledge: {promoter_pledge:.1f}%")
            elif promoter_pledge > 15:
                severity = max(severity, 5)
                result["warnings"].append(f"Elevated promoter pledge: {promoter_pledge:.1f}%")
            elif promoter_pledge > 0:
                severity = max(severity, 4)
        
        result["severity"] = severity
        result["description"] = self._get_severity_description(severity, "governance")
        
        return result
    
    def _assess_regulatory_risk(
        self,
        data: dict[str, Any],
        news_data: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        """Assess regulatory and compliance risk."""
        result = {
            "severity": 3,
            "description": "",
            "evidence": [],
            "warnings": [],
        }
        
        severity = 3
        
        # Check for audit qualifications (would need to be in data)
        audit_qualified = data.get("audit_qualified", False)
        if audit_qualified:
            severity = max(severity, 8)
            result["warnings"].append("Audit qualification detected")
            result["evidence"].append({
                "metric": "audit_qualified",
                "value": True,
            })
        
        # Check news for regulatory keywords
        if news_data:
            regulatory_keywords = [
                "sebi", "rbi action", "penalty", "fraud", "investigation",
                "enforcement", "violation", "ban", "suspended",
            ]
            
            regulatory_news = []
            for news in news_data[:20]:
                title = (news.get("title", "") + " " + news.get("summary", "")).lower()
                if any(kw in title for kw in regulatory_keywords):
                    regulatory_news.append(news)
            
            if regulatory_news:
                severity = max(severity, 7)
                result["warnings"].append(f"Regulatory news detected ({len(regulatory_news)} items)")
                result["evidence"].append({
                    "metric": "regulatory_news_count",
                    "value": len(regulatory_news),
                })
        
        # Industry regulatory risk (certain sectors have higher baseline)
        sector = data.get("sector", "").lower()
        high_reg_sectors = ["banking", "financial services", "pharmaceuticals", "telecom"]
        
        if any(s in sector for s in high_reg_sectors):
            severity = max(severity, 4)
            result["evidence"].append({
                "metric": "high_regulation_sector",
                "value": sector,
            })
        
        result["severity"] = severity
        result["description"] = self._get_severity_description(severity, "regulatory")
        
        return result
    
    def _assess_liquidity_risk(
        self,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Assess trading liquidity risk."""
        result = {
            "severity": 3,
            "description": "",
            "evidence": [],
            "warnings": [],
        }
        
        avg_volume = data.get("avg_volume")
        market_cap = data.get("market_cap", 0)
        
        severity = 3
        
        # Volume assessment
        if avg_volume is not None:
            result["evidence"].append({
                "metric": "avg_volume",
                "value": avg_volume,
            })
            
            if avg_volume < 10_000:
                severity = max(severity, 8)
                result["warnings"].append("Very low trading volume - liquidity risk")
            elif avg_volume < 50_000:
                severity = max(severity, 6)
                result["warnings"].append("Low trading volume")
            elif avg_volume < 100_000:
                severity = max(severity, 4)
        
        # Market cap category
        if market_cap:
            result["evidence"].append({
                "metric": "market_cap",
                "value": market_cap,
            })
            
            # Small caps have higher liquidity risk
            if market_cap < 5_000_000_000:  # < 500 Cr
                severity = max(severity, 5)
            elif market_cap < 20_000_000_000:  # < 2000 Cr
                severity = max(severity, 4)
        
        result["severity"] = severity
        result["description"] = self._get_severity_description(severity, "liquidity")
        
        return result
    
    def _get_severity_description(
        self,
        severity: int,
        dimension: str,
    ) -> str:
        """Get human-readable severity description."""
        if severity <= 2:
            return f"Very low {dimension} risk"
        elif severity <= 4:
            return f"Low {dimension} risk"
        elif severity <= 6:
            return f"Moderate {dimension} risk"
        elif severity <= 8:
            return f"High {dimension} risk"
        else:
            return f"Critical {dimension} risk"
