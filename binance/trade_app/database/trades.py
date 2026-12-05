"""
Trade persistence shared by the API endpoint and the trading bot
"""
from datetime import datetime
from database.config import Bot, Trade


def save_trade(db, bot_uid, buy_value=None, sell_value=None, pnl=None):
    """
    Saves a buy (new Trade row) or a sell (sell_value and pnl on the
    existing Trade) for the bot with the given bot_ids value
    """
    dbbot = db.query(Bot).filter(Bot.bot_ids == bot_uid).first()

    if buy_value:
        trade = Trade(
            bot_id=bot_uid,
            buy_value=buy_value,
            timestamp=datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        )
        dbbot.trades.append(trade)
        db.add(dbbot)
        db.commit()
        db.refresh(dbbot)

    elif sell_value:
        trade = db.query(Trade).filter(Trade.bot_id == dbbot.id).first()
        trade.sell_value = sell_value
        trade.pnl = pnl
        db.commit()

    else:
        raise Exception("cannot find a valid sell_value or buy_value")
