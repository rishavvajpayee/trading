"""
PYTHON WEBSOCKET SERVER FOR ASYNC REQUEST RESPONSE

Every connection belongs to exactly one bot. The bot id is the path of the
url the client connects to, for example ``ws://localhost:8765/<bot_id>``.
A message received from a connection is only forwarded to the connections
of the same bot id, so a bot (or a client watching a bot) never sees the
messages of other bots and does not have to filter them itself.
"""

import asyncio
from collections import defaultdict
from urllib.parse import unquote, urlsplit

import websockets

HOST = "localhost"
PORT = 8765

""" bot id -> set of open connections for that bot """
connected = defaultdict(set)


def get_bot_id(path):
    """
    Extracts the bot id from the request path ( "/<bot_id>" ).
    Returns None when the path holds no id or more than one segment.
    """
    path = unquote(urlsplit(path or "").path).strip("/")
    if not path or "/" in path:
        return None
    return path


async def handler(websocket, path=None):
    """
    handles the message in the websocket sent by client and sends it
    only to the connections of the same bot id
    """
    bot_id = get_bot_id(path if path is not None else websocket.path)
    if bot_id is None:
        await websocket.close(code=1008, reason="bot id missing in url")
        return

    connected[bot_id].add(websocket)
    try:
        async for message in websocket:
            print("Message : ", bot_id, message)
            for client in list(connected[bot_id]):
                try:
                    await client.send(message)
                except websockets.ConnectionClosed:
                    pass

    except websockets.ConnectionClosed:
        pass

    finally:
        connected[bot_id].discard(websocket)
        if not connected[bot_id]:
            del connected[bot_id]


async def main():
    async with websockets.serve(handler, HOST, PORT):
        print("running ...")
        await asyncio.Future()


if __name__ == "__main__":
    """ Runs the instance forever """
    asyncio.run(main())
