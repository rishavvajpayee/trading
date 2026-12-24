"""
PYTHON WEBSOCKET SERVER FOR ASYNC REQUEST RESPONSE
"""

import asyncio
import websockets

rooms: dict[str, set] = {}


def get_bot_id(websocket, path=None):
    """
    returns the bot id (first path segment) of the connection or None
    """
    if path is None:
        path = getattr(websocket, "path", None)
    if path is None:
        request = getattr(websocket, "request", None)
        path = getattr(request, "path", None)
    if not path:
        return None
    path = path.split("?", 1)[0].strip("/")
    return path.split("/")[0] or None


async def handler(websocket, path=None):
    """
    forwards messages to the other clients connected with the same bot id
    """
    bot_id = get_bot_id(websocket, path)
    if not bot_id:
        await websocket.close(code=1008, reason="bot id required")
        return
    rooms.setdefault(bot_id, set()).add(websocket)
    try:
        async for message in websocket:
            print("Message : ", message)
            for client in [c for c in rooms.get(bot_id, ()) if c is not websocket]:
                try:
                    await client.send(message)
                except websockets.ConnectionClosed:
                    pass
    except websockets.ConnectionClosed:
        pass
    finally:
        room = rooms.get(bot_id)
        if room is not None:
            room.discard(websocket)
            if not room:
                rooms.pop(bot_id, None)


async def main():
    async with websockets.serve(handler, "localhost", 8765):
        print("running ...")
        await asyncio.Future()


if __name__ == "__main__":
    """Runs the instance forever"""
    asyncio.run(main())
