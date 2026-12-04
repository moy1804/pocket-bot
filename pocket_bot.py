import os
import time
import requests
import pandas as pd

KEY = os.environ["TWELVE_API_KEY"]
TOKEN = os.environ["TG_TOKEN"]
CHAT = str(os.environ["TG_CHAT_ID"])
PAIRS = os.getenv("PAIRS", "EUR/USD,GBP/USD,USD/JPY,AUD/USD,USD/CAD").split(",")
RUN_MIN = int(os.getenv("RUN_MINUTES", "240"))
API = f"https://api.telegram.org/bot{TOKEN}"


def tg(method, **data):
    return requests.post(f"{API}/{method}", json=data, timeout=70).json()


def keyboard():
    btns = [{"text": p, "callback_data": p} for p in PAIRS]
    return {"inline_keyboard": [btns[i:i + 2] for i in range(0, len(btns), 2)]}


def fetch(pair):
    r = requests.get(
        "https://api.twelvedata.com/time_series",
        params={
            "symbol": pair,
            "interval": "1min",
            "outputsize": 80,
            "timezone": "UTC",
            "apikey": KEY,
        },
        timeout=20,
    ).json()
    if "values" not in r:
        return None, r.get("message", "Erè done.")
    now = pd.Timestamp.now(tz="UTC").tz_convert(None).floor("min")
    df = pd.DataFrame(r["values"])
    df["datetime"] = pd.to_datetime(df["datetime"])
    for c in ("open", "high", "low", "close"):
        df[c] = df[c].astype(float)
    df = df.sort_values("datetime").reset_index(drop=True)
    df = df[df["datetime"] < now]  # retire bouji k ap fòme a
    if len(df) < 40 or df["datetime"].iloc[-1] < now - pd.Timedelta(minutes=2):
        return None, "Mache a fèmen kounye a."
    return df, None


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(s, n=14):
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def analyse(df):
    c = df["close"]
    e9, e21 = ema(c, 9), ema(c, 21)
    rs = rsi(c).iloc[-1]
    macd = ema(c, 12) - ema(c, 26)
    hist = macd - ema(macd, 9)
    rising = hist.iloc[-1] > hist.iloc[-2]

    a, b = df.iloc[-2], df.iloc[-1]
    rng = b.high - b.low
    body = abs(b.close - b.open)
    lower = min(b.open, b.close) - b.low
    upper = b.high - max(b.open, b.close)

    bull = rng > 0 and (
        (b.close > b.open and a.close < a.open
         and b.close >= a.open and b.open <= a.close)
        or (lower >= 2 * body and lower >= 0.6 * rng)
    )
    bear = rng > 0 and (
        (b.close < b.open and a.close > a.open
         and b.close <= a.open and b.open >= a.close)
        or (upper >= 2 * body and upper >= 0.6 * rng)
    )

    uptrend = e9.iloc[-1] > e21.iloc[-1]
    info = (
        f"Tandans: {'monte ⬆️' if uptrend else 'desann ⬇️'}\n"
        f"RSI: {rs:.0f}\n"
        f"MACD: {'ap monte' if rising else 'ap desann'}"
    )

    if bull and uptrend and rs < 70 and rising:
        return "CALL ⬆️", info
    if bear and not uptrend and rs > 30 and not rising:
        return "PUT ⬇️", info
    return None, info


def answer(pair):
    df, err = fetch(pair)
    if err:
        return f"{pair}\n{err}"
    sig, info = analyse(df)
    if sig:
        return (
            f"{pair}\n🔔 {sig}\nEkspirasyon: 1 min\n"
            f"Antre touswit (bouji pwochen an)\n\n{info}"
        )
    return f"{pair}\n⏸ Pa gen siyal klè kounye a. Tann epi eseye ankò.\n\n{info}"


def menu(text="Chwazi yon mache:"):
    tg("sendMessage", chat_id=CHAT, text=text, reply_markup=keyboard())


# Inyore ansyen mesaj yo
offset = None
r = tg("getUpdates", offset=-1, timeout=0)
if r.get("result"):
    offset = r["result"][-1]["update_id"] + 1

menu("✅ Bot la pare. Chwazi yon mache:")
end = time.time() + RUN_MIN * 60

while time.time() < end:
    try:
        params = {"timeout": 50, "allowed_updates": ["message", "callback_query"]}
        if offset:
            params["offset"] = offset
        for u in tg("getUpdates", **params).get("result", []):
            offset = u["update_id"] + 1
            cb = u.get("callback_query")
            if cb:
                if str(cb["message"]["chat"]["id"]) != CHAT:
                    continue
                tg("answerCallbackQuery", callback_query_id=cb["id"])
                if cb["data"] in PAIRS:
                    tg("sendMessage", chat_id=CHAT, text=answer(cb["data"]))
                    menu()
            elif str(u.get("message", {}).get("chat", {}).get("id")) == CHAT:
                menu()
    except Exception as e:
        print("erè:", e)
        time.sleep(5)

tg("sendMessage", chat_id=CHAT, text="⏹ Sesyon bot la fini. Relanse l sou GitHub.")
