"""
Document summarization using Gemini.
"""

import logging
from typing import Any

from equity_analyzer.ai.gemini_wrapper import GeminiWrapper


logger = logging.getLogger(__name__)


class DocumentSummarizer:
    """
    Summarize financial documents using Gemini.
    
    Use cases:
    - Annual report summaries
    - Earnings call transcripts
    - News article summaries
    - Risk factor extraction
    """
    
    def __init__(self):
        self.gemini = GeminiWrapper()
    
    async def summarize_annual_report(
        self,
        report_text: str,
        company_name: str,
        ticker: str,
        fiscal_year: int,
    ) -> dict[str, Any]:
        """
        Summarize an annual report.
        
        Args:
            report_text: Annual report text
            company_name: Company name
            ticker: Stock ticker
            fiscal_year: Fiscal year of the report
        
        Returns:
            Structured summary with evidence
        """
        return await self.gemini.summarize_document(
            document_text=report_text,
            document_source=f"{company_name} Annual Report FY{fiscal_year}",
            stock_ticker=ticker,
            max_length=500,
        )
    
    async def summarize_earnings_call(
        self,
        transcript: str,
        company_name: str,
        ticker: str,
        quarter: str,
    ) -> dict[str, Any]:
        """
        Summarize an earnings call transcript.
        
        Args:
            transcript: Earnings call transcript
            company_name: Company name
            ticker: Stock ticker
            quarter: Quarter (e.g., "Q3 FY25")
        
        Returns:
            Structured summary with key takeaways
        """
        return await self.gemini.summarize_document(
            document_text=transcript,
            document_source=f"{company_name} Earnings Call {quarter}",
            stock_ticker=ticker,
            max_length=500,
        )
    
    async def extract_risk_factors(
        self,
        risk_section_text: str,
        company_name: str,
        ticker: str,
    ) -> dict[str, Any]:
        """
        Extract and categorize risk factors from a filing.
        
        Args:
            risk_section_text: Risk factors section text
            company_name: Company name
            ticker: Stock ticker
        
        Returns:
            Categorized risk factors
        """
        result = await self.gemini.summarize_document(
            document_text=risk_section_text,
            document_source=f"{company_name} Risk Factors",
            stock_ticker=ticker,
            max_length=800,
        )
        
        # Post-process to categorize risks
        if result.get("success") and result.get("key_points"):
            result["risk_categories"] = self._categorize_risks(result["key_points"])
        
        return result
    
    def _categorize_risks(
        self,
        risk_points: list[str],
    ) -> dict[str, list[str]]:
        """Categorize risk points into predefined categories."""
        categories = {
            "operational": [],
            "financial": [],
            "regulatory": [],
            "market": [],
            "competitive": [],
            "other": [],
        }
        
        # Simple keyword-based categorization
        keywords = {
            "operational": ["operation", "supply", "employee", "technology", "system"],
            "financial": ["debt", "liquidity", "credit", "interest", "currency"],
            "regulatory": ["regulat", "compliance", "legal", "government", "law"],
            "market": ["market", "demand", "economic", "recession", "inflation"],
            "competitive": ["compet", "market share", "price", "rival", "industry"],
        }
        
        for risk in risk_points:
            risk_lower = risk.lower()
            categorized = False
            
            for category, kws in keywords.items():
                if any(kw in risk_lower for kw in kws):
                    categories[category].append(risk)
                    categorized = True
                    break
            
            if not categorized:
                categories["other"].append(risk)
        
        # Remove empty categories
        return {k: v for k, v in categories.items() if v}
    
    async def batch_summarize(
        self,
        documents: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """
        Summarize multiple documents with rate limiting.
        
        Args:
            documents: List of document dicts with 'text', 'source', 'ticker' keys
        
        Returns:
            List of summaries
        """
        results = []
        
        for doc in documents:
            try:
                result = await self.gemini.summarize_document(
                    document_text=doc.get("text", ""),
                    document_source=doc.get("source", "Unknown"),
                    stock_ticker=doc.get("ticker"),
                    max_length=doc.get("max_length", 500),
                )
                results.append({
                    "source": doc.get("source"),
                    "ticker": doc.get("ticker"),
                    **result,
                })
            except Exception as e:
                logger.exception(f"Error summarizing document: {doc.get('source')}")
                results.append({
                    "source": doc.get("source"),
                    "ticker": doc.get("ticker"),
                    "success": False,
                    "error": str(e),
                })
        
        return results
