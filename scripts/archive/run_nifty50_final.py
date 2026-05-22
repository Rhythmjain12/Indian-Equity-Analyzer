import asyncio
import os
import sys
import warnings
import json
import time
from datetime import datetime

# Suppress general warnings
warnings.filterwarnings('ignore')

from dotenv import load_dotenv
load_dotenv('../.env')

from equity_analyzer.orchestration.pipeline import AnalysisPipeline

# NIFTY 50 List 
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
    
    print(f'Starting Robust NIFTY 50 Analysis ({len(NIFTY_50)} Stocks)...')
    print('Processing sequentially to avoid rate limits (Target: 50 stocks)')
    print('='*80)
    print(f'{"#":<3} {"Ticker":<12} {"Score":<6} {"Rating":<10} {"Status":<10}')
    print('-'*80)
    
    for i, ticker in enumerate(NIFTY_50, 1):
        try:
            # Add delay to be polite
            if i > 1:
                time.sleep(1.0)
                
            result = await pipeline.analyze_stock(ticker, save_to_db=True)
            
            if result.get('success'):
                score = result.get('combined_score', 0)
                rating = result.get('rating_label', 'N/A')[:10]
                
                print(f'{i:<3} {ticker:<12} {score:<6.1f} {rating:<10} ✓', flush=True)
                
                results.append({
                    'ticker': ticker,
                    'score': score,
                    'rating': rating,
                    'upside': result.get('upside_pct')
                })
            else:
                 err = str(result.get("error"))[:30]
                 print(f'{i:<3} {ticker:<12} {"-":<6} {"-":<10} ✗ {err}', flush=True)

        except KeyboardInterrupt:
            print('\nAnalysis interrupted by user.')
            break
        except Exception as e:
            print(f'{i:<3} {ticker:<12} {"-":<6} {"-":<10} ✗ Exception: {str(e)[:30]}', flush=True)
            
    await pipeline.close()
    
    # Save Results
    with open('nifty50_final_leaderboard.json', 'w') as f:
        json.dump(results, f, indent=2)
        
    # Generate Leaderboard
    if results:
        print('\n' + '='*70)
        print('🏆 NIFTY 50 LEADERBOARD')
        print('='*70)
        
        sorted_res = sorted(results, key=lambda x: x['score'], reverse=True)
        
        print(f'{"Rank":<5} {"Ticker":<15} {"Score":<8} {"Rating":<15} {"Upside":<10}')
        print('-'*70)
        
        for rank, r in enumerate(sorted_res, 1):
            upside = r.get("upside")
            upside_str = f"{upside:.1f}%" if upside else "N/A"
            print(f'{rank:<5} {r["ticker"]:<15} {r["score"]:<8.1f} {r["rating"]:<15} {upside_str:<10}')

if __name__ == '__main__':
    asyncio.run(analyze_nifty50())
