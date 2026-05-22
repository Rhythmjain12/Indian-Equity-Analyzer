import yfinance as yf
import pandas as pd
import warnings
import json

# Suppress warnings
warnings.filterwarnings("ignore")

def diagnose_tcs():
    ticker = "TCS.NS"
    print(f"Diagnosing {ticker} using raw yfinance...")
    
    try:
        stock = yf.Ticker(ticker)
        
        # 1. Info
        info = stock.info
        print(f"\nINFO FETCH:")
        print(f"Name: {info.get('longName')}")
        print(f"Sector: {info.get('sector')}")
        print(f"Current Price: {info.get('currentPrice')}")
        print(f"Market Cap: {info.get('marketCap')}")
        
        # 2. Valuation Metrics
        print(f"\nVALUATION METRICS:")
        print(f"Trailing PE: {info.get('trailingPE')}")
        print(f"Forward PE: {info.get('forwardPE')}")
        print(f"Trailing EPS: {info.get('trailingEps')}")
        print(f"Forward EPS: {info.get('forwardEps')}")
        print(f"Price/Book: {info.get('priceToBook')}")
        print(f"PEG Ratio: {info.get('pegRatio')}")
        print(f"Enterprise Value: {info.get('enterpriseValue')}")
        print(f"EBITDA: {info.get('ebitda')}")
        
        # 3. Financials
        print(f"\nFINANCIALS:")
        inc = stock.income_stmt
        bs = stock.balance_sheet
        cf = stock.cashflow
        
        print(f"Income Stmt Shape: {inc.shape if inc is not None else 'None'}")
        print(f"Balance Sheet Shape: {bs.shape if bs is not None else 'None'}")
        print(f"Cash Flow Shape: {cf.shape if cf is not None else 'None'}")
        
        if cf is not None and not cf.empty:
            try:
                fcf = cf.loc['Free Cash Flow'].iloc[0]
                print(f"Latest FCF (yfinance calculated): {fcf}")
            except KeyError:
                print("Free Cash Flow row not found in Cashflow")
                
    except Exception as e:
        print(f"EXCEPTION: {e}")

if __name__ == "__main__":
    diagnose_tcs()
