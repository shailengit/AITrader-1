"""
QuantGen router for TradeCraft API.

The legacy LLM-prompt strategy authoring loop (/generate, /run, /optimize,
/true-wfo, /strategies, /strategy-catalog) was removed — the harness
(/api/harness/*) + AI Terminal + Strategy Lab are the strategy-development
surface now. This router keeps the data endpoints the rest of the app uses.
"""

import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.services.llm_engine import (
    chat_about_code,
    is_llm_available,
    get_model_name,
)
from app.services.vbt_helpers import get_indicator_list
from app.db.database import engine
from sqlalchemy import text
from app.services.fundamentals_service import get_ticker_fundamentals
from app.services.research_agents import run_research_agents
from app.services.indicator_registry import get_indicator_catalog, get_indicator_categories

logger = logging.getLogger(__name__)

router = APIRouter()


class ChatRequest(BaseModel):
    """Request model for code chat."""
    code: str
    messages: List[Dict[str, str]]


@router.get("/ticker-info/{ticker}")
async def get_ticker_info(ticker: str):
    """
    Get fundamentals and metadata for a ticker.
    Returns quarterly financials with YoY/QoQ growth rates,
    metadata from stock_metadata, and latest price.
    """
    try:
        logger.info("Fetching ticker info for %s", ticker.upper())
        data = get_ticker_fundamentals(ticker)
        return {
            "success": True,
            "data": data,
            "message": f"Fundamentals loaded for {ticker.upper()}"
        }
    except Exception as e:
        logger.error("Error fetching ticker info for %s: %s", ticker.upper(), e)
        return {
            "success": False,
            "error": str(e),
            "data": None
        }


@router.get("/research/{ticker}")
async def get_ticker_research(ticker: str, mode: str = "simulated"):
    """
    Get research intelligence for a ticker.
    Spawns 4 research agents and returns a compiled document.

    Query params:
        mode: 'simulated' (default) or 'live'
    """
    try:
        logger.info("Fetching research for %s (mode=%s)", ticker.upper(), mode)
        data = run_research_agents(ticker, mode=mode)
        return {
            "success": True,
            "data": data,
            "message": f"Research compiled for {ticker.upper()}"
        }
    except Exception as e:
        logger.error("Error fetching research for %s: %s", ticker.upper(), e)
        return {
            "success": False,
            "error": str(e),
            "data": None
        }


@router.get("/health")
async def quantgen_health():
    """Health check for QuantGen module."""
    return {
        "status": "healthy",
        "module": "quantgen",
        "llm_model": get_model_name() if is_llm_available() else None,
        "features": {
            "strategy_generation": is_llm_available(),
            "backtesting": True,
            "optimization": True,
            "database_integration": True
        }
    }


@router.post("/chat")
async def chat_about_code_endpoint(request: ChatRequest):
    """
    Chat about strategy code with AI.
    Maintains conversation context for iterative refinement.
    """
    try:
        logger.info("Chat request (code length: %d chars, messages: %d)", len(request.code), len(request.messages))

        if not is_llm_available():
            return {
                "success": False,
                "error": {
                    "type": "ConfigurationError",
                    "message": "Local LLM not available. Ensure the model server is running on port 11434 with kimi-k2.5:cloud model."
                },
                "data": None
            }

        # Call the chat function
        response, error_msg = chat_about_code(
            code=request.code,
            messages=request.messages
        )

        if error_msg:
            logger.error("Chat error: %s", error_msg)
            return {
                "success": False,
                "error": {
                    "type": "ChatError",
                    "message": error_msg
                },
                "data": {
                    "response": None
                }
            }

        logger.info("Chat response generated successfully")
        return {
            "success": True,
            "data": {
                "response": response
            }
        }

    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.error("Chat failed: %s", e)
        return {
            "success": False,
            "error": str(e)
        }


@router.get("/indicators")
async def list_indicators():
    """List available technical indicators."""
    try:
        indicators = get_indicator_list()
        return {
            "success": True,
            "data": {
                "indicators": indicators,
                "count": len(indicators)
            },
            "message": f"Found {len(indicators)} indicators"
        }
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.error("Error listing indicators: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/indicators/catalog")
async def list_indicator_catalog(
    category: Optional[str] = Query(None, description="Filter by category: momentum, trend, volatility, volume"),
    search: Optional[str] = Query(None, description="Search by name or description"),
):
    """
    List all available indicators with metadata from all sources.
    Sources: ta library, VectorBT, pandas-ta.
    """
    try:
        indicators = get_indicator_catalog(category=category, search=search)
        categories = get_indicator_categories()

        # Build a source count summary
        from collections import Counter
        source_counts = Counter(i["source"] for i in indicators)

        return {
            "success": True,
            "data": {
                "indicators": indicators,
                "count": len(indicators),
                "categories": categories,
                "source_counts": dict(source_counts),
            },
            "message": f"Found {len(indicators)} indicators"
        }
    except Exception as e:
        logger.error("Error listing indicator catalog: %s", e)
        return {
            "success": False,
            "error": str(e),
            "data": {"indicators": [], "count": 0}
        }


@router.get("/latest-date")
async def get_latest_date():
    """Return the latest available trading date in the database."""
    try:
        # Query aapl table as a reliable S&P 1500 constituent
        query = text('SELECT MAX("Date") as latest_date FROM aapl')
        with engine.connect() as conn:
            result = conn.execute(query).fetchone()

        if result and result[0]:
            latest = str(result[0])
            # Ensure YYYY-MM-DD format
            if len(latest) > 10:
                latest = latest[:10]
            return {
                "success": True,
                "data": {"latest_date": latest},
                "message": f"Latest available date: {latest}"
            }
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("Could not fetch latest date from DB: %s", e)

    # Fallback to today if DB is unavailable
    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")
    return {
        "success": True,
        "data": {"latest_date": today},
        "message": f"Database unavailable, fallback to today: {today}"
    }
