import os
import asyncio
import ccxt
from dotenv import load_dotenv

# loads the environment variables to be accessed by this py file
load_dotenv()

# supported exchanges: name -> (ccxt class, environment variable prefix)
EXCHANGES = {
    "binance": (ccxt.binance, "BINANCE"),
    "whitebit": (ccxt.whitebit, "WHITEBIT"),
}


async def get_exchange(exchange):
    """
    Creates the instance of the Exchange you want to connect to.
    you have to create a .env file and list the credentials there first
    in order to connect with your own exchange
    """

    try:
        exchange_class, prefix = EXCHANGES[exchange]
        exchange = exchange_class(
            {
                "apiKey": os.environ.get(f"{prefix}_API_KEY"),
                "secret": os.environ.get(f"{prefix}_API_SECRET"),
            }
        )

    except Exception as error:
        raise Exception("No definition of this exchange found in environment variables")

    return exchange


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
