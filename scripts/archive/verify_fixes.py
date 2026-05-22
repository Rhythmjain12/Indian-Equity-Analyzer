import asyncio
import os
import warnings
import logging

os.environ["PYTHONWARNINGS"] = "ignore"
warnings.filterwarnings("ignore")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("httpx").setLevel(logging.CRITICAL)

try:
    from statsmodels.tools.sm_exceptions import ValueWarning
    warnings.simplefilter('ignore', ValueWarning)
except ImportError:
    pass

from dotenv import load_dotenv
load_dotenv('../.env')

from equity_analyzer.orchestration.pipeline import AnalysisPipeline

# Fixed issues test: Large-caps should NOT be speculative, distressed stocks SHOULD be
STOCKS = [
    'HDFCBANK.NS',    # Large-cap blue-chip - was FALSE POSITIVE (speculative)
    'RELIANCE.NS',    # Large-cap blue-chip - was FALSE POSITIVE
    'BAJFINANCE.NS',  # Large-cap NBFC - was FALSE POSITIVE
    'TCS.NS',         # Baseline (already working)
    'RPOWER.NS',      # Distressed - was FALSE NEGATIVE (should be speculative)
    'PCJEWELLER.NS',  # Distressed - was FALSE NEGATIVE
]

async def verify_fixes():
    pipeline = AnalysisPipeline(use_ai=False)
    
    print(f'Verifying Scoring Fixes...')
    print('='*130)
    print(f'{"Ticker":<14} {"Score":<7} {"Fund":<6} {"Risk":<6} {"Qual":<6} {"Bucket":<12} {"Invest":<8} {"Confidence":<10} {"Rating"}')
    print('-'*130)
    
    for ticker in STOCKS:
        try:
            result = await pipeline.analyze_stock(ticker, save_to_db=True)
            
            if result.get('success'):
                score = result.get('combined_score', 0)
                fund = result.get('fundamental_score', 0)
                risk = result.get('risk_score', 0)
                quality = result.get('quality_score', 0)
                bucket = result.get('market_cap_bucket', 'N/A')
                invest = "YES" if result.get('is_investable') else "NO"
                conf = result.get('data_confidence', 'N/A')
                rating = result.get('rating_label', 'N/A')
                
                # Print gate failures if uninvestable
                if not result.get('is_investable'):
                    failures = result.get('investability_gate_failures', [])
                    print(f"[UNINVESTABLE] {ticker}: {failures}")
                
                print(f'{ticker:<14} {score:<7.1f} {fund:<6.1f} {risk:<6.1f} {quality:<6.1f} {bucket:<12} {invest:<8} {conf:<10} {rating}')
                
            else:
                 err = str(result.get("error"))[:50]
                 print(f'{ticker:<14} {"ERROR":<7} {err}')

        except Exception as e:
            print(f'{ticker:<14} {"EXCEPT":<7} {str(e)[:50]}')
            
    await pipeline.close()
    print('='*130)
    print('Fix Verification Complete.')

if __name__ == '__main__':
    asyncio.run(verify_fixes())
