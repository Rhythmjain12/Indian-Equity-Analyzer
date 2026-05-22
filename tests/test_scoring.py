"""Tests for the scoring module."""

import pytest
from unittest.mock import MagicMock

from equity_analyzer.scoring.scorer import Scorer
from equity_analyzer.scoring.combined_score import CombinedScoreCalculator
from equity_analyzer.scoring.data_quality import DataQualityAssessor


class TestScorer:
    """Test the Scorer class."""
    
    def setup_method(self):
        self.scorer = Scorer()
    
    def test_percentile_score_basic(self):
        """Test basic percentile calculation."""
        value = 75
        all_values = [50, 60, 70, 80, 90, 100]
        
        result = self.scorer.percentile_score(value, all_values)
        
        # 75 is between 70 and 80, so should be around 50th percentile
        assert 40 <= result <= 60
    
    def test_percentile_score_missing_value(self):
        """Test handling of None value."""
        result = self.scorer.percentile_score(None, [1, 2, 3], missing_percentile=25.0)
        
        assert result == 25.0
    
    def test_percentile_score_higher_is_better(self):
        """Test higher_is_better flag."""
        value = 90
        all_values = [10, 20, 30, 40, 50]
        
        result_higher = self.scorer.percentile_score(value, all_values, higher_is_better=True)
        result_lower = self.scorer.percentile_score(value, all_values, higher_is_better=False)
        
        assert result_higher > 80
        assert result_lower < 20
    
    def test_threshold_score(self):
        """Test threshold-based scoring."""
        thresholds = [
            (0, 20),
            (25, 40),
            (50, 60),
            (75, 80),
            (90, 100),
        ]
        
        assert self.scorer.threshold_score(10, thresholds) == 20
        assert self.scorer.threshold_score(30, thresholds) == 40
        assert self.scorer.threshold_score(95, thresholds) == 100
    
    def test_linear_score(self):
        """Test linear interpolation scoring."""
        # Value at midpoint should give midpoint score
        result = self.scorer.linear_score(50, min_val=0, max_val=100)
        assert result == 50.0
        
        # Value at max should give max score
        result = self.scorer.linear_score(100, min_val=0, max_val=100)
        assert result == 100.0
        
        # Value at min should give min score
        result = self.scorer.linear_score(0, min_val=0, max_val=100)
        assert result == 0.0
    
    def test_sigmoid_score(self):
        """Test sigmoid scoring."""
        # At midpoint, should be 50
        result = self.scorer.sigmoid_score(50, midpoint=50)
        assert 49 <= result <= 51
        
        # Above midpoint should be > 50
        result = self.scorer.sigmoid_score(80, midpoint=50)
        assert result > 50
    
    def test_smooth_penalty(self):
        """Test smooth penalty calculation."""
        # Below threshold - no penalty
        assert self.scorer.smooth_penalty(10, threshold=20, max_penalty=20) == 0
        
        # Above threshold - some penalty
        penalty = self.scorer.smooth_penalty(30, threshold=20, max_penalty=20)
        assert 0 < penalty <= 20
    
    def test_composite_score(self):
        """Test weighted composite scoring."""
        components = {
            "fundamental": 80,
            "competitive": 70,
            "risk": 60,
        }
        weights = {
            "fundamental": 0.4,
            "competitive": 0.3,
            "risk": 0.3,
        }
        
        score, contributions = self.scorer.composite_score(components, weights)
        
        expected = 80 * 0.4 + 70 * 0.3 + 60 * 0.3
        assert abs(score - expected) < 0.1


class TestCombinedScoreCalculator:
    """Test the Combined Score Calculator."""
    
    def setup_method(self):
        self.calc = CombinedScoreCalculator()
    
    def test_calculate_basic(self):
        """Test basic score calculation."""
        pillar_scores = {
            "fundamental": 80,
            "competitive": 70,
            "risk": 65,
            "valuation": 75,
            "forecast": 60,
        }
        
        result = self.calc.calculate(pillar_scores)
        
        assert "combined_score" in result
        assert 0 <= result["combined_score"] <= 100
        assert "rating" in result
        assert "pillar_contributions" in result
    
    def test_calculate_with_missing_pillars(self):
        """Test calculation with missing pillar scores."""
        pillar_scores = {
            "fundamental": 80,
            "competitive": 70,
        }
        
        result = self.calc.calculate(pillar_scores)
        
        # Should handle missing pillars gracefully
        assert "combined_score" in result
    
    def test_rating_determination(self):
        """Test rating determination based on score."""
        # High score should get Strong Buy
        high_scores = {
            "fundamental": 90,
            "competitive": 85,
            "risk": 80,
            "valuation": 85,
            "forecast": 75,
        }
        result = self.calc.calculate(high_scores)
        assert result["rating"]["category"] in ["strong_buy", "buy"]
        
        # Low score should get Avoid or High Risk
        low_scores = {
            "fundamental": 30,
            "competitive": 25,
            "risk": 20,
            "valuation": 35,
            "forecast": 30,
        }
        result = self.calc.calculate(low_scores)
        assert result["rating"]["category"] in ["avoid", "high_risk"]


class TestDataQualityAssessor:
    """Test the Data Quality Assessor."""
    
    def setup_method(self):
        self.assessor = DataQualityAssessor()
    
    def test_assess_complete_data(self):
        """Test assessment with complete data."""
        stock_data = {
            "revenue": 10000,
            "ebitda": 2000,
            "net_profit": 1000,
            "eps": 10,
            "cfo": 1500,
            "fcf": 500,
            "total_assets": 50000,
            "total_equity": 20000,
            "total_debt": 10000,
            "roe": 15,
            "roce": 18,
            "ebitda_margin": 20,
            "debt_to_equity": 0.5,
            "interest_coverage": 5,
            "market_cap": 100000,
            "sector": "Technology",
            "industry": "IT Services",
            "promoter_holding": 60,
            "promoter_pledge": 0,
            "volume": 1000000,
            "current_price": 100,
            "pe_ratio": 20,
            "pb_ratio": 2.5,
            "book_value": 40,
        }
        
        result = self.assessor.assess(stock_data)
        
        assert result["completeness_score"] > 80
        assert result["confidence"] in ["HIGH", "MEDIUM"]
    
    def test_assess_incomplete_data(self):
        """Test assessment with incomplete data."""
        stock_data = {
            "revenue": 10000,
            "market_cap": 100000,
        }
        
        result = self.assessor.assess(stock_data)
        
        assert result["completeness_score"] < 50
        assert len(result["data_gaps"]) > 0
    
    def test_should_flag_for_review(self):
        """Test review flagging logic."""
        # Low completeness should trigger review
        low_quality = {
            "completeness_score": 40,
            "confidence": "LOW",
            "category_scores": {"fundamental": 20},
            "data_gaps": [],
        }
        
        should_flag, reason = self.assessor.should_flag_for_review(low_quality)
        assert should_flag
        assert reason is not None
