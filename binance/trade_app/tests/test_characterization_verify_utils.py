import asyncio
import os
import sys
from pathlib import Path

import ccxt
import pytest
from fastapi import HTTPException

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET_KEY", "test-secret")

from bot_utils import utils  # noqa: E402
from exchange_config.exchange import fetch_balance, get_exchange  # noqa: E402


class FakeExchange:
    def __init__(self, order_error=None, order=None):
        self.order_error = order_error
        self.order = {"id": "1"} if order is None else order

    def fetch_ticker(self, ticker):
        return {"ask": 101, "bid": 99}

    def fetch_balance(self):
        return {"total": {"BTC": 2, "USDT": 0, "ETH": 5}}

    def create_order(self, symbol, kind, side, amount):
        if self.order_error:
            raise self.order_error
        return self.order


class FakeWebsocket:
    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(message)


def test_check_defaults_use_tenth_and_fifth_of_percent():
    stop, profit = asyncio.run(utils.check(None))
    assert stop == pytest.approx(1023 - 1.023)
    assert profit == pytest.approx(1023 + 2.046)


def test_check_with_explicit_margins():
    stop, profit = asyncio.run(utils.check(None, stop_loss=1, buy=1000, profit=2))
    assert stop == pytest.approx(990)
    assert profit == pytest.approx(1020)


def test_per_trade_calc_is_sell_minus_buy():
    assert asyncio.run(utils.per_trade_calc(pt_buy=100, pt_sell=130)) == 30
    assert asyncio.run(utils.per_trade_calc(pt_buy=130, pt_sell=100)) == -30


def test_fetch_balance_drops_zero_balances():
    assert asyncio.run(fetch_balance(FakeExchange())) == {"BTC": 2, "ETH": 5}


def test_fetch_balance_single_coin():
    assert asyncio.run(fetch_balance(FakeExchange(), coin="ETH")) == {"ETH": 5}


def test_getbalance_returns_base_coin_balance():
    assert asyncio.run(utils.getbalance(FakeExchange(), "BTC/USDT")) == 2


def test_get_exchange_binance_builds_ccxt_binance(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "bin-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "bin-secret")
    ex = asyncio.run(get_exchange("binance"))
    assert isinstance(ex, ccxt.binance)
    assert (ex.apiKey, ex.secret) == ("bin-key", "bin-secret")


@pytest.mark.parametrize("name", ["nope", "xyx", ""])
def test_get_exchange_unknown_name_message(name):
    with pytest.raises(Exception) as info:
        asyncio.run(get_exchange(name))
    assert str(info.value) == (
        "No definition of this exchange found in environment variables"
    )


@pytest.mark.parametrize(
    "error, status",
    [
        (ccxt.NetworkError("down"), 500),
        (ccxt.InsufficientFunds("poor"), 400),
        (ccxt.InvalidOrder("bad"), 400),
    ],
)
def test_sell_function_maps_ccxt_errors(error, status):
    with pytest.raises(HTTPException) as info:
        asyncio.run(
            utils.sell_function(
                response=1000,
                websocket=FakeWebsocket(),
                uid="uid1",
                pt_buy=150,
                pt_sell=None,
                done_number_of_trades=0,
                total_pnl=0,
                exchange=FakeExchange(order_error=error),
                symbol="BTC/USDT",
                price=1000,
            )
        )
    assert info.value.status_code == status


def test_sell_function_returns_incremented_count_and_amount():
    ws = FakeWebsocket()
    done, total_pnl, amount, sell_price = asyncio.run(
        utils.sell_function(
            response=1000,
            websocket=ws,
            uid="uid1",
            pt_buy=150,
            pt_sell=None,
            done_number_of_trades=3,
            total_pnl=0,
            exchange=FakeExchange(),
            symbol="BTC/USDT",
            price=1000,
        )
    )
    assert done == 4
    assert amount == 2
    assert total_pnl == sell_price - 150
    assert any("SOLD" in m for m in ws.messages)


def test_sell_function_empty_order_sends_failed_status():
    ws = FakeWebsocket()
    asyncio.run(
        utils.sell_function(
            response=1000,
            websocket=ws,
            uid="uid1",
            pt_buy=150,
            pt_sell=None,
            done_number_of_trades=0,
            total_pnl=0,
            exchange=FakeExchange(order={}),
            symbol="BTC/USDT",
            price=1000,
        )
    )
    assert any("failed" in m for m in ws.messages)


def test_withdraw_function_sends_summary_messages():
    ws = FakeWebsocket()
    asyncio.run(
        utils.withdraw_function(1000, ws, "uid1", 42, FakeExchange(), "BTC/USDT")
    )
    assert any("Withdrawed" in m for m in ws.messages)
    assert any("WITHDRAWED" in m for m in ws.messages)
    assert any("TOTAL P&L" in m and "42" in m for m in ws.messages)
