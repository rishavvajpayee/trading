import asyncio
import threading

from bot_utils import utils


class FakeExchange:
    def __init__(self):
        self.orders = []
        self.order_threads = []

    def fetch_ticker(self, ticker):
        return {"ask": 101, "bid": 99}

    def fetch_balance(self):
        return {"total": {"BTC": 2, "USDT": 0}}

    def create_order(self, symbol, kind, side, amount):
        self.orders.append((symbol, kind, side, amount))
        self.order_threads.append(threading.get_ident())
        return {"id": "1"}


class FakeWebsocket:
    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(message)


def test_buy_function(monkeypatch):
    saved = []

    async def fake_persist(uid, buy_value=None, sell_value=None, pnl=None):
        saved.append((uid, buy_value, sell_value, pnl))

    monkeypatch.setattr(utils, "persist_trade", fake_persist)
    ex = FakeExchange()
    ws = FakeWebsocket()

    async def run():
        main_thread = threading.get_ident()
        await utils.buy_function(1000, ws, "uid1", ex, "BTC/USDT", 1000)
        return main_thread

    main_thread = asyncio.run(run())
    assert ex.orders == [("BTC/USDT", "market", "buy", 10)]
    assert ex.order_threads[0] != main_thread
    assert saved == [("uid1", 1000, None, None)]
    assert "success" in ws.messages[0]


def test_buy_function_survives_failed_persist(monkeypatch):
    def boom(*args):
        raise RuntimeError("db down")

    monkeypatch.setattr(utils, "_save_trade_sync", boom)
    ex = FakeExchange()
    ws = FakeWebsocket()
    asyncio.run(utils.buy_function(1000, ws, "uid1", ex, "BTC/USDT", 1000))
    assert len(ex.orders) == 1
    assert any("BUY" in m for m in ws.messages)


def test_sell_function():
    ex = FakeExchange()
    ws = FakeWebsocket()
    done, total_pnl, amount, sell_price = asyncio.run(
        utils.sell_function(
            response=1000,
            websocket=ws,
            uid="uid1",
            pt_buy=150,
            pt_sell=None,
            done_number_of_trades=0,
            total_pnl=0,
            exchange=ex,
            symbol="BTC/USDT",
            price=1000,
        )
    )
    assert done == 1
    assert amount == 2
    assert sell_price == 200
    assert total_pnl == 50
    assert ex.orders == [("BTC/USDT", "market", "sell", 2)]


def test_no_requests_in_utils():
    assert not hasattr(utils, "requests")
