"""
Real-time position and PnL tracking from IBKR.
"""

import logging
from typing import Dict, List, Optional

from broker.ibkr_connector import get_connector

logger = logging.getLogger(__name__)


async def get_positions() -> List[Dict]:
    """Fetch current NQ positions from IBKR."""
    connector = get_connector()
    if not connector.is_connected:
        return []

    ib = connector.ib
    try:
        positions = []
        for pos in ib.positions():
            if pos.contract.symbol == "NQ" and pos.position != 0:
                pnl = await _get_position_pnl(pos)
                positions.append({
                    "symbol": pos.contract.symbol,
                    "quantity": pos.position,
                    "avg_cost": round(pos.avgCost, 2),
                    "direction": "LONG" if pos.position > 0 else "SHORT",
                    "unrealized_pnl_usd": pnl.get("unrealizedPNL"),
                    "realized_pnl_usd": pnl.get("realizedPNL"),
                    "market_price": pnl.get("marketPrice"),
                    "market_value": pnl.get("marketValue"),
                })
        return positions
    except Exception as e:
        logger.error(f"Error fetching positions: {e}")
        return []


async def _get_position_pnl(position) -> Dict:
    connector = get_connector()
    ib = connector.ib
    try:
        pnl_list = await ib.reqPnLSingleAsync(
            account=connector.account or "",
            modelCode="",
            conId=position.contract.conId,
        )
        if pnl_list:
            p = pnl_list[0]
            return {
                "unrealizedPNL": round(p.unrealizedPnL, 2) if p.unrealizedPnL else None,
                "realizedPNL": round(p.realizedPnL, 2) if p.realizedPnL else None,
                "marketPrice": round(p.marketPrice, 2) if p.marketPrice else None,
                "marketValue": round(p.marketValue, 2) if p.marketValue else None,
            }
    except Exception as e:
        logger.debug(f"PnL fetch error: {e}")
    return {}


async def get_account_pnl() -> Dict:
    """Get overall account PnL."""
    connector = get_connector()
    if not connector.is_connected:
        return {}

    ib = connector.ib
    try:
        summary = await ib.accountSummaryAsync(account=connector.account or "")
        result = {}
        fields = ["NetLiquidation", "TotalCashValue", "UnrealizedPnL", "RealizedPnL", "DailyPnL"]
        for item in summary:
            if item.tag in fields:
                try:
                    result[item.tag] = float(item.value)
                except ValueError:
                    result[item.tag] = item.value
        return result
    except Exception as e:
        logger.error(f"Error fetching account PnL: {e}")
        return {}
