"""
Batch processor for analyzing multiple stocks.
"""

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from tqdm.asyncio import tqdm

from equity_analyzer.config import get_settings
from equity_analyzer.orchestration.pipeline import AnalysisPipeline


logger = logging.getLogger(__name__)


class BatchProcessor:
    """
    Process multiple stocks with progress tracking and checkpointing.
    
    Features:
    - Parallel processing with configurable workers
    - Checkpoint saving for resume
    - Progress reporting
    - Error isolation
    """
    
    def __init__(self, use_ai: bool = True):
        self.settings = get_settings()
        self.use_ai = use_ai
        self.checkpoint_dir = Path(self.settings.storage.cache_dir) / "checkpoints"
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
    
    async def process_universe(
        self,
        tickers: list[str] | None = None,
        max_workers: int | None = None,
        save_checkpoint: bool = True,
        checkpoint_name: str = "batch",
        resume_from_checkpoint: bool = True,
    ) -> dict[str, Any]:
        """
        Process a universe of stocks.
        
        Args:
            tickers: List of tickers (default: canonical universe)
            max_workers: Max concurrent analysis jobs
            save_checkpoint: Whether to save progress checkpoints
            checkpoint_name: Name for checkpoint file
            resume_from_checkpoint: Whether to resume from existing checkpoint
        
        Returns:
            Batch processing results with statistics
        """
        start_time = datetime.utcnow()
        
        # Default to canonical universe
        if tickers is None:
            tickers = self.settings.canonical_universe
        
        if max_workers is None:
            max_workers = self.settings.batch.max_workers
        
        # Load checkpoint if resuming
        processed = set()
        if resume_from_checkpoint:
            checkpoint = self._load_checkpoint(checkpoint_name)
            if checkpoint:
                processed = set(checkpoint.get("processed", []))
                logger.info(f"Resuming from checkpoint: {len(processed)} already processed")
        
        # Filter out already processed
        remaining = [t for t in tickers if t not in processed]
        
        result = {
            "batch_started": start_time.isoformat() + "Z",
            "total_tickers": len(tickers),
            "already_processed": len(processed),
            "to_process": len(remaining),
            "results": [],
            "errors": [],
            "statistics": {},
        }
        
        if not remaining:
            result["statistics"] = self._calculate_stats(result["results"])
            return result
        
        # Create semaphore for concurrent limit
        semaphore = asyncio.Semaphore(max_workers)
        
        async def process_with_semaphore(ticker: str) -> dict[str, Any]:
            async with semaphore:
                return await self._process_single(ticker)
        
        # Process with progress bar
        tasks = [process_with_semaphore(t) for t in remaining]
        
        completed_count = len(processed)
        
        for coro in tqdm.as_completed(
            tasks,
            total=len(remaining),
            desc="Analyzing stocks",
        ):
            try:
                analysis_result = await coro
                
                if analysis_result.get("success"):
                    result["results"].append(analysis_result)
                else:
                    result["errors"].append({
                        "ticker": analysis_result.get("ticker"),
                        "error": analysis_result.get("error"),
                    })
                
                # Update checkpoint
                completed_count += 1
                processed.add(analysis_result.get("ticker"))
                
                if save_checkpoint and completed_count % self.settings.batch.checkpoint_interval == 0:
                    self._save_checkpoint(checkpoint_name, list(processed))
                    
            except Exception as e:
                logger.exception(f"Task failed with exception")
                result["errors"].append({"error": str(e)})
        
        # Final checkpoint
        if save_checkpoint:
            self._save_checkpoint(checkpoint_name, list(processed))
        
        # Calculate statistics
        result["statistics"] = self._calculate_stats(result["results"])
        
        result["batch_completed"] = datetime.utcnow().isoformat() + "Z"
        result["batch_duration_seconds"] = (
            datetime.utcnow() - start_time
        ).total_seconds()
        
        return result
    
    async def _process_single(
        self,
        ticker: str,
    ) -> dict[str, Any]:
        """Process a single stock."""
        pipeline = AnalysisPipeline(use_ai=self.use_ai)
        
        try:
            result = await asyncio.wait_for(
                pipeline.analyze_stock(ticker, save_to_db=True),
                timeout=self.settings.batch.timeout_per_stock_seconds,
            )
            return result
        
        except asyncio.TimeoutError:
            logger.warning(f"[{ticker}] Analysis timed out")
            return {
                "ticker": ticker,
                "success": False,
                "error": "Timeout",
            }
        
        except Exception as e:
            logger.exception(f"[{ticker}] Analysis failed")
            return {
                "ticker": ticker,
                "success": False,
                "error": str(e),
            }
        
        finally:
            await pipeline.close()
    
    def _save_checkpoint(
        self,
        name: str,
        processed: list[str],
    ) -> None:
        """Save processing checkpoint."""
        checkpoint_file = self.checkpoint_dir / f"{name}_checkpoint.json"
        
        checkpoint = {
            "processed": processed,
            "saved_at": datetime.utcnow().isoformat() + "Z",
        }
        
        with open(checkpoint_file, "w") as f:
            json.dump(checkpoint, f)
    
    def _load_checkpoint(
        self,
        name: str,
    ) -> dict[str, Any] | None:
        """Load existing checkpoint."""
        checkpoint_file = self.checkpoint_dir / f"{name}_checkpoint.json"
        
        if not checkpoint_file.exists():
            return None
        
        try:
            with open(checkpoint_file) as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load checkpoint: {e}")
            return None
    
    def clear_checkpoint(self, name: str) -> None:
        """Clear a checkpoint file."""
        checkpoint_file = self.checkpoint_dir / f"{name}_checkpoint.json"
        if checkpoint_file.exists():
            checkpoint_file.unlink()
    
    def _calculate_stats(
        self,
        results: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Calculate batch statistics."""
        if not results:
            return {}
        
        import numpy as np
        
        scores = [r.get("combined_score") for r in results if r.get("combined_score")]
        
        stats = {
            "total_analyzed": len(results),
            "mean_score": np.mean(scores) if scores else None,
            "median_score": np.median(scores) if scores else None,
            "std_score": np.std(scores) if scores else None,
            "min_score": min(scores) if scores else None,
            "max_score": max(scores) if scores else None,
        }
        
        # Rating distribution
        ratings = {}
        for r in results:
            cat = r.get("rating_category", "unknown")
            ratings[cat] = ratings.get(cat, 0) + 1
        stats["rating_distribution"] = ratings
        
        # Sector distribution
        sectors = {}
        for r in results:
            sector = r.get("sector", "unknown")
            sectors[sector] = sectors.get(sector, 0) + 1
        stats["sector_distribution"] = sectors
        
        # Top performers
        sorted_results = sorted(
            results,
            key=lambda x: x.get("combined_score", 0) or 0,
            reverse=True,
        )
        
        stats["top_5"] = [
            {"ticker": r.get("ticker"), "score": r.get("combined_score")}
            for r in sorted_results[:5]
        ]
        
        stats["bottom_5"] = [
            {"ticker": r.get("ticker"), "score": r.get("combined_score")}
            for r in sorted_results[-5:]
        ]
        
        return stats
    
    async def generate_report(
        self,
        results: dict[str, Any],
        output_path: str | Path,
    ) -> None:
        """Generate a batch processing report."""
        output_path = Path(output_path)
        
        report = {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "summary": {
                "total_tickers": results.get("total_tickers"),
                "successfully_analyzed": len(results.get("results", [])),
                "errors": len(results.get("errors", [])),
                "duration_seconds": results.get("batch_duration_seconds"),
            },
            "statistics": results.get("statistics", {}),
            "errors": results.get("errors", []),
            "results": results.get("results", []),
        }
        
        with open(output_path, "w") as f:
            json.dump(report, f, indent=2, default=str)
        
        logger.info(f"Saved batch report to {output_path}")
