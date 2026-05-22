"""
Deterministic scoring functions.

Pure functions for scoring with full reproducibility.
"""

import logging
from typing import Any

import numpy as np

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


class Scorer:
    """
    Deterministic scorer with pure functions.
    
    All scoring functions are pure (no side effects) and deterministic.
    """
    
    def __init__(self):
        self.settings = get_settings()
    
    def percentile_score(
        self,
        value: float | None,
        all_values: list[float | None],
        higher_is_better: bool = True,
        missing_percentile: float = 0.0,
    ) -> float:
        """
        Calculate percentile-based score (0-100).
        
        Args:
            value: Subject value
            all_values: List of comparison values
            higher_is_better: Whether higher values are better
            missing_percentile: Score to assign if value is missing
        
        Returns:
            Percentile score (0-100)
        """
        if value is None:
            return missing_percentile
        
        # Filter valid values
        valid = [v for v in all_values if v is not None]
        
        if not valid:
            return 50.0  # Neutral if no comparison
        
        # Include subject value
        all_valid = valid + [value]
        all_valid.sort()
        
        # Calculate percentile
        rank = all_valid.index(value) + 1
        percentile = (rank / len(all_valid)) * 100
        
        if not higher_is_better:
            percentile = 100 - percentile
        
        return round(percentile, 1)
    
    def threshold_score(
        self,
        value: float | None,
        thresholds: list[tuple[float, float]],
        default: float = 50.0,
    ) -> float:
        """
        Calculate score based on thresholds.
        
        Args:
            value: Value to score
            thresholds: List of (threshold, score) tuples (sorted)
            default: Default score if value is None
        
        Returns:
            Score (0-100)
        """
        if value is None:
            return default
        
        for threshold, score in reversed(thresholds):
            if value >= threshold:
                return score
        
        return thresholds[0][1] if thresholds else default
    
    def linear_score(
        self,
        value: float | None,
        min_val: float,
        max_val: float,
        min_score: float = 0.0,
        max_score: float = 100.0,
        default: float = 50.0,
    ) -> float:
        """
        Calculate linear interpolated score.
        
        Args:
            value: Value to score
            min_val: Minimum value (corresponds to min_score)
            max_val: Maximum value (corresponds to max_score)
            min_score: Minimum score
            max_score: Maximum score
            default: Default if value is None
        
        Returns:
            Interpolated score
        """
        if value is None:
            return default
        
        if max_val == min_val:
            return (min_score + max_score) / 2
        
        # Clamp value to range
        clamped = max(min_val, min(max_val, value))
        
        # Linear interpolation
        ratio = (clamped - min_val) / (max_val - min_val)
        score = min_score + ratio * (max_score - min_score)
        
        return round(score, 1)
    
    def sigmoid_score(
        self,
        value: float | None,
        midpoint: float,
        steepness: float = 1.0,
        default: float = 50.0,
    ) -> float:
        """
        Calculate sigmoid-based score (smooth S-curve).
        
        Args:
            value: Value to score
            midpoint: Value at which score is 50
            steepness: How steep the transition is
            default: Default if value is None
        
        Returns:
            Score (0-100)
        """
        if value is None:
            return default
        
        x = (value - midpoint) * steepness
        sigmoid = 1 / (1 + np.exp(-x))
        
        return round(sigmoid * 100, 1)
    
    def penalty_function(
        self,
        base_score: float,
        conditions: list[tuple[bool, float]],
        min_score: float = 0.0,
    ) -> tuple[float, list[str]]:
        """
        Apply penalties to a base score.
        
        Args:
            base_score: Starting score
            conditions: List of (condition, penalty_amount) tuples
            min_score: Minimum allowed score after penalties
        
        Returns:
            Tuple of (adjusted_score, list of applied penalty descriptions)
        """
        score = base_score
        applied = []
        
        for condition, penalty in conditions:
            if condition:
                score -= penalty
                applied.append(f"Penalty: -{penalty}")
        
        return max(min_score, score), applied
    
    def smooth_penalty(
        self,
        value: float,
        threshold: float,
        max_penalty: float,
        penalty_rate: float = 1.0,
    ) -> float:
        """
        Calculate smooth (continuous) penalty based on how far value exceeds threshold.
        
        Args:
            value: The value to check
            threshold: Threshold above which penalty applies
            max_penalty: Maximum penalty
            penalty_rate: How quickly penalty increases
        
        Returns:
            Penalty amount (0 to max_penalty)
        """
        if value <= threshold:
            return 0.0
        
        # Smooth penalty using tanh
        excess = (value - threshold) * penalty_rate
        penalty = max_penalty * np.tanh(excess / max_penalty)
        
        return min(max_penalty, penalty)
    
    def composite_score(
        self,
        components: dict[str, float],
        weights: dict[str, float],
    ) -> tuple[float, dict[str, float]]:
        """
        Calculate weighted composite score.
        
        Args:
            components: Dictionary of component scores
            weights: Dictionary of component weights (must sum to 1)
        
        Returns:
            Tuple of (composite_score, contributions_dict)
        """
        contributions = {}
        total = 0.0
        
        for name, score in components.items():
            weight = weights.get(name, 0)
            contribution = score * weight
            contributions[name] = contribution
            total += contribution
        
        return round(total, 1), contributions
    
    def normalize_scores(
        self,
        scores: list[float],
        target_mean: float = 50.0,
        target_std: float = 20.0,
    ) -> list[float]:
        """
        Normalize scores to have target mean and standard deviation.
        
        Args:
            scores: List of scores to normalize
            target_mean: Target mean
            target_std: Target standard deviation
        
        Returns:
            Normalized scores
        """
        if not scores:
            return []
        
        arr = np.array(scores)
        
        current_mean = np.mean(arr)
        current_std = np.std(arr)
        
        if current_std == 0:
            return [target_mean] * len(scores)
        
        # Z-score then transform
        normalized = (arr - current_mean) / current_std
        transformed = normalized * target_std + target_mean
        
        # Clamp to 0-100
        transformed = np.clip(transformed, 0, 100)
        
        return [round(x, 1) for x in transformed]
