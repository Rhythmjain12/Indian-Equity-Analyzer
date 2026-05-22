"""Tests for the analysis engines."""

import pytest
from unittest.mock import MagicMock

from equity_analyzer.analysis.fundamental import FundamentalAnalyzer
from equity_analyzer.analysis.competitive import CompetitiveAnalyzer
from equity_analyzer.analysis.risk import RiskAnalyzer
from equity_analyzer.analysis.valuation import ValuationAnalyzer
from equity_analyzer.features.derived_metrics import DerivedMetricsCalculator


class TestFundamentalAnalyzer:
    """Test the Fundamental Analyzer."""
    
    def setup_method(self):
        self.analyzer = FundamentalAnalyzer()
    
    def test_analyze_strong_fundamentals(self):
        """Test analysis of a company with strong fundamentals."""
        stock_data = {
            "revenue": 10000,
            "ebitda": 2500,
            "ebitda_margin": 25,
            "net_profit": 1500,
            "eps": 15,
            "roe": 22,
            "roce": 25,
            "cfo": 2000,
            "fcf": 1000,
            "debt_to_equity": 0.3,
            "interest_coverage": 8,
        }
        
        historical = [
            {"revenue": 8000, "net_profit": 1200, "roce": 23, "cfo": 1500},
            {"revenue": 6500, "net_profit": 900, "roce": 21, "cfo": 1200},
        ]
        
        result = self.analyzer.analyze(stock_data, historical, [])
        
        assert result["score"] > 60
        assert len(result.get("positives", [])) > 0
    
    def test_analyze_weak_fundamentals(self):
        """Test analysis of a company with weak fundamentals."""
        stock_data = {
            "revenue": 10000,
            "ebitda": 500,
            "ebitda_margin": 5,
            "net_profit": 100,
            "roe": 5,
            "roce": 6,
            "cfo": 50,  # CFO < Net Profit
            "fcf": -500,
            "debt_to_equity": 2.5,
            "interest_coverage": 1.5,
        }
        
        historical = [
            {"revenue": 9000, "net_profit": 200, "cfo": 100},
            {"revenue": 8500, "net_profit": 300, "cfo": 150},
        ]
        
        result = self.analyzer.analyze(stock_data, historical, [])
        
        assert result["score"] < 50
        assert len(result.get("warnings", [])) > 0


class TestRiskAnalyzer:
    """Test the Risk Analyzer."""
    
    def setup_method(self):
        self.analyzer = RiskAnalyzer()
    
    def test_analyze_low_risk(self):
        """Test analysis of a low-risk company."""
        stock_data = {
            "debt_to_equity": 0.2,
            "interest_coverage": 10,
            "promoter_holding": 70,
            "promoter_pledge": 0,
            "avg_volume": 1000000,
            "market_cap": 100000000000,
        }
        
        historical = [
            {"net_profit": 1000},
            {"net_profit": 900},
            {"net_profit": 800},
        ]
        
        result = self.analyzer.analyze(stock_data, historical)
        
        # Low risk = high score (inverted)
        assert result["score"] > 60
    
    def test_analyze_high_risk_promoter_pledge(self):
        """Test detection of high promoter pledge risk."""
        stock_data = {
            "debt_to_equity": 0.5,
            "interest_coverage": 5,
            "promoter_holding": 60,
            "promoter_pledge": 55,  # High pledge
            "avg_volume": 100000,
            "market_cap": 50000000000,
        }
        
        result = self.analyzer.analyze(stock_data, [])
        
        # High risk = low score
        assert result["score"] < 50
        assert any("pledge" in w.lower() for w in result.get("warnings", []))
    
    def test_red_flags_critical(self):
        """Test that critical risks are flagged."""
        stock_data = {
            "debt_to_equity": 3.0,
            "interest_coverage": 0.8,  # Cannot cover interest
            "promoter_holding": 20,
            "promoter_pledge": 80,
        }
        
        result = self.analyzer.analyze(stock_data, [])
        
        assert len(result.get("red_flags", [])) > 0


class TestValuationAnalyzer:
    """Test the Valuation Analyzer."""
    
    def setup_method(self):
        self.analyzer = ValuationAnalyzer()
    
    def test_relative_valuation_undervalued(self):
        """Test detection of undervalued stock."""
        stock_data = {
            "current_price": 100,
            "eps": 10,
            "pe_ratio": 10,  # Low P/E
            "pb_ratio": 1.2,
            "book_value": 83,
        }
        
        peers = [
            {"pe_ratio": 20, "pb_ratio": 2.5},
            {"pe_ratio": 25, "pb_ratio": 3.0},
            {"pe_ratio": 22, "pb_ratio": 2.8},
        ]
        
        result = self.analyzer.analyze(stock_data, [], peers)
        
        # Should score high for undervaluation
        assert result["score"] > 60
        assert any("discount" in p.lower() for p in result.get("positives", []))
    
    def test_dcf_valuation(self):
        """Test DCF valuation calculation."""
        stock_data = {
            "current_price": 100,
            "fcf": 10000000,  # 1 Cr FCF
            "shares_outstanding": 1000000,
            "beta": 1.0,
        }
        
        historical = [
            {"fcf": 9000000},
            {"fcf": 8000000},
        ]
        
        result = self.analyzer.analyze(stock_data, historical, [], risk_free_rate=7.0)
        
        assert result.get("dcf_valuation") is not None
        # If positive FCF business, should have fair value
        if result.get("fair_value"):
            assert result["fair_value"] > 0


class TestDerivedMetricsCalculator:
    """Test derived metrics calculations."""
    
    def setup_method(self):
        self.calc = DerivedMetricsCalculator()
    
    def test_piotroski_f_score_strong(self):
        """Test Piotroski F-Score for strong company."""
        current = {
            "roa": 12,
            "cfo": 2000,
            "net_profit": 1500,
            "debt_to_equity": 0.3,
            "current_ratio": 2.0,
            "shares_outstanding": 1000000,
            "ebitda_margin": 25,
            "asset_turnover": 1.2,
        }
        
        previous = {
            "roa": 10,
            "debt_to_equity": 0.4,
            "current_ratio": 1.8,
            "shares_outstanding": 1000000,
            "ebitda_margin": 22,
            "asset_turnover": 1.1,
        }
        
        result = self.calc.calculate_piotroski_f_score(current, previous)
        
        assert result["f_score"] >= 5
        assert result["max_score"] == 9
    
    def test_altman_z_score_safe(self):
        """Test Altman Z-Score for safe company."""
        data = {
            "working_capital": 5000,
            "total_assets": 20000,
            "retained_earnings": 8000,
            "ebit": 3000,
            "market_cap": 50000,
            "total_liabilities": 10000,
            "revenue": 25000,
        }
        
        result = self.calc.calculate_altman_z_score(data)
        
        assert result["z_score"] > 2.99  # Safe zone
        assert "safe" in result["interpretation"].lower()
    
    def test_cagr_calculation(self):
        """Test CAGR calculation."""
        values = [100, 110, 121, 133, 146]  # ~10% growth
        
        cagr = self.calc.calculate_cagr(values)
        
        assert cagr is not None
        assert 9 < cagr < 11  # Should be ~10%
    
    def test_fcf_metrics(self):
        """Test FCF metrics calculation."""
        data = {
            "cfo": 1000,
            "capex": 300,
            "revenue": 5000,
            "market_cap": 10000,
        }
        
        result = self.calc.calculate_fcf_metrics(data)
        
        assert result["fcf"] == 700
        assert result["fcf_margin"] == 14.0  # 700/5000
        assert result["fcf_yield"] == 7.0  # 700/10000
