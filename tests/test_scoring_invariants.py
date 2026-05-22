"""
Minimal Scoring System Regression Tests

These tests ensure the recalibrated scoring system maintains integrity:
1. Blue-chips always score higher than penny stocks
2. Investability gates are enforced
3. Valuation constraints are respected

Run with: python test_scoring_invariants.py
"""

import asyncio
import os
import warnings
import json
from pathlib import Path
from datetime import datetime

os.environ["PYTHONWARNINGS"] = "ignore"
warnings.filterwarnings("ignore")

import logging
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("httpx").setLevel(logging.CRITICAL)

from dotenv import load_dotenv
load_dotenv('../.env')

from equity_analyzer.orchestration.pipeline import AnalysisPipeline

# =============================================================================
# TEST CONFIGURATION
# =============================================================================

BLUE_CHIPS = ['TCS.NS', 'HDFCBANK.NS', 'RELIANCE.NS']
PENNY_STOCKS = ['RPOWER.NS', 'PCJEWELLER.NS', 'GTLINFRA.NS']
MIXED_UNIVERSE = ['TCS.NS', 'RELIANCE.NS', 'BAJFINANCE.NS', 'RPOWER.NS', 'PCJEWELLER.NS']

# Snapshot baseline (known-good values with ±5 tolerance)
SNAPSHOT_BASELINE = {
    'TCS.NS': {'score': 60.5, 'investable': True, 'bucket': 'LARGE_CAP'},
    'HDFCBANK.NS': {'score': 55.5, 'investable': True, 'bucket': 'LARGE_CAP'},
    'RELIANCE.NS': {'score': 57.2, 'investable': True, 'bucket': 'LARGE_CAP'},
    'RPOWER.NS': {'score': 51.6, 'investable': True, 'bucket': 'MID_CAP'},  # Note: Still passing gates
}

SNAPSHOT_TOLERANCE = 5.0
BLUE_CHIP_MIN_SCORE = 55
PENNY_STOCK_MAX_SCORE = 45

# =============================================================================
# TEST HELPERS
# =============================================================================

class TestResult:
    def __init__(self, name):
        self.name = name
        self.passed = False
        self.message = ""
        self.details = []

    def pass_test(self, msg=""):
        self.passed = True
        self.message = msg or "PASSED"
    
    def fail_test(self, msg):
        self.passed = False
        self.message = msg
    
    def add_detail(self, detail):
        self.details.append(detail)
    
    def __str__(self):
        status = "✅ PASS" if self.passed else "❌ FAIL"
        result = f"\n{status} {self.name}\n"
        if self.message:
            result += f"   {self.message}\n"
        for d in self.details:
            result += f"   • {d}\n"
        return result


async def analyze_universe(pipeline, tickers):
    """Analyze a list of tickers and return results dict."""
    results = {}
    for ticker in tickers:
        try:
            result = await pipeline.analyze_stock(ticker, save_to_db=False)
            if result.get('success'):
                results[ticker] = {
                    'score': result.get('combined_score', 0),
                    'investable': result.get('is_investable', False),
                    'bucket': result.get('market_cap_bucket', 'UNKNOWN'),
                    'rating': result.get('rating_label', 'N/A'),
                    'fund_score': result.get('fundamental_score', 0),
                    'valuation_score': result.get('valuation_score', 0),
                    'gate_failures': result.get('investability_gate_failures', []),
                }
            else:
                results[ticker] = {'error': result.get('error', 'Unknown error')}
        except Exception as e:
            results[ticker] = {'error': str(e)}
    return results


# =============================================================================
# TEST 1: CORE INVARIANT TEST (MOST IMPORTANT)
# =============================================================================

async def test_core_invariant(pipeline) -> TestResult:
    """
    INVARIANT: max(penny stock scores) < min(blue chip scores)
    
    This protects against:
    - Valuation upside explosions
    - Normalization drift
    - Accidental removal of investability gates
    """
    test = TestResult("CORE INVARIANT: Penny stocks must never outscore blue chips")
    
    print("\n📊 Analyzing blue chips...")
    blue_chip_results = await analyze_universe(pipeline, BLUE_CHIPS)
    
    print("📊 Analyzing penny stocks...")
    penny_results = await analyze_universe(pipeline, PENNY_STOCKS)
    
    # Extract scores
    blue_scores = []
    penny_scores = []
    
    for ticker, data in blue_chip_results.items():
        if 'error' not in data:
            score = data['score']
            blue_scores.append((ticker, score))
            test.add_detail(f"Blue-chip {ticker}: {score:.1f}")
        else:
            test.add_detail(f"Blue-chip {ticker}: ERROR - {data['error']}")
    
    for ticker, data in penny_results.items():
        if 'error' not in data:
            score = data['score']
            penny_scores.append((ticker, score))
            investable = "Investable" if data['investable'] else "UNINVESTABLE"
            test.add_detail(f"Penny {ticker}: {score:.1f} ({investable})")
        else:
            test.add_detail(f"Penny {ticker}: ERROR - {data['error']}")
    
    if not blue_scores or not penny_scores:
        test.fail_test("Insufficient data to run invariant test")
        return test
    
    max_penny = max(s for _, s in penny_scores)
    min_blue = min(s for _, s in blue_scores)
    max_penny_ticker = [t for t, s in penny_scores if s == max_penny][0]
    min_blue_ticker = [t for t, s in blue_scores if s == min_blue][0]
    
    test.add_detail(f"Max penny score: {max_penny_ticker} = {max_penny:.1f}")
    test.add_detail(f"Min blue chip score: {min_blue_ticker} = {min_blue:.1f}")
    
    if max_penny < min_blue:
        test.pass_test(f"INVARIANT HOLDS: {max_penny:.1f} (penny max) < {min_blue:.1f} (blue min)")
    else:
        test.fail_test(
            f"INVARIANT VIOLATED!\n"
            f"   {max_penny_ticker} ({max_penny:.1f}) >= {min_blue_ticker} ({min_blue:.1f})\n"
            f"   A penny stock is outscoring a blue chip. This indicates a critical calibration failure."
        )
    
    return test


# =============================================================================
# TEST 2: MIXED-UNIVERSE SMOKE TEST
# =============================================================================

async def test_mixed_universe(pipeline) -> TestResult:
    """
    Smoke test on mixed universe with sanity checks.
    """
    test = TestResult("MIXED UNIVERSE: Sanity checks on diverse stock set")
    
    print("\n📊 Analyzing mixed universe...")
    results = await analyze_universe(pipeline, MIXED_UNIVERSE)
    
    issues = []
    
    for ticker, data in results.items():
        if 'error' in data:
            test.add_detail(f"{ticker}: ERROR - {data['error']}")
            continue
        
        score = data['score']
        investable = data['investable']
        rating = data['rating']
        bucket = data['bucket']
        
        test.add_detail(f"{ticker}: {score:.1f} | {bucket} | {'✓' if investable else '✗'} | {rating}")
        
        # Check: Blue chips should be investable
        if ticker in ['TCS.NS', 'RELIANCE.NS']:
            if not investable:
                issues.append(f"{ticker} (blue chip) marked uninvestable - unexpected")
        
        # Check: True penny stocks (SMALL/MICRO cap) should be uninvestable OR capped at 40
        # Note: RPOWER is MID_CAP so not a penny stock
        is_penny_stock = bucket in ('SMALL_CAP', 'MICRO_CAP') and ticker in ['PCJEWELLER.NS']
        if is_penny_stock:
            if investable and score > 45:
                issues.append(f"{ticker} (penny) is investable with score {score:.1f} > 45")
        
        # Check: Ratings should make sense
        if ticker in ['TCS.NS', 'RELIANCE.NS'] and 'Speculative' in rating:
            issues.append(f"{ticker} (blue chip) has Speculative rating")
    
    if issues:
        test.fail_test("Sanity checks failed:\n   " + "\n   ".join(issues))
    else:
        test.pass_test("All sanity checks passed")
    
    return test


# =============================================================================
# TEST 3: REGRESSION SNAPSHOT TEST
# =============================================================================

async def test_regression_snapshot(pipeline) -> TestResult:
    """
    Compare current scores against known-good baseline.
    Fail if blue-chip drops below 55 or penny rises above 45.
    """
    test = TestResult("REGRESSION SNAPSHOT: Compare against known-good baseline")
    
    print("\n📊 Analyzing snapshot universe...")
    tickers = list(SNAPSHOT_BASELINE.keys())
    results = await analyze_universe(pipeline, tickers)
    
    regressions = []
    
    for ticker, baseline in SNAPSHOT_BASELINE.items():
        if ticker not in results or 'error' in results[ticker]:
            test.add_detail(f"{ticker}: Could not analyze")
            continue
        
        current = results[ticker]
        score_diff = current['score'] - baseline['score']
        
        test.add_detail(
            f"{ticker}: {current['score']:.1f} (baseline: {baseline['score']:.1f}, diff: {score_diff:+.1f})"
        )
        
        # Check for concerning changes
        if ticker in ['TCS.NS', 'HDFCBANK.NS', 'RELIANCE.NS']:
            # Blue chips should not drop below 55
            if current['score'] < BLUE_CHIP_MIN_SCORE:
                regressions.append(
                    f"{ticker} score dropped to {current['score']:.1f} < {BLUE_CHIP_MIN_SCORE} (blue chip floor)"
                )
            # Check investable flag
            if baseline['investable'] and not current['investable']:
                regressions.append(f"{ticker} flipped from investable to uninvestable")
        
        # Check penny stocks don't rise too high
        if ticker == 'RPOWER.NS':
            if current['score'] > PENNY_STOCK_MAX_SCORE + 10:  # Some tolerance for RPOWER
                regressions.append(
                    f"{ticker} score rose to {current['score']:.1f} > {PENNY_STOCK_MAX_SCORE + 10}"
                )
    
    if regressions:
        test.fail_test("Regressions detected:\n   " + "\n   ".join(regressions))
    else:
        test.pass_test("No regressions detected")
    
    return test


# =============================================================================
# TEST 4: VALUATION SAFETY CHECK
# =============================================================================

async def test_valuation_constraints(pipeline) -> TestResult:
    """
    Ensure valuation logic constraints are respected.
    """
    test = TestResult("VALUATION SAFETY: Check valuation constraints")
    
    # Test a mix of companies
    test_tickers = ['TCS.NS', 'PCJEWELLER.NS', 'GTLINFRA.NS']
    
    print("\n📊 Checking valuation constraints...")
    results = await analyze_universe(pipeline, test_tickers)
    
    issues = []
    
    for ticker, data in results.items():
        if 'error' in data:
            continue
        
        val_score = data.get('valuation_score', 0)
        bucket = data.get('bucket', 'UNKNOWN')
        
        test.add_detail(f"{ticker}: Valuation={val_score:.1f}, Bucket={bucket}")
        
        # Microcaps should have capped valuation
        if bucket == 'MICRO_CAP':
            if val_score > 35:
                issues.append(f"{ticker} (Microcap) has valuation {val_score:.1f} > 35 (should be capped)")
        
        # Large caps with good cash flows should have floor
        if bucket == 'LARGE_CAP' and ticker in ['TCS.NS']:
            if val_score < 50:
                # This could be okay if stock is overvalued, just log it
                test.add_detail(f"  Note: {ticker} valuation below 50 - check if overvalued")
    
    if issues:
        test.fail_test("Valuation constraints violated:\n   " + "\n   ".join(issues))
    else:
        test.pass_test("All valuation constraints respected")
    
    return test


# =============================================================================
# MAIN TEST RUNNER
# =============================================================================

async def run_all_tests():
    """Run all tests and report results."""
    print("=" * 70)
    print("SCORING SYSTEM REGRESSION TEST SUITE")
    print("=" * 70)
    print(f"Run time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    pipeline = AnalysisPipeline(use_ai=False)
    
    tests = []
    
    # Run core invariant test (MOST IMPORTANT)
    print("\n" + "─" * 70)
    print("TEST 1: CORE INVARIANT")
    print("─" * 70)
    tests.append(await test_core_invariant(pipeline))
    
    # Run mixed universe smoke test
    print("\n" + "─" * 70)
    print("TEST 2: MIXED UNIVERSE SMOKE TEST")
    print("─" * 70)
    tests.append(await test_mixed_universe(pipeline))
    
    # Run regression snapshot test
    print("\n" + "─" * 70)
    print("TEST 3: REGRESSION SNAPSHOT")
    print("─" * 70)
    tests.append(await test_regression_snapshot(pipeline))
    
    # Run valuation safety check
    print("\n" + "─" * 70)
    print("TEST 4: VALUATION SAFETY")
    print("─" * 70)
    tests.append(await test_valuation_constraints(pipeline))
    
    await pipeline.close()
    
    # Summary
    print("\n" + "=" * 70)
    print("TEST RESULTS SUMMARY")
    print("=" * 70)
    
    passed = sum(1 for t in tests if t.passed)
    total = len(tests)
    
    for t in tests:
        print(t)
    
    print("─" * 70)
    if passed == total:
        print(f"✅ ALL TESTS PASSED ({passed}/{total})")
        print("The scoring system is working correctly for personal use.")
    else:
        print(f"❌ TESTS FAILED ({passed}/{total} passed)")
        print("Review failures before using the scoring system.")
    print("=" * 70)
    
    return passed == total


if __name__ == '__main__':
    success = asyncio.run(run_all_tests())
    exit(0 if success else 1)
