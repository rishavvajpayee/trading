"""Tests for per-bot routing in the websocket server"""

import asyncio
import os
import socket
import sys
from types import SimpleNamespace

import websockets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


def run(coro_fn):
    async def wrapper():
        port = free_port()
        async with websockets.serve(server.handler, "localhost", port):
            await coro_fn(f"ws://localhost:{port}")

    asyncio.run(wrapper())


def test_same_uid_receives_and_sender_does_not():
    async def case(url):
        async with websockets.connect(f"{url}/a") as s, websockets.connect(
            f"{url}/a"
        ) as r, websockets.connect(f"{url}/b") as o:
            await asyncio.sleep(0.1)
            await s.send("hi")
            assert await asyncio.wait_for(r.recv(), 2) == "hi"
            for c in (s, o):
                try:
                    await asyncio.wait_for(c.recv(), 0.3)
                    assert False
                except asyncio.TimeoutError:
                    pass

    run(case)


def test_missing_id_closes_1008():
    async def case(url):
        async with websockets.connect(f"{url}/") as c:
            try:
                await asyncio.wait_for(c.recv(), 2)
            except websockets.ConnectionClosed:
                pass
            assert c.close_code == 1008

    run(case)


def test_room_removed_after_disconnect():
    async def case(url):
        async with websockets.connect(f"{url}/x"):
            await asyncio.sleep(0.1)
            assert "x" in server.rooms
        await asyncio.sleep(0.2)
        assert "x" not in server.rooms

    run(case)


def test_get_bot_id():
    assert server.get_bot_id(None, "/abc?q=1") == "abc"
    assert server.get_bot_id(SimpleNamespace(path="/z/")) == "z"
    assert server.get_bot_id(SimpleNamespace(request=SimpleNamespace(path="/n"))) == "n"
    assert server.get_bot_id(SimpleNamespace(path="/")) is None
