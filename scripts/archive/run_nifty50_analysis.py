
import asyncio
import os
import sys
import warnings
import json
import pandas as pd
from datetime import datetime

# Suppress warnings
warnings.filterwarnings('ignore')

from dotenv import load_dotenv
load_dotenv('../.env')

from equity_analyzer.orchestration.pipeline import AnalysisPipeline

# NIFTY 50 List (approximate current constituent list)
NIFTY_50 = [
    'RELIANCE.NS', 'TCS.NS', 'HDFCBANK.NS', 'ICICIBANK.NS', 'INFY.NS', 
    'ITC.NS', 'SBIN.NS', 'BHARTIARTL.NS', 'LICI.NS', 'HINDUNILVR.NS', 
    'KOTAKBANK.NS', 'LT.NS', 'BAJFINANCE.NS', 'HCLTECH.NS', 'AXISBANK.NS', 
    'ASIANPAINT.NS', 'TITAN.NS', 'MARUTI.NS', 'SUNPHARMA.NS', 'ADANIENT.NS', 
    'TATAMOTORS.NS', 'ULTRACEMCO.NS', 'NTPC.NS', 'POWERGRID.NS', 'ONGC.NS', 
    'WIPRO.NS', 'NESTLEIND.NS', 'JSWSTEEL.NS', 'M&M.NS', 'ADANIPORTS.NS', 
    'COALINDIA.NS', 'TATASTEEL.NS', 'BAJAJFINSV.NS', 'LTIM.NS', 'HDFCLIFE.NS', 
    'DIVISLAB.NS', 'GRASIM.NS', 'PIDILITIND.NS', 'BRITANNIA.NS', 'INDUSINDBK.NS', 
    'SBILIFE.NS', 'TECHM.NS', 'HINDALCO.NS', 'CIPLA.NS', 'DRREDDY.NS', 
    'EICHERMOT.NS', 'TATACONSUM.NS', 'BPCL.NS', 'APOLLOHOSP.NS', 'HEROMOTOCO.NS'
]

async def analyze_nifty50():
    pipeline = AnalysisPipeline(use_ai=False)
    results = []
    
    print(f'Starting NIFTY 50 Analysis ({len(NIFTY_50)} Stocks) with FIXED ENGINE...')
    print('='*85)
    print(f'{"#":<3} {"Ticker":<12} {"Score":<6} {"Fund":<6} {"Val":<6} {"Risk":<6} {"rating":<8} {"Metric (ROE)":<15}')
    print('-'*85)
    
    for i, ticker in enumerate(NIFTY_50, 1):
        try:
            # We assume DB is reset or we overwrite? 
            # With save_to_db=True it appends/updates.
            result = await pipeline.analyze_stock(ticker, save_to_db=True)
            
            if result.get('success'):
                score = result.get('combined_score', 0)
                pillars = result.get('pillar_analyses', {})
                fund = pillars.get('fundamental', {}).get('score', 0)
                val = pillars.get('valuation', {}).get('score', 0)
                risk = pillars.get('risk', {}).get('score', 0)
                rating = result.get('rating_label', 'N/A')[:8]
                
                # Check metrics to verify quality fetch
                fund_bd = pillars.get('fundamental', {}).get('breakdown', {})
                roe = fund_bd.get('returns', {}).get('components', {}).get('roe')
                roe_str = f'{roe:.1f}%' if roe is not None else 'None'
                
                print(f'{i:<3} {ticker:<12} {score:<6.1f} {fund:<6.1f} {val:<6.1f} {risk:<6.1f} {rating:<8} {roe_str:<15}', flush=True)
                
                results.append({
                    'ticker': ticker,
                    'score': score,
                    'fundamental': fund,
                    'valuation': val,
                    'risk': risk,
                    'roe': roe,
                    'rating': rating,
                    'timestamp': datetime.utcnow().isoformat()
                })
            else:
                 print(f'{i:<3} {ticker:<12} ✗ Error: {str(result.get("error"))[:30]}', flush=True)

        except KeyboardInterrupt:
            print('\nAnalysis interrupted by user.')
            break
        except Exception as e:
            print(f'{i:<3} {ticker:<12} ✗ Exception: {str(e)[:30]}', flush=True)
            
    await pipeline.close()
    
    # Save Results
    with open('nifty50_results_fixed.json', 'w') as f:
        json.dump(results, f, indent=2)
        
    # Generate Leaderboard
    if results:
        print('\n' + '='*50)
        print('🏆 NIFTY 50 TOP 10 (QUALITY LEADERS)')
        print('='*50)
        sorted_res = sorted(results, key=lambda x: x['score'], reverse=True)
        for rank, r in enumerate(sorted_res[:10], 1):
             print(f'{rank}. {r["ticker"]} - Score: {r["score"]}')

if __name__ == '__main__':
    asyncio.run(analyze_nifty50())
