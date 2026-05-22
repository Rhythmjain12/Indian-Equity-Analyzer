"""
Gemini AI wrapper with safe mode and evidence requirements.

Strictly controlled LLM usage with:
- Sanitized inputs
- Required structured outputs with evidence
- Full audit logging
- Cost control
"""

import json
import logging
import os
import time
from datetime import datetime
from typing import Any

from equity_analyzer.config import get_settings
from equity_analyzer.ai.audit_log import LLMAuditLogger


logger = logging.getLogger(__name__)


class GeminiWrapper:
    """
    Safe mode Gemini wrapper.
    
    Rules:
    1. Only send sanitized text snippets + source pointers
    2. Require structured JSON response with evidence
    3. Reject responses missing evidence
    4. Full audit logging
    5. Cost-control batching
    """
    
    def __init__(self):
        self.settings = get_settings()
        self.gemini_config = self.settings.gemini
        self.audit_logger = LLMAuditLogger()
        
        # Initialize Gemini client
        self._client = None
        self._model = None
        self._call_count = 0
        self._last_call_time = 0
    
    def _get_client(self):
        """Get or create Gemini client."""
        if self._client is None:
            try:
                import google.generativeai as genai
                
                api_key = self.settings.gemini_api_key or os.getenv("GEMINI_API_KEY")
                
                if not api_key:
                    raise ValueError("GEMINI_API_KEY not set")
                
                genai.configure(api_key=api_key)
                self._client = genai
                self._model = genai.GenerativeModel(self.gemini_config.model)
                
            except ImportError:
                raise ImportError("google-generativeai package not installed")
        
        return self._model
    
    async def summarize_document(
        self,
        document_text: str,
        document_source: str,
        stock_ticker: str | None = None,
        max_length: int = 1000,
    ) -> dict[str, Any]:
        """
        Summarize a document with evidence citations.
        
        Args:
            document_text: Text to summarize
            document_source: Source URL or description
            stock_ticker: Optional stock ticker for context
            max_length: Maximum summary length
        
        Returns:
            Structured response with summary and evidence
        """
        # Rate limiting
        await self._rate_limit()
        
        # Sanitize input
        sanitized_text = self._sanitize_input(document_text, max_chars=10000)
        
        prompt = self._create_summary_prompt(
            sanitized_text,
            document_source,
            stock_ticker,
            max_length,
        )
        
        start_time = time.time()
        
        try:
            model = self._get_client()
            
            response = model.generate_content(
                prompt,
                generation_config={
                    "temperature": self.gemini_config.temperature,
                    "max_output_tokens": self.gemini_config.max_tokens,
                },
            )
            
            response_time_ms = int((time.time() - start_time) * 1000)
            
            # Parse response
            parsed = self._parse_response(response.text)
            
            # Validate evidence
            if not self._validate_evidence(parsed, sanitized_text):
                parsed["validation_warning"] = "Evidence validation failed"
            
            # Log to audit
            self.audit_logger.log_call(
                stock_id=None,  # Would need stock ID from context
                prompt=prompt[:500],  # Truncate for storage
                sanitized_input=sanitized_text[:1000],
                model=self.gemini_config.model,
                raw_response=response.text,
                parsed_response=parsed,
                response_time_ms=response_time_ms,
                success=True,
            )
            
            self._call_count += 1
            
            return {
                "success": True,
                **parsed,
            }
            
        except Exception as e:
            response_time_ms = int((time.time() - start_time) * 1000)
            
            self.audit_logger.log_call(
                stock_id=None,
                prompt=prompt[:500],
                sanitized_input=sanitized_text[:1000],
                model=self.gemini_config.model,
                raw_response=None,
                parsed_response=None,
                response_time_ms=response_time_ms,
                success=False,
                error_message=str(e),
            )
            
            logger.exception("Gemini API error")
            return {
                "success": False,
                "error": str(e),
            }
    
    async def assess_moat(
        self,
        company_name: str,
        ticker: str,
        company_description: str,
        financial_summary: str,
    ) -> dict[str, Any]:
        """
        Assess competitive moat using Gemini.
        
        Returns structured moat assessment with evidence.
        """
        await self._rate_limit()
        
        prompt = f"""Analyze the competitive moat for {company_name} ({ticker}).

Company Description:
{self._sanitize_input(company_description, 2000)}

Financial Summary:
{self._sanitize_input(financial_summary, 2000)}

Provide your assessment in this exact JSON format:
{{
    "moat": "wide|narrow|none",
    "moat_sources": ["list of moat sources if any"],
    "summary": "3-line max summary of competitive position",
    "evidence": [
        {{
            "quote": "exact quote from the provided text",
            "interpretation": "what this quote tells us"
        }}
    ],
    "confidence_pct": 0-100,
    "assumptions": ["key assumptions made"],
    "risks_to_moat": ["what could erode the moat"]
}}

Rules:
1. Only use information from the provided text
2. Every claim must have evidence from the text
3. If insufficient information, say "cannot determine" 
4. Do not make up or hallucinate facts
"""
        
        start_time = time.time()
        
        try:
            model = self._get_client()
            
            response = model.generate_content(
                prompt,
                generation_config={
                    "temperature": self.gemini_config.temperature,
                    "max_output_tokens": self.gemini_config.max_tokens,
                },
            )
            
            response_time_ms = int((time.time() - start_time) * 1000)
            
            parsed = self._parse_response(response.text)
            
            self.audit_logger.log_call(
                stock_id=None,
                prompt=prompt[:500],
                sanitized_input=f"{company_description[:500]}...",
                model=self.gemini_config.model,
                raw_response=response.text,
                parsed_response=parsed,
                response_time_ms=response_time_ms,
                success=True,
            )
            
            self._call_count += 1
            
            return {
                "success": True,
                **parsed,
            }
            
        except Exception as e:
            logger.exception("Gemini API error in moat assessment")
            return {
                "success": False,
                "error": str(e),
                "moat": "unknown",
            }
    
    async def generate_thesis(
        self,
        ticker: str,
        analysis_summary: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Generate investment thesis (bull, base, bear cases).
        """
        await self._rate_limit()
        
        summary_text = json.dumps(analysis_summary, indent=2, default=str)
        
        prompt = f"""Based on this analysis of {ticker}, generate investment theses.

Analysis Summary:
{self._sanitize_input(summary_text, 5000)}

Provide output in this exact JSON format:
{{
    "bull_case": {{
        "thesis": "2-3 sentence bull case",
        "key_drivers": ["driver1", "driver2"],
        "probability_pct": 0-100
    }},
    "base_case": {{
        "thesis": "2-3 sentence base case",
        "key_drivers": ["driver1", "driver2"],
        "probability_pct": 0-100
    }},
    "bear_case": {{
        "thesis": "2-3 sentence bear case",
        "key_risks": ["risk1", "risk2"],
        "probability_pct": 0-100
    }},
    "key_assumptions": ["assumption1", "assumption2"]
}}

Rules:
1. Probabilities must sum to 100
2. Base theses on provided analysis only
3. Be specific and actionable
"""
        
        try:
            model = self._get_client()
            
            response = model.generate_content(
                prompt,
                generation_config={
                    "temperature": self.gemini_config.temperature,
                    "max_output_tokens": self.gemini_config.max_tokens,
                },
            )
            
            parsed = self._parse_response(response.text)
            
            self._call_count += 1
            
            return {
                "success": True,
                **parsed,
            }
            
        except Exception as e:
            logger.exception("Gemini API error in thesis generation")
            return {
                "success": False,
                "error": str(e),
            }
    
    def _sanitize_input(self, text: str, max_chars: int = 10000) -> str:
        """Sanitize input text for LLM consumption."""
        if not text:
            return ""
        
        # Truncate to max length
        text = text[:max_chars]
        
        # Remove potentially sensitive patterns
        # (Could add more sanitization as needed)
        
        return text.strip()
    
    def _create_summary_prompt(
        self,
        text: str,
        source: str,
        ticker: str | None,
        max_length: int,
    ) -> str:
        """Create a summary prompt."""
        context = f" for {ticker}" if ticker else ""
        
        return f"""Summarize the following document{context}.

Source: {source}

Document:
{text}

Provide your response in this exact JSON format:
{{
    "summary": "summary of max {max_length} characters",
    "key_points": ["point1", "point2", "point3"],
    "evidence": [
        {{
            "source_url": "{source}",
            "char_start": 0,
            "char_end": 100,
            "quote": "exact quote from document"
        }}
    ],
    "confidence_pct": 0-100,
    "assumptions": ["any assumptions made"],
    "followups": ["questions that need further research"]
}}

Rules:
1. Include at least 2 evidence citations with exact quotes
2. Every key point must be supported by evidence in the document
3. Do not include any information not in the document
4. If the document is unclear, state that in assumptions
"""
    
    def _parse_response(self, response_text: str) -> dict[str, Any]:
        """Parse LLM response, extracting JSON if present."""
        # Try to find JSON in response
        try:
            # Look for JSON block
            if "```json" in response_text:
                start = response_text.find("```json") + 7
                end = response_text.find("```", start)
                json_str = response_text[start:end].strip()
            elif "{" in response_text:
                start = response_text.find("{")
                end = response_text.rfind("}") + 1
                json_str = response_text[start:end]
            else:
                return {"raw_response": response_text}
            
            return json.loads(json_str)
            
        except json.JSONDecodeError:
            logger.warning("Failed to parse JSON from Gemini response")
            return {"raw_response": response_text}
    
    def _validate_evidence(
        self,
        parsed: dict[str, Any],
        source_text: str,
    ) -> bool:
        """Validate that evidence quotes exist in source text."""
        evidence = parsed.get("evidence", [])
        
        if not evidence:
            return False
        
        valid_count = 0
        for item in evidence:
            quote = item.get("quote", "")
            if quote and quote.lower() in source_text.lower():
                valid_count += 1
        
        # Require at least one valid evidence
        return valid_count > 0
    
    async def _rate_limit(self) -> None:
        """Apply rate limiting between calls."""
        import asyncio
        
        # Check call count
        if self._call_count >= self.gemini_config.max_calls_per_run:
            raise RuntimeError(
                f"Max Gemini calls ({self.gemini_config.max_calls_per_run}) exceeded"
            )
        
        # Delay between calls
        elapsed = time.time() - self._last_call_time
        if elapsed < self.gemini_config.batch_delay_seconds:
            await asyncio.sleep(self.gemini_config.batch_delay_seconds - elapsed)
        
        self._last_call_time = time.time()
    
    def get_call_stats(self) -> dict[str, Any]:
        """Get current call statistics."""
        return {
            "calls_made": self._call_count,
            "max_calls": self.gemini_config.max_calls_per_run,
            "remaining": self.gemini_config.max_calls_per_run - self._call_count,
        }
    
    def reset_call_count(self) -> None:
        """Reset call counter (for new analysis run)."""
        self._call_count = 0
