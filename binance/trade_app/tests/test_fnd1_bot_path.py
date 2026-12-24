"""Acceptance tests for FND-1: mid-price helper and non-blocking bot path"""
import asyncio
import os
import re
import sys
import threading
from pathlib import Path

import aiohttp
from aiohttp import web

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from bot_utils import utils  # noqa: E402

MAIN = threading.main_thread()


class FakeExchange:
    """Fake sync exchange that records call counts and calling threads"""

    def __init__(self, ask=110, bid=100):
        self.ask, self.bid = ask, bid
        self.ticker_calls = 0
        self.threads = {}
        self.orders = []

    def fetch_ticker(self, ticker):
        self.ticker_calls += 1
        self.threads["fetch_ticker"] = threading.current_thread()
        return {"ask": self.ask, "bid": self.bid}

    def fetch_balance(self):
        self.threads["fetch_balance"] = threading.current_thread()
        return {"total": {"BTC": 2, "USDT": 0}}

    def create_order(self, symbol, kind, side, amount):
        self.threads["create_order"] = threading.current_thread()
        self.orders.append((symbol, kind, side, amount))
        return {"id": "1"}


class FakeWebsocket:
    """Fake websocket collecting messages"""

    def __init__(self):
        self.messages = []

    async def send(self, msg):
        self.messages.append(msg)


def run(coro):
    return asyncio.run(coro)


def app_sources():
    for p in APP_DIR.rglob("*.py"):
        parts = set(p.relative_to(APP_DIR).parts)
        if parts & {"tests", ".foundry", "node_modules", ".venv"}:
            continue
        yield p


def test_ac1_get_mid_price_returns_average_with_one_call():
    ex = FakeExchange(ask=110, bid=100)
    assert run(utils.get_mid_price(ex, "BTC/USDT")) == 105
    assert ex.ticker_calls == 1


def test_ac1_fetch_curr_price_and_get_price_use_mid_price():
    ex = FakeExchange(ask=110, bid=100)
    assert run(utils.fetch_curr_price(ex, "BTC/USDT")) == 105
    assert ex.ticker_calls == 1
    amount, returned = run(utils.get_price(ex, "BTC/USDT", 210))
    assert amount == 2.0
    assert returned is ex
    assert ex.ticker_calls == 2


def test_ac1_buy_function_uses_mid_price_once():
    ex, ws = FakeExchange(ask=110, bid=100), FakeWebsocket()

    async def fake_post(payload):
        return "ok"

    orig = utils.post_trade_record
    utils.post_trade_record = fake_post
    try:
        run(utils.buy_function(1, ws, "u1", ex, "BTC/USDT", 210))
    finally:
        utils.post_trade_record = orig
    assert ex.ticker_calls == 1
    assert ex.orders == [("BTC/USDT", "market", "buy", 2.0)]


def test_ac1_callers_delegate_to_get_mid_price():
    calls = []

    async def fake_mid(exchange, ticker):
        calls.append(ticker)
        return 50

    async def fake_post(payload):
        return "ok"

    orig_mid, orig_post = utils.get_mid_price, utils.post_trade_record
    utils.get_mid_price, utils.post_trade_record = fake_mid, fake_post
    try:
        ex = FakeExchange()
        assert run(utils.fetch_curr_price(ex, "A/B")) == 50
        assert run(utils.get_price(ex, "A/B", 100))[0] == 2
        run(utils.buy_function(1, FakeWebsocket(), "u", ex, "A/B", 100))
    finally:
        utils.get_mid_price, utils.post_trade_record = orig_mid, orig_post
    assert len(calls) == 3
    assert ex.ticker_calls == 0
    assert ex.orders[0][3] == 2


def test_ac1_no_ask_plus_bid_divided_by_two_in_app_code():
    bad = re.compile(r"bid[\"']?\]?\s*/\s*2")
    offenders = [str(p) for p in app_sources() if bad.search(p.read_text())]
    assert offenders == []


def test_ac2_exchange_calls_run_off_the_event_loop_thread():
    ex, ws = FakeExchange(), FakeWebsocket()

    async def fake_post(payload):
        return "ok"

    orig = utils.post_trade_record
    utils.post_trade_record = fake_post
    try:
        run(utils.buy_function(1, ws, "u1", ex, "BTC/USDT", 210))
        run(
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
    finally:
        utils.post_trade_record = orig
    assert set(ex.threads) == {"fetch_ticker", "create_order", "fetch_balance"}
    for name, thread in ex.threads.items():
        assert thread is not MAIN, name


def test_ac2_requests_not_imported_in_bot_utils():
    src = (APP_DIR / "bot_utils" / "utils.py").read_text()
    assert not re.search(r"^\s*(import|from)\s+requests\b", src, re.M)
    assert not hasattr(utils, "requests")


def test_ac2_post_trade_record_posts_json_with_aiohttp():
    received = []

    async def handler(request):
        received.append(await request.json())
        return web.Response(text="saved")

    async def scenario():
        app = web.Application()
        app.router.add_post("/database", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        os.environ["BOT_DATABASE_URL"] = f"http://127.0.0.1:{port}/database"
        try:
            return await utils.post_trade_record({"bot_id": "u1", "buy_value": 5})
        finally:
            os.environ.pop("BOT_DATABASE_URL", None)
            await runner.cleanup()

    assert run(scenario()) == "saved"
    assert received == [{"bot_id": "u1", "buy_value": 5}]


def test_ac2_post_trade_record_default_url():
    seen = []

    class FakeResp:
        async def text(self):
            return "x"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def post(self, url, *a, **kw):
            seen.append(url)
            return FakeResp()

    orig = aiohttp.ClientSession
    aiohttp.ClientSession = FakeSession
    os.environ.pop("BOT_DATABASE_URL", None)
    try:
        run(utils.post_trade_record({"bot_id": "u"}))
    finally:
        aiohttp.ClientSession = orig
    assert seen == ["http://localhost:8007/database"]


def test_ac2_sold_posts_trade_record_and_passes_response_on():
    posted = []

    async def fake_post(payload):
        posted.append(payload)
        return "db-ok"

    ws, ex = FakeWebsocket(), FakeExchange(ask=102, bid=100)
    orig = utils.post_trade_record
    utils.post_trade_record = fake_post
    try:
        result = run(
            utils.sold(
                "r",
                0,
                1,
                100,
                None,
                ws,
                "u1",
                100,
                None,
                0,
                ex,
                "BTC/USDT",
                100,
            )
        )
    finally:
        utils.post_trade_record = orig
    assert result[0] == 1
    assert posted[0]["bot_id"] == "u1"
    assert posted[0]["sell_value"] == 202.0
    assert any("db-ok" in m for m in ws.messages)
