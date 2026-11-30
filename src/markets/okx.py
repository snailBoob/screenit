"""Public OKX V5 linear USDT swaps. Keep contract IDs and exchange units."""
import json
from urllib.parse import urlencode

from .metrics import number, pct

PUBLIC_WS = "wss://ws.okx.com/ws/v5/public"
CANDLE_WS = "wss://ws.okx.com/ws/v5/business"


def get(path, **params):
    from .providers import request
    packet = request("https://www.okx.com/api/v5/" + path + "?" + urlencode(params))
    if packet.get("code") != "0":
        raise OSError("OKX market data unavailable")
    return packet["data"]


def instruments():
    return {i["instId"] for i in get("public/instruments", instType="SWAP")
            if i.get("state") == "live" and i.get("settleCcy") == "USDT"
            and i.get("ctType") == "linear"}


def ticker(t):
    price, prior = number(t.get("last")), number(t.get("open24h"))
    return {k: v for k, v in {
        "price": price, "change:1d": pct(price, prior),
        "changeUsd:1d": price-prior if price and prior else None,
    }.items() if v is not None}


def rows(active, interests, funding):
    from .providers import row
    result = []
    for t in get("market/tickers", instType="SWAP"):
        s = t["instId"]
        if s not in active: continue
        metrics = ticker(t)
        if not metrics.get("price"): continue
        oi = interests.get(s, {})
        at = int(t["ts"])
        # Observed history is indexed by ticker minute. Never file a quantity
        # from a different minute in that bucket.
        aligned = oi.get("ts") and int(oi["ts"])//60000 == at//60000
        r = row(s, at, metrics, qty=number(oi.get("oiCcy")) if aligned else None)
        value = number(oi.get("oiUsd"))
        if value is not None and oi.get("ts"):
            r["metrics"]["oi"] = value
            r["metricAt"]["oi"] = int(oi["ts"])
        if s in funding:
            stamp, rate = funding[s]
            r["metrics"]["funding"] = rate
            r["metricAt"]["funding"] = stamp
        result.append(r)
    return result


def bar(x):
    return dict(t=int(x[0]), o=float(x[1]), h=float(x[2]), l=float(x[3]),
                c=float(x[4]), v=float(x[7]), n=None, d=None, final=x[8]=="1")


def candles(symbol, interval, count, before):
    params = {"instId":symbol, "bar":{"1h":"1H","4h":"4H","1d":"1Dutc"}.get(interval,interval)}
    if before is not None: params["after"] = before
    found = {}
    while len(found) < count:
        limit = min(100, count-len(found))
        page = get("market/history-candles" if "after" in params else "market/candles", **params, limit=limit)
        batch = [bar(x) for x in page if "after" not in params or int(x[0]) < int(params["after"])]
        if not batch: break
        found.update((b["t"], b) for b in batch)
        params["after"] = min(b["t"] for b in batch)
        if len(page) < limit: break
    return list(found.values())


def subscribe(sock, symbols, channels, add):
    args = [{"channel": c, "instId": s} for s in symbols for c in channels]
    for i in range(0, len(args), 100):
        sock.send(json.dumps({"op":"subscribe" if add else "unsubscribe", "args":args[i:i+100]}))


def quote_stream(symbols, funding, stop, publish):
    from websocket import create_connection
    import time
    sock = create_connection(PUBLIC_WS, timeout=30, suppress_origin=True)
    known, pending = set(), {}
    check = flush = 0
    try:
        while not stop.is_set():
            now = time.monotonic()
            if now >= check:
                active = set(symbols())
                for ids, add in ((known-active, False), (active-known, True)):
                    subscribe(sock, sorted(ids), ("tickers","funding-rate"), add)
                known, check = active, now + 60
            if not known:
                stop.wait(1)
                check = 0
                continue
            msg = json.loads(sock.recv())
            if msg.get("event") == "error": raise OSError("OKX subscription rejected")
            channel = msg.get("arg", {}).get("channel")
            for t in msg.get("data", []):
                s, stamp = t["instId"], int(t["ts"])
                if s not in known: continue
                if channel == "funding-rate":
                    rate = number(t.get("fundingRate"))
                    end, start = number(t.get("nextFundingTime")), number(t.get("fundingTime"))
                    if rate is not None and end and start and end > start:
                        funding[s] = stamp, 100*rate*3600000/(end-start)
                elif channel == "tickers" and (values := ticker(t)).get("price"):
                    if stamp >= pending.get(s,(0,))[0]: pending[s] = stamp, values
            if now >= flush and pending:
                publish("okx",pending)
                pending, flush = {}, now + 0.8
    finally:
        sock.close(timeout=1)
