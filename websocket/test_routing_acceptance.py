"""Acceptance tests for per-bot WebSocket routing (FND-3)"""

import ast
import asyncio
import importlib.util
import os
import re
import socket

import websockets

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "binance", "trade_app")


def load_server():
    """Import server.py without letting a module level asyncio.run block."""
    real_run = asyncio.run
    asyncio.run = lambda coro, *a, **k: coro.close()
    try:
        spec = importlib.util.spec_from_file_location(
            "server_under_test", os.path.join(HERE, "server.py")
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        asyncio.run = real_run
    return mod


def run(coro_fn):
    server = load_server()

    async def wrapper():
        with socket.socket() as s:
            s.bind(("localhost", 0))
            port = s.getsockname()[1]
        async with websockets.serve(server.handler, "localhost", port):
            await coro_fn(server, f"ws://localhost:{port}")

    asyncio.run(wrapper())


async def nothing_within(conn, secs=0.4):
    try:
        msg = await asyncio.wait_for(conn.recv(), secs)
    except asyncio.TimeoutError:
        return True
    raise AssertionError(f"unexpected message {msg!r}")


def test_ac1_same_uid_receives():
    async def case(server, url):
        async with websockets.connect(f"{url}/bot1") as a, websockets.connect(
            f"{url}/bot1"
        ) as b, websockets.connect(f"{url}/bot1") as c:
            await asyncio.sleep(0.2)
            await a.send("hello")
            assert await asyncio.wait_for(b.recv(), 2) == "hello"
            assert await asyncio.wait_for(c.recv(), 2) == "hello"

    run(case)


def test_ac2_different_uid_receives_nothing():
    async def case(server, url):
        async with websockets.connect(f"{url}/bot1") as a, websockets.connect(
            f"{url}/bot1"
        ) as b, websockets.connect(f"{url}/bot2") as other:
            await asyncio.sleep(0.2)
            await a.send("secret")
            assert await asyncio.wait_for(b.recv(), 2) == "secret"
            assert await nothing_within(other)

    run(case)


def test_ac3_missing_id_closed_1008():
    async def case(server, url):
        async with websockets.connect(f"{url}/") as c:
            try:
                await asyncio.wait_for(c.recv(), 2)
            except websockets.ConnectionClosed:
                pass
            assert c.close_code == 1008

    run(case)


def test_ac4_sender_does_not_receive_own_message():
    async def case(server, url):
        async with websockets.connect(f"{url}/bot1") as a, websockets.connect(
            f"{url}/bot1"
        ) as b:
            await asyncio.sleep(0.2)
            await a.send("ping")
            assert await asyncio.wait_for(b.recv(), 2) == "ping"
            assert await nothing_within(a)

    run(case)


def test_ac5_room_removed_after_last_client_leaves():
    async def case(server, url):
        async with websockets.connect(f"{url}/roomx") as a:
            async with websockets.connect(f"{url}/roomx"):
                await asyncio.sleep(0.2)
                assert "roomx" in server.rooms
            await asyncio.sleep(0.3)
            assert "roomx" in server.rooms
        await asyncio.sleep(0.3)
        assert "roomx" not in server.rooms

    run(case)


class FakeWS:
    """Minimal connection double: async iterable, records close."""

    def __init__(self, **attrs):
        self.closed_with = None
        self.sent = []
        for k, v in attrs.items():
            setattr(self, k, v)

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration

    async def recv(self):
        raise websockets.ConnectionClosed(1000, "")

    async def close(self, code=1000, reason=""):
        self.closed_with = code

    async def send(self, msg):
        self.sent.append(msg)


class Req:
    def __init__(self, path):
        self.path = path


def test_ac7_handler_with_path_argument_and_with_connection_only():
    server = load_server()

    async def go():
        # websockets 9.1 style: (websocket, path)
        ws = FakeWS()
        await server.handler(ws, "/abc")
        assert ws.closed_with is None
        ws = FakeWS()
        await server.handler(ws, "/")
        assert ws.closed_with == 1008
        # newer style: only the connection, path on websocket.request
        ws = FakeWS(request=Req("/abc"))
        await server.handler(ws)
        assert ws.closed_with is None
        ws = FakeWS(request=Req("/"))
        await server.handler(ws)
        assert ws.closed_with == 1008
        # connection with .path attribute
        ws = FakeWS(path="/abc")
        await server.handler(ws)
        assert ws.closed_with is None
        assert "abc" not in server.rooms

    asyncio.run(go())


def read(*parts):
    with open(os.path.join(APP, *parts)) as f:
        return f.read()


def test_ac6_bot_and_backtest_connect_with_uid():
    bot = read("trading_bot", "bot.py")
    assert re.search(
        r"LOCAL_WEBSOCKET_URL'?\"?\)\.rstrip\(\s*['\"]/['\"]\s*\)\}?/\{uid\}", bot
    ) or re.search(r"rstrip\(.{1,4}/.{1,4}\).{0,20}\{uid\}", bot)
    back = read("backtesting", "backtest.py")
    assert "ws://localhost:8765/{uid}" in back
    assert not re.search(r"connect\(\s*f?[\"']ws://localhost:8765/?[\"']", back)


def test_ac8_ws_route_and_connected_removed():
    main = read("main.py")
    tree = ast.parse(main)
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert "connected" not in names
    assert "websocket_endpoint" not in main
    assert not re.search(r"\.websocket\(", main)
    assert '"/ws"' not in main and "'/ws'" not in main
    # rest of main.py unaffected
    assert '@app.post("/database")' in main
    assert "app.add_middleware(SessionMiddleware" in main
