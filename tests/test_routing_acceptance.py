"""Acceptance tests for per-bot WebSocket routing (FND-3).

The handler is driven with in-memory connection doubles so the tests do not
depend on the installed websockets version or on real sockets.
"""

import ast
import asyncio
import importlib.util
import inspect
import os
import re
import unittest

import websockets

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SERVER = os.path.join(ROOT, "websocket", "server.py")
APP = os.path.join(ROOT, "binance", "trade_app")
EOF_MARK = object()


def load_server():
    """Import server.py without letting a module level asyncio.run block."""
    real_run = asyncio.run
    asyncio.run = lambda coro, *a, **k: coro.close()
    try:
        spec = importlib.util.spec_from_file_location("server_under_test", SERVER)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        asyncio.run = real_run
    return mod


def closed_error():
    try:
        return websockets.ConnectionClosed(1000, "")
    except TypeError:
        return websockets.ConnectionClosed(None, None)


class Req:
    def __init__(self, path):
        self.path = path


class Conn:
    """Connection double: incoming queue, recorded sends, recorded close."""

    def __init__(self, path=None, request_path=None):
        if path is not None:
            self.path = path
        if request_path is not None:
            self.request = Req(request_path)
        self.inbox = asyncio.Queue()
        self.sent = []
        self.close_code = None

    def feed(self, msg):
        self.inbox.put_nowait(msg)

    def hangup(self):
        self.inbox.put_nowait(EOF_MARK)

    def __aiter__(self):
        return self

    async def __anext__(self):
        msg = await self.inbox.get()
        if msg is EOF_MARK:
            raise StopAsyncIteration
        return msg

    async def recv(self):
        msg = await self.inbox.get()
        if msg is EOF_MARK:
            raise closed_error()
        return msg

    async def send(self, msg):
        self.sent.append(msg)

    async def close(self, code=1000, reason=""):
        self.close_code = code


def call(server, conn, path=None):
    """Call the handler the way websockets does: with a path only if it takes one."""
    if len(inspect.signature(server.handler).parameters) >= 2:
        return server.handler(conn, path)
    return server.handler(conn)


async def settle():
    for _ in range(20):
        await asyncio.sleep(0)


class RoutingTests(unittest.TestCase):
    def start(self, server, conn, path=None):
        return asyncio.ensure_future(call(server, conn, path))

    def test_ac1_same_uid_receives(self):
        server = load_server()

        async def go():
            a, b, c = Conn("/bot1"), Conn("/bot1"), Conn("/bot1")
            tasks = [self.start(server, x, x.path) for x in (a, b, c)]
            await settle()
            a.feed("hello")
            await settle()
            self.assertEqual(b.sent, ["hello"])
            self.assertEqual(c.sent, ["hello"])
            for x in (a, b, c):
                x.hangup()
            await asyncio.gather(*tasks)

        asyncio.run(go())

    def test_ac2_different_uid_receives_nothing(self):
        server = load_server()

        async def go():
            a, b, other = Conn("/bot1"), Conn("/bot1"), Conn("/bot2")
            tasks = [self.start(server, x, x.path) for x in (a, b, other)]
            await settle()
            a.feed("secret")
            await settle()
            self.assertEqual(b.sent, ["secret"])
            self.assertEqual(other.sent, [])
            for x in (a, b, other):
                x.hangup()
            await asyncio.gather(*tasks)

        asyncio.run(go())

    def test_ac3_missing_id_closed_1008(self):
        server = load_server()

        async def go():
            for path in ("/", ""):
                c = Conn(path)
                await asyncio.wait_for(call(server, c, path), 2)
                self.assertEqual(c.close_code, 1008)

        asyncio.run(go())

    def test_ac4_sender_does_not_receive_own_message(self):
        server = load_server()

        async def go():
            a, b = Conn("/bot1"), Conn("/bot1")
            tasks = [self.start(server, x, x.path) for x in (a, b)]
            await settle()
            a.feed("ping")
            b.feed("pong")
            await settle()
            self.assertEqual(b.sent, ["ping"])
            self.assertEqual(a.sent, ["pong"])
            a.hangup()
            b.hangup()
            await asyncio.gather(*tasks)

        asyncio.run(go())

    def test_ac5_room_removed_after_last_client_leaves(self):
        server = load_server()

        async def go():
            a, b = Conn("/roomx"), Conn("/roomx")
            ta = self.start(server, a, a.path)
            tb = self.start(server, b, b.path)
            await settle()
            self.assertIn("roomx", server.rooms)
            a.hangup()
            await asyncio.wait_for(ta, 2)
            self.assertIn("roomx", server.rooms)
            b.hangup()
            await asyncio.wait_for(tb, 2)
            self.assertNotIn("roomx", server.rooms)

        asyncio.run(go())

    def test_ac7_handler_signatures(self):
        server = load_server()

        async def go():
            # websockets 9.1 style: handler(websocket, path)
            c = Conn()
            t = asyncio.ensure_future(server.handler(c, "/abc"))
            await settle()
            self.assertIn("abc", server.rooms)
            c.hangup()
            await t
            self.assertNotIn("abc", server.rooms)
            c = Conn()
            await server.handler(c, "/")
            self.assertEqual(c.close_code, 1008)
            # newer style: handler(connection) only
            for kw in ({"request_path": "/abc"}, {"path": "/abc"}):
                c = Conn(**kw)
                t = asyncio.ensure_future(server.handler(c))
                await settle()
                self.assertIn("abc", server.rooms)
                c.hangup()
                await t
                self.assertNotIn("abc", server.rooms)
            c = Conn(request_path="/")
            await server.handler(c)
            self.assertEqual(c.close_code, 1008)

        asyncio.run(go())


def read(*parts):
    with open(os.path.join(APP, *parts)) as f:
        return f.read()


class SourceTests(unittest.TestCase):
    def test_ac6_bot_and_backtest_connect_with_uid(self):
        bot = read("trading_bot", "bot.py")
        self.assertRegex(bot, r"rstrip\(\s*['\"]/['\"]\s*\)[^\n]{0,10}/\{uid\}")
        self.assertIn("LOCAL_WEBSOCKET_URL", bot)
        back = read("backtesting", "backtest.py")
        self.assertIn("ws://localhost:8765/{uid}", back)

    def test_ac8_ws_route_and_connected_removed(self):
        main = read("main.py")
        tree = ast.parse(main)
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        self.assertNotIn("connected", names)
        self.assertNotIn("websocket_endpoint", main)
        self.assertIsNone(re.search(r"\.websocket\(", main))
        self.assertNotIn('"/ws"', main)
        self.assertNotIn("'/ws'", main)
        # the rest of main.py is unaffected
        self.assertIn('@app.post("/database")', main)
        self.assertIn("app.add_middleware(SessionMiddleware", main)


if __name__ == "__main__":
    unittest.main()
