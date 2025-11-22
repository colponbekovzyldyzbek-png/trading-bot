from pybit.unified_trading import HTTP
import time
import logging
from collections import deque
import json

# Настройка логирования
logging.basicConfig(
    filename='trading_bot.log',
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# Инициализация REST API
session = HTTP(testnet=False, api_key="4ASYRpztNwprBpBjOO", api_secret="F08YvHqya3JZnldcMuXvcpgPQz19BuO0CqPs")

# Настройки
symbol = "BTCUSDT"
trade_qty = 10  # в USDT
rsi_period = 14
ma_period = 20
rsi_overbought = 70
rsi_oversold = 30
take_profit_pct = 2.0
stop_loss_pct = 1.0
interval = 60

# Переменные
price_data = deque(maxlen=100)
recent_trades = deque(maxlen=50)  # для приближённого CVD
position_opened = False
entry_price = 0

# Настройки Telegram
TELEGRAM_BOT_TOKEN = "8597871006:AAEVL1-VIgZaRnr7XxPZLdToy_SDBI4hAmY"
TELEGRAM_CHAT_ID = "5575376685"

def send_telegram_message(message):
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        data = {"chat_id": TELEGRAM_CHAT_ID, "text": message}
        requests.post(url, data=data)
    except Exception as e:
        logging.error(f"Ошибка отправки в Telegram: {e}")

# Добавь импорт requests в начало файла
import requests

def calculate_rsi(prices, period=14):
    if len(prices) < period + 1:
        return 50
    deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
    gains = [max(0, delta) for delta in deltas[-period:]]
    losses = [max(0, -delta) for delta in deltas[-period:]]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    return rsi

def calculate_ma(prices, period=20):
    if len(prices) < period:
        return None
    return sum(prices[-period:]) / period

def calculate_approx_cvd(trades):
    # Приближённый CVD: если цена > средней за последние 5 трейдов — считаем как "покупка"
    if not trades:
        return 0

    prices = [float(t[4]) for t in trades]  # [T, sid, price, size, ...]
    volumes = [float(t[3]) for t in trades]

    avg_price = sum(prices) / len(prices)
    cvd = 0

    for i in range(len(trades)):
        if prices[i] > avg_price:
            cvd += volumes[i]  # покупка
        else:
            cvd -= volumes[i]  # продажа

    return cvd

def get_kline_data(symbol, interval="1m", limit=100):
    try:
        response = session.get_kline(
            category="spot",
            symbol=symbol,
            interval=interval,
            limit=limit
        )
        return response['result']['list']
    except Exception as e:
        logging.error(f"Ошибка получения kline: {e}")
        return []

def get_recent_trades(symbol, limit=50):
    try:
        response = session.get_public_trade_history(
            category="spot",
            symbol=symbol,
            limit=limit
        )
        return response['result']['list']
    except Exception as e:
        logging.error(f"Ошибка получения трейдов: {e}")
        return []

def place_spot_buy():
    try:
        session.place_order(
            category="spot",
            symbol=symbol,
            side="Buy",
            order_type="Market",
            qty=str(trade_qty),
            time_in_force="GTC"
        )
        logging.info(f"✅ Куплен спот: {symbol} на {trade_qty} USDT")
        print(f"✅ Куплен спот: {symbol} на {trade_qty} USDT")
        send_telegram_message(f"✅ Покупка: {symbol} на {trade_qty} USDT")
    except Exception as e:
        logging.error(f"❌ Ошибка покупки: {e}")
        print(f"❌ Ошибка покупки: {e}")
        send_telegram_message(f"❌ Ошибка покупки: {e}")

def close_spot_position():
    try:
        session.place_order(
            category="spot",
            symbol=symbol,
            side="Sell",
            order_type="Market",
            qty=str(trade_qty),
            time_in_force="GTC"
        )
        logging.info(f"🔒 Продан спот: {symbol}")
        print(f"🔒 Продан спот: {symbol}")
        send_telegram_message(f"🔒 Продажа: {symbol}")
    except Exception as e:
        logging.error(f"❌ Ошибка продажи: {e}")
        print(f"❌ Ошибка продажи: {e}")
        send_telegram_message(f"❌ Ошибка продажи: {e}")

def bot_logic():
    global position_opened, entry_price, recent_trades

    # Получаем последние цены
    klines = get_kline_data(symbol)
    if not klines:
        return

    # Извлекаем цены закрытия
    prices = [float(k[4]) for k in klines]
    current_price = prices[-1]
    price_data.extend(prices[-20:])

    if len(price_data) < ma_period:
        return

    # Получаем последние трейды
    trades = get_recent_trades(symbol)
    if trades:
        recent_trades.extend(trades)

    # Считаем приближённый CVD
    approx_cvd = calculate_approx_cvd(list(recent_trades))

    rsi = calculate_rsi(list(price_data), rsi_period)
    ma = calculate_ma(list(price_data), ma_period)

    if not position_opened:
        # Условия: RSI < 70, цена > MA, и приближённый CVD > 0
        if current_price > ma and rsi < rsi_overbought and approx_cvd > 0:
            place_spot_buy()
            position_opened = True
            entry_price = current_price
            logging.info(f"📊 Позиция открыта по цене: {entry_price}")
            print(f"📊 Позиция открыта по цене: {entry_price}")

    elif position_opened:
        if current_price >= entry_price * (1 + take_profit_pct / 100):
            close_spot_position()
            position_opened = False
            logging.info(f"🎯 Take profit: {current_price}")
            print(f"🎯 Take profit: {current_price}")
            send_telegram_message(f"🎯 Take profit: {current_price}")
        elif current_price <= entry_price * (1 - stop_loss_pct / 100):
            close_spot_position()
            position_opened = False
            logging.info(f"🛑 Stop loss: {current_price}")
            print(f"🛑 Stop loss: {current_price}")
            send_telegram_message(f"🛑 Stop loss: {current_price}")
        elif rsi < rsi_oversold:
            close_spot_position()
            position_opened = False
            logging.info(f"📉 Закрытие по сигналу: RSI={rsi:.2f}")
            print(f"📉 Закрытие по сигналу: RSI={rsi:.2f}")
            send_telegram_message(f"📉 Закрытие по сигналу: RSI={rsi:.2f}")

print("🚀 Бот запущен: REST + приближённый CVD")
logging.info("Бот запущен (REST + CVD)")

while True:
    try:
        bot_logic()
    except Exception as e:
        logging.error(f"Ошибка в основном цикле: {e}")
        print(f"Ошибка в основном цикле: {e}")
        send_telegram_message(f"❌ Ошибка в основном цикле: {e}")
    time.sleep(interval)