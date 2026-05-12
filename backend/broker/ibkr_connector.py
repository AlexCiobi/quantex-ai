"""
IBKR Connection Manager using ib_insync.
Manages connection to TWS or IB Gateway.
"""

import asyncio
import logging
from typing import Optional

from ib_insync import IB, Contract, util

from config import settings

logger = logging.getLogger(__name__)

# NQ Futures contract definition
def get_nq_contract() -> Contract:
    return Contract(
        symbol="NQ",
        secType="FUT",
        exchange="CME",
        currency="USD",
        lastTradeDateOrContractMonth="",  # front month
    )


class IBKRConnector:
    def __init__(self):
        self.ib = IB()
        self._connected = False
        self._paper_mode = settings.IBKR_PAPER_MODE
        self._account: Optional[str] = None

    @property
    def is_connected(self) -> bool:
        return self._connected and self.ib.isConnected()

    @property
    def account(self) -> Optional[str]:
        return self._account

    async def connect(
        self,
        host: str = None,
        port: int = None,
        client_id: int = None,
        paper: bool = None,
    ) -> bool:
        """Connect to TWS or IB Gateway."""
        host = host or settings.IBKR_HOST
        port = port or settings.IBKR_PORT
        client_id = client_id or settings.IBKR_CLIENT_ID
        paper = paper if paper is not None else settings.IBKR_PAPER_MODE

        # Paper trading ports: TWS=7497, Gateway=4002
        # Live trading ports:  TWS=7496, Gateway=4001
        if paper and port in (7496, 4001):
            logger.warning("Paper mode enabled but using live port. Switching to paper port.")
            port = 7497 if port == 7496 else 4002

        try:
            await self.ib.connectAsync(host=host, port=port, clientId=client_id)
            self._connected = True
            self._paper_mode = paper

            accounts = self.ib.managedAccounts()
            self._account = accounts[0] if accounts else None

            logger.info(f"Connected to IBKR {'PAPER' if paper else 'LIVE'} — account: {self._account}")
            return True

        except Exception as e:
            self._connected = False
            logger.error(f"IBKR connection failed: {e}")
            return False

    async def disconnect(self):
        if self._connected:
            self.ib.disconnect()
            self._connected = False
            logger.info("Disconnected from IBKR")

    def get_status(self) -> dict:
        return {
            "connected": self.is_connected,
            "paper_mode": self._paper_mode,
            "account": self._account,
            "host": settings.IBKR_HOST,
            "port": settings.IBKR_PORT,
        }

    async def get_account_summary(self) -> dict:
        if not self.is_connected:
            return {}
        try:
            summary = await self.ib.accountSummaryAsync(account=self._account or "")
            return {item.tag: item.value for item in summary}
        except Exception as e:
            logger.error(f"Error fetching account summary: {e}")
            return {}

    async def qualify_nq_contract(self) -> Optional[Contract]:
        """Qualify the NQ front-month contract."""
        if not self.is_connected:
            return None
        try:
            contract = get_nq_contract()
            contracts = await self.ib.qualifyContractsAsync(contract)
            if contracts:
                return contracts[0]
        except Exception as e:
            logger.error(f"Error qualifying NQ contract: {e}")
        return None


# Module-level singleton
_connector: Optional[IBKRConnector] = None


def get_connector() -> IBKRConnector:
    global _connector
    if _connector is None:
        _connector = IBKRConnector()
    return _connector
