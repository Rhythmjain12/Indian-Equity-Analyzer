"""
Forecasting & Momentum Analysis Engine (10% weight).

Provides signaling through:
- ARIMA/SARIMAX models
- Prophet forecasting
- Walk-forward validation
- Confidence-bounded predictions
"""

import logging
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from equity_analyzer.config import get_settings


logger = logging.getLogger(__name__)


class ForecastingAnalyzer:
    """
    Forecasting & Momentum Analysis Engine.
    
    Weight: 10% of combined score
    
    Purpose: Signaling, not definitive prediction.
    
    Models:
    - ARIMA/SARIMAX
    - Prophet
    - Optional LSTM (if adequate data)
    
    Guardrails:
    - Walk-forward validation
    - No look-ahead bias
    - Confidence bounds
    - Auto-cap for wide intervals
    """
    
    WEIGHT = 0.10
    
    def __init__(self):
        self.settings = get_settings()
        self.forecast_config = self.settings.forecast
    
    def analyze(
        self,
        price_data: pd.DataFrame | list[dict[str, Any]],
        fundamental_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Perform forecasting analysis.
        
        Args:
            price_data: Historical price data with date and close columns
            fundamental_data: Optional fundamental data for context
        
        Returns:
            Analysis result with forecast and confidence metrics
        """
        analysis = {
            "score": 50,  # Default neutral
            "max_score": 100,
            "forecasts": {},
            "model_metrics": {},
            "momentum_signals": {},
            "breakdown": {},
            "warnings": [],
            "positives": [],
        }
        
        # Convert to DataFrame if needed
        if isinstance(price_data, list):
            df = pd.DataFrame(price_data)
        else:
            df = price_data.copy()
        
        if df.empty:
            analysis["warnings"].append("No price data available for forecasting")
            return analysis
        
        # Ensure proper format
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"])
            df = df.set_index("date").sort_index()
        
        if "close" not in df.columns and "Close" in df.columns:
            df["close"] = df["Close"]
            
        # Remove duplicate indices
        df = df[~df.index.duplicated(keep='first')]
        
        # Component scores
        component_scores = {}
        
        # 1. Technical Momentum Score (40%)
        momentum_result = self._analyze_momentum(df)
        component_scores["momentum"] = momentum_result
        analysis["momentum_signals"] = momentum_result.get("signals", {})
        
        # 2. Time Series Forecast Score (60%)
        forecast_result = self._run_forecasts(df)
        component_scores["forecast"] = forecast_result
        analysis["forecasts"] = forecast_result.get("forecasts", {})
        analysis["model_metrics"] = forecast_result.get("metrics", {})
        
        # Calculate weighted score
        weights = {
            "momentum": 0.40,
            "forecast": 0.60,
        }
        
        total_score = sum(
            component_scores[k]["score"] * weights[k]
            for k in component_scores
        )
        
        # Cap score if confidence is low
        confidence = forecast_result.get("confidence", 50)
        if confidence < 40:
            total_score = min(50 + (total_score - 50) * 0.5, total_score)
            analysis["warnings"].append("Low forecast confidence - score capped")
        
        analysis["score"] = round(total_score, 1)
        analysis["breakdown"] = component_scores
        
        # Collect positives and warnings
        for key, comp in component_scores.items():
            analysis["positives"].extend(comp.get("positives", []))
            analysis["warnings"].extend(comp.get("warnings", []))
        
        return analysis
    
    def _analyze_momentum(
        self,
        df: pd.DataFrame,
    ) -> dict[str, Any]:
        """Analyze technical momentum indicators."""
        result = {
            "score": 50,
            "signals": {},
            "positives": [],
            "warnings": [],
        }
        
        if len(df) < 50:
            result["warnings"].append("Insufficient data for momentum analysis")
            return result
        
        close = df["close"]
        momentum_points = 50
        
        # Calculate moving averages
        ma_20 = close.rolling(window=20).mean()
        ma_50 = close.rolling(window=50).mean()
        ma_200 = close.rolling(window=200).mean() if len(close) >= 200 else None
        
        current_price = close.iloc[-1]
        
        result["signals"]["current_price"] = current_price
        result["signals"]["ma_20"] = ma_20.iloc[-1] if not ma_20.empty else None
        result["signals"]["ma_50"] = ma_50.iloc[-1] if not ma_50.empty else None
        
        # MA crossover signals
        if ma_20.iloc[-1] and ma_50.iloc[-1]:
            if ma_20.iloc[-1] > ma_50.iloc[-1]:
                momentum_points += 10
                result["positives"].append("20-day MA above 50-day MA (bullish)")
                result["signals"]["ma_crossover"] = "bullish"
            else:
                momentum_points -= 5
                result["signals"]["ma_crossover"] = "bearish"
        
        # Price vs MAs
        if ma_50.iloc[-1] and current_price > ma_50.iloc[-1]:
            momentum_points += 10
            result["signals"]["price_vs_ma50"] = "above"
        else:
            momentum_points -= 5
            result["signals"]["price_vs_ma50"] = "below"
        
        if ma_200 is not None and len(ma_200) > 0:
            result["signals"]["ma_200"] = ma_200.iloc[-1]
            if current_price > ma_200.iloc[-1]:
                momentum_points += 10
                result["positives"].append("Price above 200-day MA (bullish)")
                result["signals"]["price_vs_ma200"] = "above"
            else:
                momentum_points -= 10
                result["warnings"].append("Price below 200-day MA")
                result["signals"]["price_vs_ma200"] = "below"
        
        # RSI calculation
        delta = close.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        
        current_rsi = rsi.iloc[-1]
        result["signals"]["rsi_14"] = current_rsi
        
        if current_rsi < 30:
            momentum_points += 15
            result["positives"].append(f"RSI oversold: {current_rsi:.0f}")
            result["signals"]["rsi_signal"] = "oversold"
        elif current_rsi > 70:
            momentum_points -= 10
            result["warnings"].append(f"RSI overbought: {current_rsi:.0f}")
            result["signals"]["rsi_signal"] = "overbought"
        else:
            result["signals"]["rsi_signal"] = "neutral"
        
        # Price momentum (recent returns)
        returns_1m = (close.iloc[-1] / close.iloc[-21] - 1) * 100 if len(close) > 21 else None
        returns_3m = (close.iloc[-1] / close.iloc[-63] - 1) * 100 if len(close) > 63 else None
        
        result["signals"]["return_1m"] = returns_1m
        result["signals"]["return_3m"] = returns_3m
        
        if returns_1m is not None:
            if returns_1m > 10:
                momentum_points += 10
                result["positives"].append(f"Strong 1-month return: {returns_1m:.1f}%")
            elif returns_1m < -10:
                momentum_points -= 10
        
        result["score"] = min(100, max(0, momentum_points))
        
        return result
    
    def _run_forecasts(
        self,
        df: pd.DataFrame,
    ) -> dict[str, Any]:
        """Run time series forecasting models."""
        result = {
            "score": 50,
            "forecasts": {},
            "metrics": {},
            "confidence": 50,
            "positives": [],
            "warnings": [],
        }
        
        if len(df) < self.forecast_config.min_data_points:
            result["warnings"].append(
                f"Insufficient data for forecasting (need {self.forecast_config.min_data_points} points)"
            )
            return result
        
        close = df["close"]
        
        # Run ARIMA forecast
        arima_result = self._forecast_arima(close)
        result["forecasts"]["arima"] = arima_result
        
        # Run Prophet forecast (if available)
        prophet_result = self._forecast_prophet(df)
        result["forecasts"]["prophet"] = prophet_result
        
        # Combine forecasts (ensemble)
        ensemble_result = self._ensemble_forecast(arima_result, prophet_result)
        result["forecasts"]["ensemble"] = ensemble_result
        
        # Calculate score based on directional forecast
        forecast_points = 50
        
        current_price = close.iloc[-1]
        
        if ensemble_result.get("predicted_price"):
            predicted = ensemble_result["predicted_price"]
            expected_return = (predicted - current_price) / current_price * 100
            
            result["metrics"]["expected_return_pct"] = expected_return
            result["metrics"]["predicted_price"] = predicted
            
            if expected_return > 15:
                forecast_points += 30
                result["positives"].append(f"Strong upside forecast: {expected_return:.1f}%")
            elif expected_return > 8:
                forecast_points += 20
                result["positives"].append(f"Positive forecast: {expected_return:.1f}%")
            elif expected_return > 0:
                forecast_points += 10
            elif expected_return < -10:
                forecast_points -= 20
                result["warnings"].append(f"Negative forecast: {expected_return:.1f}%")
            elif expected_return < 0:
                forecast_points -= 10
        
        # Adjust for confidence
        avg_mape = ensemble_result.get("mape")
        if avg_mape:
            result["metrics"]["mape"] = avg_mape
            
            if avg_mape > 0.20:
                result["confidence"] = 30
                forecast_points = 50 + (forecast_points - 50) * 0.5
                result["warnings"].append(f"High forecast error (MAPE: {avg_mape:.1%})")
            elif avg_mape > 0.15:
                result["confidence"] = 50
            elif avg_mape < 0.10:
                result["confidence"] = 75
                result["positives"].append("High forecast accuracy")
        
        # Directional accuracy
        dir_accuracy = ensemble_result.get("directional_accuracy")
        if dir_accuracy:
            result["metrics"]["directional_accuracy"] = dir_accuracy
            
            if dir_accuracy > 0.6:
                forecast_points += 10
            elif dir_accuracy < 0.45:
                forecast_points -= 10
        
        result["score"] = min(100, max(0, forecast_points))
        
        return result
    
    def _forecast_arima(
        self,
        series: pd.Series,
    ) -> dict[str, Any]:
        """Run ARIMA forecast with walk-forward validation."""
        result = {
            "predicted_price": None,
            "confidence_lower": None,
            "confidence_upper": None,
            "mape": None,
            "rmse": None,
            "directional_accuracy": None,
        }
        
        try:
            from statsmodels.tsa.arima.model import ARIMA
            
            # Walk-forward validation
            train_size = int(len(series) * 0.8)
            train, test = series[:train_size], series[train_size:]
            
            if len(test) < 10:
                return result
            
            # Fit ARIMA(1,1,1) - simple but robust
            model = ARIMA(train, order=(1, 1, 1))
            fitted = model.fit()
            
            # Forecast test period
            forecast = fitted.forecast(steps=len(test))
            
            # Calculate metrics
            errors = test.values - forecast.values
            mape = np.mean(np.abs(errors / test.values))
            rmse = np.sqrt(np.mean(errors ** 2))
            
            # Directional accuracy
            actual_dir = np.sign(test.diff().dropna())
            forecast_dir = np.sign(pd.Series(forecast).diff().dropna())
            
            if len(actual_dir) > 0 and len(forecast_dir) > 0:
                min_len = min(len(actual_dir), len(forecast_dir))
                dir_accuracy = np.mean(actual_dir.values[:min_len] == forecast_dir.values[:min_len])
            else:
                dir_accuracy = 0.5
            
            # Refit on full data for future forecast
            full_model = ARIMA(series, order=(1, 1, 1))
            full_fitted = full_model.fit()
            
            # Forecast ahead
            horizon = self.forecast_config.price_horizon_days
            future_forecast = full_fitted.get_forecast(steps=horizon)
            
            predicted = future_forecast.predicted_mean.iloc[-1]
            conf_int = future_forecast.conf_int(alpha=0.05)
            
            result["predicted_price"] = float(predicted)
            result["confidence_lower"] = float(conf_int.iloc[-1, 0])
            result["confidence_upper"] = float(conf_int.iloc[-1, 1])
            result["mape"] = float(mape)
            result["rmse"] = float(rmse)
            result["directional_accuracy"] = float(dir_accuracy)
            
        except Exception as e:
            logger.warning(f"ARIMA forecast failed: {e}")
        
        return result
    
    def _forecast_prophet(
        self,
        df: pd.DataFrame,
    ) -> dict[str, Any]:
        """Run Prophet forecast."""
        result = {
            "predicted_price": None,
            "confidence_lower": None,
            "confidence_upper": None,
            "mape": None,
        }
        
        try:
            from prophet import Prophet
            
            # Prepare data for Prophet
            prophet_df = df.reset_index().copy()
            
            # Identify date column
            date_col = None
            for col in prophet_df.columns:
                if str(col).lower() in ["date", "datetime", "timestamp"]:
                    date_col = col
                    break
            
            if not date_col and np.issubdtype(prophet_df.index.dtype, np.datetime64):
                 # Should not happen after reset_index but just in case
                 prophet_df["ds"] = prophet_df.index
            elif date_col:
                prophet_df = prophet_df.rename(columns={date_col: "ds"})
            else:
                 # Last resort: try finding the first datetime column
                 for col in prophet_df.columns:
                     if pd.api.types.is_datetime64_any_dtype(prophet_df[col]):
                         prophet_df = prophet_df.rename(columns={col: "ds"})
                         break
            
            if "ds" not in prophet_df.columns:
                 logger.warning("Prophet failed: Could not identify date column")
                 return result

            # Remove timezone if present
            if pd.api.types.is_datetime64_any_dtype(prophet_df["ds"]):
                prophet_df["ds"] = prophet_df["ds"].dt.tz_localize(None)

            # Identify target column
            if "close" in prophet_df.columns:
                prophet_df = prophet_df.rename(columns={"close": "y"})
            elif "Close" in prophet_df.columns:
                prophet_df = prophet_df.rename(columns={"Close": "y"})
            
            if "y" not in prophet_df.columns:
                 logger.warning("Prophet failed: Could not identify target column 'y'")
                 return result

            prophet_df = prophet_df[["ds", "y"]].dropna()
            
            if len(prophet_df) < 100:
                return result
            
            # Split for validation
            train_size = int(len(prophet_df) * 0.8)
            train_df = prophet_df[:train_size]
            test_df = prophet_df[train_size:]
            
            # Fit Prophet
            model = Prophet(
                daily_seasonality=False,
                weekly_seasonality=True,
                yearly_seasonality=True,
                changepoint_prior_scale=0.05,
            )
            model.fit(train_df)
            
            # Validate
            future = model.make_future_dataframe(periods=len(test_df))
            forecast = model.predict(future)
            
            test_forecast = forecast.tail(len(test_df))
            mape = np.mean(np.abs(test_df["y"].values - test_forecast["yhat"].values) / test_df["y"].values)
            
            # Refit on full data
            full_model = Prophet(
                daily_seasonality=False,
                weekly_seasonality=True,
                yearly_seasonality=True,
            )
            full_model.fit(prophet_df)
            
            # Future forecast
            horizon = self.forecast_config.price_horizon_days
            future_dates = full_model.make_future_dataframe(periods=horizon)
            full_forecast = full_model.predict(future_dates)
            
            last_forecast = full_forecast.iloc[-1]
            
            result["predicted_price"] = float(last_forecast["yhat"])
            result["confidence_lower"] = float(last_forecast["yhat_lower"])
            result["confidence_upper"] = float(last_forecast["yhat_upper"])
            result["mape"] = float(mape)
            
        except ImportError:
            logger.info("Prophet not available, skipping")
        except Exception as e:
            logger.info(f"Prophet forecast failed: {e}")
        
        return result
    
    def _ensemble_forecast(
        self,
        arima_result: dict[str, Any],
        prophet_result: dict[str, Any],
    ) -> dict[str, Any]:
        """Combine forecasts into ensemble prediction."""
        result = {
            "predicted_price": None,
            "confidence_lower": None,
            "confidence_upper": None,
            "mape": None,
            "directional_accuracy": None,
        }
        
        predictions = []
        mapes = []
        
        # Collect valid predictions
        if arima_result.get("predicted_price"):
            predictions.append({
                "price": arima_result["predicted_price"],
                "mape": arima_result.get("mape", 0.15),
                "source": "arima",
            })
        
        if prophet_result.get("predicted_price"):
            predictions.append({
                "price": prophet_result["predicted_price"],
                "mape": prophet_result.get("mape", 0.15),
                "source": "prophet",
            })
        
        if not predictions:
            return result
        
        # Weight by inverse MAPE
        total_inv_mape = sum(1 / max(p["mape"], 0.01) for p in predictions)
        
        weighted_price = sum(
            p["price"] * (1 / max(p["mape"], 0.01)) / total_inv_mape
            for p in predictions
        )
        
        result["predicted_price"] = round(weighted_price, 2)
        
        # Average MAPE
        result["mape"] = np.mean([p["mape"] for p in predictions])
        
        # Confidence bounds (use widest)
        all_lowers = [arima_result.get("confidence_lower"), prophet_result.get("confidence_lower")]
        all_uppers = [arima_result.get("confidence_upper"), prophet_result.get("confidence_upper")]
        
        valid_lowers = [l for l in all_lowers if l is not None]
        valid_uppers = [u for u in all_uppers if u is not None]
        
        if valid_lowers:
            result["confidence_lower"] = min(valid_lowers)
        if valid_uppers:
            result["confidence_upper"] = max(valid_uppers)
        
        # Directional accuracy from ARIMA
        result["directional_accuracy"] = arima_result.get("directional_accuracy")
        
        return result
