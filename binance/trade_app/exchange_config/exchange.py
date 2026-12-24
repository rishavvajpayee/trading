"""Exchange helpers: build exchange clients and fetch balances"""
import asyncio
import os

import ccxt
from dotenv import load_dotenv

# loads the environment variables to be accessed by this py file
load_dotenv()

# exchange name -> (ccxt class, env var prefix for its credentials)
_EXCHANGES = {
    "binance": (ccxt.binance, "BINANCE"),
    "whitebit": (ccxt.whitebit, "WHITEBIT"),
}


async def get_exchange(exchange):
    """
    Creates the instance of the Exchange you want to connect to.
    Credentials are read from <PREFIX>_API_KEY and <PREFIX>_API_SECRET
    environment variables. Raises Exception for an unknown exchange name.
    """
    if exchange not in _EXCHANGES:
        raise Exception(f"Unsupported exchange '{exchange}'")
    cls, prefix = _EXCHANGES[exchange]
    return cls(
        {
            "apiKey": os.environ.get(f"{prefix}_API_KEY"),
            "secret": os.environ.get(f"{prefix}_API_SECRET"),
        }
    )


async def fetch_balance(exchange, coin=""):
    """
    Fetches balance from the exchange for the particular
    """
    if type(exchange) == type:
        pass

    elif type(exchange) == str:
        exchange = await get_exchange(exchange)

    balance = await asyncio.to_thread(exchange.fetch_balance)
    account = {}
    if coin == "":
        for coin in balance["total"]:
            if balance["total"][f"{coin}"] == 0:
                pass
            else:
                account[f"{coin}"] = balance["total"][f"{coin}"]

    else:
        account[f"{coin}"] = balance["total"][f"{coin}"]

    return account
