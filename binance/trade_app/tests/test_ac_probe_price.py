import asyncio
import os
import re
import sys
import threading
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SESSION_SECRET_KEY", "test-secret")

from bot_utils import utils  # noqa: E402


class FakeExchange:
    def __init__(self, ask=101, bid=99):
        self.ask = ask
        self.bid = bid
        self.ticker_calls = []
        self.ticker_threads = []
        self.balance_threads = []
        self.order_threads = []
        self.orders = []

    def fetch_ticker(self, ticker):
        self.ticker_calls.append(ticker)
        self.ticker_threads.append(threading.get_ident())
        return {"ask": self.ask, "bid": self.bid}

    def fetch_balance(self):
        self.balance_threads.append(threading.get_ident())
        return {"total": {"BTC": 2, "USDT": 0}}

    def create_order(self, symbol, kind, side, amount):
        self.order_threads.append(threading.get_ident())
        self.orders.append((symbol, kind, side, amount))
        return {"id": "1"}


class FakeWebsocket:
    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(message)


def _source_files():
    for path in APP_DIR.rglob("*.py"):
        parts = path.relative_to(APP_DIR).parts
        if parts[0] == "tests" or path.name == "conftest.py":
            continue
        yield path


def test_ac1_mid_price_is_average_of_ask_and_bid():
    ex = FakeExchange(ask=101, bid=99)
    assert asyncio.run(utils.get_mid_price(ex, "BTC/USDT")) == 100


def test_ac1_mid_price_uses_one_fetch_ticker_call():
    ex = FakeExchange(ask=101, bid=99)
    asyncio.run(utils.get_mid_price(ex, "BTC/USDT"))
    assert ex.ticker_calls == ["BTC/USDT"]


def test_ac1_mid_price_other_values():
    ex = FakeExchange(ask=50, bid=30)
    assert asyncio.run(utils.get_mid_price(ex, "ETH/USDT")) == 40


def test_ac2_fetch_curr_price_uses_mid_price():
    ex = FakeExchange(ask=101, bid=99)
    assert asyncio.run(utils.fetch_curr_price(ex, "BTC/USDT")) == 100
    assert len(ex.ticker_calls) == 1


def test_ac2_get_price_uses_mid_price():
    ex = FakeExchange(ask=101, bid=99)
    amount, returned = asyncio.run(utils.get_price(ex, "BTC/USDT", 1000))
    assert amount == 10
    assert returned is ex
    assert len(ex.ticker_calls) == 1


def test_ac2_buy_function_amount_is_price_over_mid_price(monkeypatch):
    async def no_persist(*args, **kwargs):
        return None

    monkeypatch.setattr(utils, "persist_trade", no_persist, raising=False)
    ex = FakeExchange(ask=101, bid=99)
    ws = FakeWebsocket()
    asyncio.run(utils.buy_function(1000, ws, "uid1", ex, "BTC/USDT", 1000))
    assert ex.orders == [("BTC/USDT", "market", "buy", 10)]
    assert len(ex.ticker_calls) == 1


def test_ac2_buy_function_uses_get_mid_price(monkeypatch):
    async def fake_mid(exchange, ticker):
        return 500

    async def no_persist(*args, **kwargs):
        return None

    monkeypatch.setattr(utils, "get_mid_price", fake_mid)
    monkeypatch.setattr(utils, "persist_trade", no_persist, raising=False)
    ex = FakeExchange(ask=1, bid=1)
    asyncio.run(utils.buy_function(1000, FakeWebsocket(), "uid1", ex, "BTC/USDT", 1000))
    assert ex.orders[0][3] == 2


def test_ac2_get_price_and_fetch_curr_price_use_get_mid_price(monkeypatch):
    async def fake_mid(exchange, ticker):
        return 250

    monkeypatch.setattr(utils, "get_mid_price", fake_mid)
    ex = FakeExchange()
    assert asyncio.run(utils.fetch_curr_price(ex, "BTC/USDT")) == 250
    amount, _ = asyncio.run(utils.get_price(ex, "BTC/USDT", 1000))
    assert amount == 4


def test_ac2_only_one_copy_of_mid_price_formula():
    files_with_bid = []
    for path in _source_files():
        text = path.read_text()
        if re.search(r"""\[\s*["']bid["']\s*\]""", text):
            files_with_bid.append(path.name)
        assert not re.search(r"""\[\s*["']bid["']\s*\]\s*/\s*2""", text), path
    assert files_with_bid == ["utils.py"]
    utils_text = (APP_DIR / "bot_utils" / "utils.py").read_text()
    assert len(re.findall(r"""\[\s*["']bid["']\s*\]""", utils_text)) == 1


def test_ac2_adhoc_exchange_test_script_removed():
    assert not (APP_DIR / "exchange_config" / "test.py").exists()


def test_ac3_fetch_ticker_runs_off_event_loop_thread():
    ex = FakeExchange()

    async def run():
        loop_thread = threading.get_ident()
        await utils.get_mid_price(ex, "BTC/USDT")
        return loop_thread

    loop_thread = asyncio.run(run())
    assert ex.ticker_threads
    assert all(t != loop_thread for t in ex.ticker_threads)


def test_ac3_fetch_balance_runs_off_event_loop_thread():
    from exchange_config.exchange import fetch_balance

    ex = FakeExchange()

    async def run():
        loop_thread = threading.get_ident()
        result = await fetch_balance(ex)
        return loop_thread, result

    loop_thread, result = asyncio.run(run())
    assert result == {"BTC": 2}
    assert ex.balance_threads and all(t != loop_thread for t in ex.balance_threads)


def test_ac3_buy_create_order_runs_off_event_loop_thread(monkeypatch):
    async def no_persist(*args, **kwargs):
        return None

    monkeypatch.setattr(utils, "persist_trade", no_persist, raising=False)
    ex = FakeExchange()

    async def run():
        loop_thread = threading.get_ident()
        await utils.buy_function(1000, FakeWebsocket(), "uid1", ex, "BTC/USDT", 1000)
        return loop_thread

    loop_thread = asyncio.run(run())
    assert ex.order_threads and all(t != loop_thread for t in ex.order_threads)
    assert all(t != loop_thread for t in ex.ticker_threads)


def test_ac3_sell_calls_run_off_event_loop_thread():
    ex = FakeExchange()

    async def run():
        loop_thread = threading.get_ident()
        await utils.sell_function(
            response=1000,
            websocket=FakeWebsocket(),
            uid="uid1",
            pt_buy=150,
            pt_sell=None,
            done_number_of_trades=0,
            total_pnl=0,
            exchange=ex,
            symbol="BTC/USDT",
            price=1000,
        )
        return loop_thread

    loop_thread = asyncio.run(run())
    for threads in (ex.ticker_threads, ex.balance_threads, ex.order_threads):
        assert threads and all(t != loop_thread for t in threads)


def test_ac3_requests_import_is_gone_from_utils():
    assert not hasattr(utils, "requests")
    source = (APP_DIR / "bot_utils" / "utils.py").read_text()
    assert not re.search(r"^\s*(import|from)\s+requests\b", source, re.M)
    assert "requests.request" not in source
