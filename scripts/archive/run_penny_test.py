import asyncio
import os
import sys
import warnings
import json
import logging

# 1. Aggressive Warning Suppression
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

# List of "Bad" Penny/Zombie Stocks + TCS for comparison
STOCKS = [
    'TCS.NS',          # Control (Should be Good)
    'RPOWER.NS',       # Reliance Power (Zombie?)
    'GTLINFRA.NS',     # GTL Infra (Penny)
    'VIKASECO.NS',     # Vikas Ecotech (Penny)
    'JPPOWER.NS',      # Jaypee Power (Penny)
]

async def stress_test():
    pipeline = AnalysisPipeline(use_ai=False)
    
    print(f'Starting Penny Stock Stress Test (Recalibrated)...')
    print('='*120)
    print(f'{"Ticker":<12} {"Score":<7} {"Qual":<6} {"Fund":<6} {"Val":<6} {"Risk":<6} {"Bucket":<12} {"Invest":<8} {"Upside":<10} {"Rating"}')
    print('-'*120)
    
    for ticker in STOCKS:
        try:
            result = await pipeline.analyze_stock(ticker, save_to_db=True)
            
            if result.get('success'):
                score = result.get('combined_score', 0)
                quality = result.get('quality_score', 0)
                pillars = result.get('pillar_analyses', {})
                fund = pillars.get('fundamental', {}).get('score', 0)
                val = pillars.get('valuation', {}).get('score', 0)
                risk = pillars.get('risk', {}).get('score', 0)
                bucket = result.get('market_cap_bucket', 'N/A')
                is_invest = "YES" if result.get('is_investable') else "NO"
                upside = result.get('effective_upside_pct') or result.get('upside_pct')
                rating = result.get('rating_label', 'N/A')
                
                upside_str = f"{upside:.1f}%" if upside is not None else "N/A"
                
                # Print gate failures if uninvestable
                if not result.get('is_investable'):
                    failures = result.get('investability_gate_failures', [])
                    print(f"[UNINVESTABLE] {ticker}: {failures}")
                
                print(f'{ticker:<12} {score:<7.1f} {quality:<6.1f} {fund:<6.1f} {val:<6.1f} {risk:<6.1f} {bucket:<12} {is_invest:<8} {upside_str:<10} {rating}')
                
            else:
                 err = str(result.get("error"))[:40]
                 print(f'{ticker:<12} {"ERROR":<7} {err}')

        except Exception as e:
            print(f'{ticker:<12} {"EXCEPT":<7} {str(e)[:40]}')
            
    await pipeline.close()
    print('='*120)
    print('Stress Test Complete.')

if __name__ == '__main__':
    asyncio.run(stress_test())
