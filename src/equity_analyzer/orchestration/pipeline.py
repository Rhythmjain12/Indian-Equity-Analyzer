"""
Main analysis pipeline that orchestrates the entire analysis flow.
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import Any

from equity_analyzer.config import get_settings
from equity_analyzer.orchestration.data_fetcher import DataFetcher
from equity_analyzer.normalization import DataNormalizer
from equity_analyzer.features import DerivedMetricsCalculator, PeerSelector
from equity_analyzer.analysis import (
    FundamentalAnalyzer,
    CompetitiveAnalyzer,
    RiskAnalyzer,
    ValuationAnalyzer,
    ForecastingAnalyzer,
)
from equity_analyzer.scoring import CombinedScoreCalculator, DataQualityAssessor
from equity_analyzer.ranking import RatingAssigner
from equity_analyzer.ai import GeminiWrapper
from equity_analyzer.storage.models import Stock, AnalysisResult, get_session


logger = logging.getLogger(__name__)


class AnalysisPipeline:
    """
    Main orchestrator for the complete analysis flow.
    
    Pipeline steps:
    1. Data Fetching (all sources)
    2. Data Normalization
    3. Feature Engineering (derived metrics, peers)
    4. Five-Pillar Analysis
    5. Combined Scoring
    6. Rating & Rationale
    7. Storage
    """
    
    def __init__(self, use_ai: bool = True):
        """
        Initialize the analysis pipeline.
        
        Args:
            use_ai: Whether to use Gemini for qualitative analysis
        """
        self.settings = get_settings()
        self.use_ai = use_ai
        
        # Initialize components
        self.data_fetcher = DataFetcher()
        self.normalizer = DataNormalizer()
        self.metrics_calc = DerivedMetricsCalculator()
        self.peer_selector = PeerSelector()
        
        # Analyzers
        self.fundamental = FundamentalAnalyzer()
        self.competitive = CompetitiveAnalyzer()
        self.risk = RiskAnalyzer()
        self.valuation = ValuationAnalyzer()
        self.forecasting = ForecastingAnalyzer()
        
        # Scoring
        self.score_calc = CombinedScoreCalculator()
        self.quality_assessor = DataQualityAssessor()
        self.rating_assigner = RatingAssigner()
        
        # AI (optional)
        self.gemini = GeminiWrapper() if use_ai else None
    
    async def analyze_stock(
        self,
        ticker: str,
        save_to_db: bool = True,
    ) -> dict[str, Any]:
        """
        Run complete analysis pipeline for a single stock.
        
        Args:
            ticker: Stock ticker symbol
            save_to_db: Whether to save results to database
        
        Returns:
            Complete analysis result
        """
        start_time = datetime.utcnow()
        
        result = {
            "ticker": ticker,
            "analysis_started": start_time.isoformat() + "Z",
            "success": False,
            "error": None,
        }
        
        try:
            # Step 1: Data Fetching
            logger.info(f"[{ticker}] Fetching data...")
            fetch_result = await self.data_fetcher.fetch_all_data(ticker)
            
            stock_data = fetch_result.get("data", {})
            stock_data["ticker"] = ticker
            
            if not stock_data:
                result["error"] = "No data fetched"
                return result
            
            result["raw_fetch_ids"] = fetch_result.get("raw_fetch_ids", [])
            result["sources"] = fetch_result.get("sources", {})
            
            # Step 2: Normalization
            logger.info(f"[{ticker}] Normalizing data...")
            normalized = self.normalizer.normalize_financial_data(
                stock_data,
                source="multi-source",
            )
            
            # Step 3: Data Quality Assessment
            logger.info(f"[{ticker}] Assessing data quality...")
            historical_data = self._extract_historical(normalized)
            price_data = normalized.get("historical_prices", {}).get("data", [])
            
            quality = self.quality_assessor.assess(
                normalized,
                historical_data=historical_data,
                price_data=price_data,
            )
            
            result["data_completeness"] = quality["completeness_score"]
            result["data_confidence"] = quality["confidence"]
            result["data_gaps"] = quality.get("data_gaps", [])
            
            # Step 4: Feature Engineering
            logger.info(f"[{ticker}] Computing derived metrics...")
            derived = self.metrics_calc.calculate_all_derived_metrics(
                normalized,
                historical_data,
            )
            normalized.update(derived)
            
            # Assign market cap bucket (for stratified analysis)
            market_cap_bucket = self._assign_market_cap_bucket(
                normalized.get("market_cap")
            )
            result["market_cap_bucket"] = market_cap_bucket
            logger.info(f"[{ticker}] Market cap bucket: {market_cap_bucket}")
            
            # Peer selection
            peers = normalized.get("peers", [])
            peer_data = []  # In production, would fetch peer data
            
            result["peers"] = [p.get("ticker") for p in peers] if peers else []
            
            # Step 5: Five-Pillar Analysis
            logger.info(f"[{ticker}] Running five-pillar analysis...")
            
            # Fetch risk-free rate for DCF
            risk_free_rate = await self.data_fetcher.fetch_risk_free_rate()
            
            # Optional: AI moat analysis
            moat_analysis = None
            if self.use_ai and self.gemini:
                try:
                    moat_analysis = await self.gemini.assess_moat(
                        company_name=normalized.get("company_name", ticker),
                        ticker=ticker,
                        company_description=normalized.get("industry", ""),
                        financial_summary=self._create_financial_summary(normalized),
                    )
                except Exception as e:
                    logger.warning(f"[{ticker}] AI moat analysis failed: {e}")
            
            # Run all analyzers
            pillar_analyses = {}
            
            # Run fundamental and risk FIRST (needed for investability check and valuation)
            pillar_analyses["fundamental"] = self.fundamental.analyze(
                normalized, historical_data, peer_data
            )
            fund_score = pillar_analyses["fundamental"]["score"]
            
            pillar_analyses["risk"] = self.risk.analyze(
                normalized, historical_data
            )
            risk_score = pillar_analyses["risk"]["score"]
            
            # Check investability gates
            is_investable, gate_failures = self._check_investability(
                fund_score, risk_score, quality["confidence"], market_cap_bucket,
                stock_data=normalized
            )
            result["is_investable"] = is_investable
            result["investability_gate_failures"] = gate_failures
            if not is_investable:
                logger.info(f"[{ticker}] Marked as UNINVESTABLE: {gate_failures}")
            
            # Competitive analysis
            pillar_analyses["competitive"] = self.competitive.analyze(
                normalized, historical_data, peer_data, moat_analysis
            )
            
            # Valuation with recalibrated parameters
            pillar_analyses["valuation"] = self.valuation.analyze(
                normalized, historical_data, peer_data, risk_free_rate,
                fund_score=fund_score,
                risk_score=risk_score,
                market_cap_bucket=market_cap_bucket,
            )
            
            # Forecasting (needs price data as DataFrame)
            import pandas as pd
            if price_data:
                price_df = pd.DataFrame(price_data)
                
                # Ensure date column handling and deduplication
                if "Date" in price_df.columns:
                    price_df = price_df.rename(columns={"Date": "date"})
                
                if "date" in price_df.columns:
                    price_df["date"] = pd.to_datetime(price_df["date"])
                    price_df = price_df.sort_values("date")
                    price_df = price_df.drop_duplicates(subset=["date"], keep="first")
                    
                pillar_analyses["forecast"] = self.forecasting.analyze(price_df)
            else:
                pillar_analyses["forecast"] = {"score": 50, "warnings": ["No price data"]}
            
            # Step 6: Combined Scoring (Recalibrated)
            logger.info(f"[{ticker}] Calculating combined score (recalibrated)...")
            pillar_scores = {
                "fundamental": fund_score,
                "competitive": pillar_analyses["competitive"]["score"],
                "risk": risk_score,
                "valuation": pillar_analyses["valuation"]["score"],
                "forecast": pillar_analyses["forecast"]["score"],
            }
            
            # Use recalibrated combined score with investability gates
            score_result = self._compute_recalibrated_combined_score(
                fund_score=fund_score,
                risk_score=risk_score,
                valuation_score=pillar_scores["valuation"],
                competition_score=pillar_scores["competitive"],
                market_cap_bucket=market_cap_bucket,
                is_investable=is_investable,
                forecast_score=pillar_scores["forecast"],
            )
            
            # Step 7: Rating Assignment
            rating = self.rating_assigner.assign_rating(
                score_result["combined_score"],
                pillar_scores,
                pillar_analyses,
                quality["confidence"],
            )
            
            # Override rating for uninvestable stocks
            if not is_investable:
                rating = {
                    "category": "SPECULATIVE",
                    "label": "Speculative / Uninvestable",
                    "emoji": "⚠️",
                    "top_positives": rating.get("top_positives", []),
                    "top_risks": gate_failures + rating.get("top_risks", []),
                    "key_assumptions": rating.get("key_assumptions", []),
                }
            
            # Compile final result
            result.update({
                "success": True,
                "company_name": normalized.get("company_name", ticker),
                "sector": normalized.get("sector"),
                "industry": normalized.get("industry"),
                "market_cap": normalized.get("market_cap"),
                "current_price": normalized.get("current_price"),
                
                # Scores
                "combined_score": score_result["combined_score"],
                "quality_score": score_result.get("quality_score"),
                "fundamental_score": pillar_scores["fundamental"],
                "competitive_score": pillar_scores["competitive"],
                "risk_score": pillar_scores["risk"],
                "valuation_score": pillar_scores["valuation"],
                "forecast_score": pillar_scores["forecast"],
                
                # Investability
                "is_investable": is_investable,
                "investability_gate_failures": gate_failures,
                "market_cap_bucket": market_cap_bucket,
                
                # Rating
                "rating": rating,
                "rating_category": rating.get("category"),
                "rating_label": rating.get("label"),
                "rating_emoji": rating.get("emoji"),
                
                # Valuation
                "fair_value": pillar_analyses["valuation"].get("fair_value"),
                "upside_pct": pillar_analyses["valuation"].get("upside_pct"),
                "effective_upside_pct": pillar_analyses["valuation"].get("effective_upside_pct"),
                
                # Breakdown
                "pillar_analyses": pillar_analyses,
                "score_breakdown": score_result,
                
                # Qualitative
                "top_positives": rating.get("top_positives", []),
                "top_risks": rating.get("top_risks", []),
                "key_assumptions": rating.get("key_assumptions", []),
                
                # AI
                "moat_analysis": moat_analysis if moat_analysis else None,
                
                # Timing
                "analysis_completed": datetime.utcnow().isoformat() + "Z",
                "analysis_duration_ms": int(
                    (datetime.utcnow() - start_time).total_seconds() * 1000
                ),
            })
            
            # Step 8: Save to DB
            if save_to_db:
                self._save_to_database(result)
            
            return result
            
        except Exception as e:
            logger.exception(f"[{ticker}] Analysis failed: {e}")
            result["error"] = str(e)
            result["success"] = False
            return result
    
    def _extract_historical(
        self,
        data: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Extract historical data from normalized data."""
        historical = []
        
        # 1. Check for annual results (Screener.in format)
        annual = data.get("annual_results", [])
        if annual:
            year_map = {}
            for metric in annual:
                metric_name = metric.get("metric", "")
                values = metric.get("values", {})
                
                for year, value in values.items():
                    if year not in year_map:
                        year_map[year] = {"year": year}
                    
                    metric_key = metric_name.lower().replace(" ", "_").replace(".", "")
                    year_map[year][metric_key] = value
            
            historical = list(year_map.values())
        
        # 2. Check for Yahoo Finance format (income_statement, balance_sheet, cash_flow)
        elif "income_statement" in data:
            # Map Yahoo fields to canonical fields
            field_map = {
                "TotalRevenue": "revenue",
                "Total Revenue": "revenue",
                "OperatingRevenue": "revenue",
                "EBITDA": "ebitda",
                "NormalizedEBITDA": "ebitda",
                "EBIT": "ebit",
                "NetIncome": "net_profit",
                "Net Income": "net_profit",
                "BasicEPS": "eps",
                "TotalAssets": "total_assets",
                "Total Assets": "total_assets",
                "TotalEquity": "total_equity",
                "Total Equity Gross Minority Interest": "total_equity",
                "StockholdersEquity": "total_equity",
                "TotalDebt": "total_debt",
                "Total Debt": "total_debt",
                "OperatingCashFlow": "cfo",
                "FreeCashFlow": "fcf",
                "CapitalExpenditure": "capex",
            }

            year_map = {}
            
            # Join all statements
            statements = []
            if data.get("income_statement"):
                statements.extend(data["income_statement"])
            if data.get("balance_sheet"):
                statements.extend(data["balance_sheet"])
            if data.get("cash_flow"):
                statements.extend(data["cash_flow"])
                
            for record in statements:
                metric_name = record.get("index", "")
                if not metric_name:
                    continue
                
                # Cleanup metric name for matching
                clean_name = metric_name.replace(" ", "")
                canonical_field = field_map.get(clean_name, field_map.get(metric_name))
                
                if not canonical_field:
                    continue
                
                # Iterate over date keys
                for key, value in record.items():
                    if key == "index":
                        continue
                        
                    # Key should be a date string YYYY-MM-DD
                    if len(key) >= 4 and (key.startswith("20") or key.startswith("19")):
                        year = key[:4]
                        if year not in year_map:
                            year_map[year] = {"year": year}
                        
                        year_map[year][canonical_field] = value
            
            historical = list(year_map.values())

        # Sort by year
        historical.sort(key=lambda x: str(x.get("year", "")))
        
        return historical
    
    def _create_financial_summary(
        self,
        data: dict[str, Any],
    ) -> str:
        """Create a text summary of financials for AI."""
        lines = [
            f"Market Cap: {data.get('market_cap')}",
            f"Revenue: {data.get('revenue')}",
            f"EBITDA Margin: {data.get('ebitda_margin')}%",
            f"ROE: {data.get('roe')}%",
            f"ROCE: {data.get('roce')}%",
            f"Debt/Equity: {data.get('debt_to_equity')}",
            f"Promoter Holding: {data.get('promoter_holding')}%",
        ]
        return "\n".join(lines)
    
    def _assign_market_cap_bucket(
        self,
        market_cap: float | None,
    ) -> str:
        """
        Assign a market cap bucket based on thresholds.
        
        Returns:
            One of: LARGE_CAP, MID_CAP, SMALL_CAP, MICRO_CAP
        """
        if market_cap is None:
            return "MICRO_CAP"  # Conservative fallback
        
        buckets = self.settings.market_cap_buckets
        # market_cap is in raw value, thresholds are in Crores
        # Convert market_cap to Crores (1 Cr = 10_000_000)
        market_cap_cr = market_cap / 10_000_000
        
        if market_cap_cr >= buckets.large_cap_min:
            return "LARGE_CAP"
        elif market_cap_cr >= buckets.mid_cap_min:
            return "MID_CAP"
        elif market_cap_cr >= buckets.small_cap_min:
            return "SMALL_CAP"
        else:
            return "MICRO_CAP"
    
    def _check_investability(
        self,
        fund_score: float,
        risk_score: float,
        data_confidence: str,
        market_cap_bucket: str = "UNKNOWN",
        stock_data: dict = None,
    ) -> tuple[bool, list[str]]:
        """
        Apply hard investability gates.
        
        Returns:
            (is_investable, list_of_gate_failures)
        """
        gates = self.settings.investability_gates
        failures = []
        stock_data = stock_data or {}
        
        # Fundamental score gate
        if fund_score < gates.min_fundamental_score:
            failures.append(
                f"Fundamental score {fund_score:.1f} < {gates.min_fundamental_score}"
            )
        
        # Risk score gate
        if risk_score < gates.min_risk_score:
            failures.append(
                f"Risk score {risk_score:.1f} < {gates.min_risk_score}"
            )
        
        # Data confidence gate - EXEMPT Large/Mid Caps as they often have partial Yahoo data
        if data_confidence == "LOW":
            if market_cap_bucket in ("LARGE_CAP", "MID_CAP"):
                pass  # Large/mid caps exempted from this gate
            else:
                failures.append("Data confidence is LOW")
        
        # === PENNY STOCK / DISTRESSED STOCK DETECTION ===
        
        # 1. Very low share price for small/micro caps (penny stock indicator)
        current_price = stock_data.get("current_price")
        if current_price is not None and current_price < 50:
            if market_cap_bucket in ("SMALL_CAP", "MICRO_CAP"):
                failures.append(f"Penny stock: share price ₹{current_price:.1f} < ₹50")
        
        # 2. Extremely high debt-to-equity (financial distress indicator)
        debt_to_equity = stock_data.get("debt_to_equity")
        if debt_to_equity is not None and debt_to_equity > 3.0:
            if market_cap_bucket not in ("LARGE_CAP",):  # Large caps may have strategic debt
                failures.append(f"High leverage: D/E ratio {debt_to_equity:.1f} > 3.0")
        
        # 3. Very low promoter holding (corporate governance risk)
        promoter_holding = stock_data.get("promoter_holding")
        if promoter_holding is not None and promoter_holding < 25:
            if market_cap_bucket in ("SMALL_CAP", "MICRO_CAP"):
                failures.append(f"Low promoter stake: {promoter_holding:.1f}% < 25%")
        
        # 4. Combined quality weakness for smaller companies
        quality_score = 0.5 * fund_score + 0.5 * risk_score
        if quality_score < 55 and fund_score < 55 and risk_score < 65:
            if market_cap_bucket in ("SMALL_CAP", "MICRO_CAP"):
                failures.append(
                    f"Distressed stock: low quality score {quality_score:.1f}"
                )
        
        is_investable = len(failures) == 0
        return is_investable, failures
    
    def _compute_recalibrated_combined_score(
        self,
        fund_score: float,
        risk_score: float,
        valuation_score: float,
        competition_score: float,
        market_cap_bucket: str,
        is_investable: bool,
        forecast_score: float = 50.0,
    ) -> dict:
        """
        Compute combined score using the recalibrated formula.
        
        Formula (Competitive factor DISABLED - insufficient differentiation):
            combined_score = 0.40 * fundamental + 0.25 * valuation + 0.25 * risk + 0.10 * forecast
        
        Constraints:
            - Valuation capped at 20% for Small/Microcaps (shifted to Risk)
            - Non-investable stocks capped at 40
        
        Returns:
            Dict with combined_score and weight breakdown
        """
        # Log that Competitive is disabled
        logger.debug("Competitive factor disabled (weight=0%) - insufficient differentiation")
        
        # New weights after removing dead Competitive factor
        fundamental_weight = 0.40
        valuation_weight = 0.25
        risk_weight = 0.25
        forecast_weight = 0.10
        # competition_weight = 0.0  # Disabled - flat ~50 across all stocks
        
        # Apply dominance caps for Small/Microcaps
        if market_cap_bucket in ("SMALL_CAP", "MICRO_CAP"):
            # Cap valuation contribution at 20% for smaller caps (more conservative)
            max_valuation = 0.20
            if valuation_weight > max_valuation:
                excess = valuation_weight - max_valuation
                valuation_weight = max_valuation
                risk_weight += excess  # Shift excess to risk (safety focus)
        
        # Compute raw combined score
        combined_score = (
            fundamental_weight * fund_score
            + valuation_weight * valuation_score
            + risk_weight * risk_score
            + forecast_weight * forecast_score
        )
        
        # Apply uninvestable cap
        if not is_investable:
            uninvestable_cap = self.settings.investability_gates.uninvestable_max_combined_score
            combined_score = min(combined_score, uninvestable_cap)
        
        return {
            "combined_score": round(combined_score, 2),
            "quality_score": round(0.5 * fund_score + 0.5 * risk_score, 2),  # For reference
            "weight_breakdown": {
                "fundamental_weight": fundamental_weight,
                "valuation_weight": valuation_weight,
                "risk_weight": risk_weight,
                "forecast_weight": forecast_weight,
                "competition_weight": 0.0,  # Disabled
            },
            "is_investable": is_investable,
        }
    
    def _save_to_database(
        self,
        result: dict[str, Any],
    ) -> None:
        """Save analysis result to database."""
        session_gen = get_session()
        session = next(session_gen)
        
        try:
            ticker = result.get("ticker")
            
            # Find or create stock
            stock = session.query(Stock).filter_by(ticker=ticker).first()
            if not stock:
                stock = Stock(
                    ticker=ticker,
                    company_name=result.get("company_name", ticker),
                    sector=result.get("sector"),
                    industry=result.get("industry"),
                    market_cap=result.get("market_cap"),
                )
                session.add(stock)
                session.flush()
            else:
                stock.company_name = result.get("company_name", stock.company_name)
                stock.sector = result.get("sector", stock.sector)
                stock.industry = result.get("industry", stock.industry)
                stock.market_cap = result.get("market_cap", stock.market_cap)
            
            # Create analysis result
            analysis = AnalysisResult(
                stock_id=stock.id,
                analysis_date=datetime.utcnow(),
                combined_score=result.get("combined_score", 0),
                fundamental_score=result.get("fundamental_score"),
                competitive_score=result.get("competitive_score"),
                risk_score=result.get("risk_score"),
                valuation_score=result.get("valuation_score"),
                forecast_score=result.get("forecast_score"),
                data_completeness=result.get("data_completeness"),
                data_confidence=result.get("data_confidence"),
                rating_category=result.get("rating_category"),
                rating_emoji=result.get("rating_emoji"),
                fair_value=result.get("fair_value"),
                current_price=result.get("current_price"),
                upside_pct=result.get("upside_pct"),
                rationale=result.get("rating", {}).get("rationale"),
                top_positives=json.dumps(result.get("top_positives", [])),
                top_risks=json.dumps(result.get("top_risks", [])),
                key_assumptions=json.dumps(result.get("key_assumptions", [])),
                peer_list=json.dumps(result.get("peers", [])),
                fundamental_breakdown=json.dumps(
                    result.get("pillar_analyses", {}).get("fundamental", {})
                ),
                competitive_breakdown=json.dumps(
                    result.get("pillar_analyses", {}).get("competitive", {})
                ),
                risk_breakdown=json.dumps(
                    result.get("pillar_analyses", {}).get("risk", {})
                ),
                valuation_breakdown=json.dumps(
                    result.get("pillar_analyses", {}).get("valuation", {})
                ),
                forecast_breakdown=json.dumps(
                    result.get("pillar_analyses", {}).get("forecast", {})
                ),
                ai_summary=json.dumps(result.get("moat_analysis"))
                    if result.get("moat_analysis") else None,
                data_gaps=json.dumps(result.get("data_gaps", [])),
            )
            
            session.add(analysis)
            session.commit()
            
            logger.info(f"[{ticker}] Saved analysis to database (ID: {analysis.id})")
            
        except Exception as e:
            session.rollback()
            logger.exception(f"Failed to save analysis to database: {e}")
        
        finally:
            session.close()
    
    async def close(self) -> None:
        """Clean up resources."""
        await self.data_fetcher.close_all()
