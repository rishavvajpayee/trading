"""Tests for the buy/sell flow with a fake exchange and websocket"""
import asyncio
import inspect

from bot_utils import utils


class FakeExchange:
    """Fake exchange recording orders"""

    def __init__(self):
        self.orders = []

    def fetch_ticker(self, ticker):
        return {"ask": 102, "bid": 100}

    def fetch_balance(self):
        return {"total": {"BTC": 2, "USDT": 0}}

    def create_order(self, symbol, kind, side, amount):
        self.orders.append((symbol, kind, side, amount))
        return {"id": "1"}


class FakeWebsocket:
    """Fake websocket collecting messages"""

    def __init__(self):
        self.messages = []

    async def send(self, msg):
        self.messages.append(msg)


def stub_post(monkeypatch):
    posted = []

    async def fake_post(payload):
        posted.append(payload)
        return "ok"

    monkeypatch.setattr(utils, "post_trade_record", fake_post)
    return posted


def test_buy_function(monkeypatch):
    posted = stub_post(monkeypatch)
    ex, ws = FakeExchange(), FakeWebsocket()
    asyncio.run(utils.buy_function(5, ws, "u1", ex, "BTC/USDT", 202))
    assert ex.orders == [("BTC/USDT", "market", "buy", 2.0)]
    assert posted[0]["bot_id"] == "u1"
    assert posted[0]["buy_value"] == 5
    assert len(ws.messages) == 2


def test_sell_function(monkeypatch):
    stub_post(monkeypatch)
    ex, ws = FakeExchange(), FakeWebsocket()
    result = asyncio.run(
        utils.sell_function(
            websocket=ws,
            uid="u1",
            pt_buy=100,
            done_number_of_trades=0,
            total_pnl=0,
            exchange=ex,
            symbol="BTC/USDT",
        )
    )
    assert ex.orders == [("BTC/USDT", "market", "sell", 2)]
    assert result == (1, 102.0, 2, 202.0)


def test_getbalance():
    assert asyncio.run(utils.getbalance(FakeExchange(), "BTC/USDT")) == 2


def test_no_requests_import():
    assert "requests" not in inspect.getsource(utils).replace("aiohttp", "")
