import unittest
from unittest.mock import patch

from src.markets import okx
from src.markets.rolling import MinuteSeries, MINUTE


class OkxDataTests(unittest.TestCase):
    def test_native_units_and_independent_observation_times(self):
        s = "BTC-USDT-SWAP"
        t = dict(instId=s, ts="60200", last="120", open24h="100", volCcy24h="50")
        oi = {s:dict(ts="60100",oiCcy="10",oiUsd="1190")}
        with patch.object(okx, "get", return_value=[t, {**t,"instId":"BTC-USD-SWAP"}]):
            [row] = okx.rows({s},oi,{s:(60050,0.01)})
        self.assertEqual(row["metrics"], {"price":120,"change:1d":20,"changeUsd:1d":20,
                                         "oi":1190,"funding":0.01})
        self.assertEqual(row["metricAt"],{"oi":60100,"funding":60050})
        self.assertEqual(row["_qty"],10)

    def test_rolling_quote_turnover_without_fabricated_trades(self):
        series = MinuteSeries("okx")
        for i in range(10,20):
            x = [i*MINUTE,"100","101","99","100",72,2,200 if i>=15 else 100,"1" if i<19 else "0"]
            b = okx.bar(x)
            series.put(b,i*MINUTE,b["final"])
        _,m = series.metrics(19*MINUTE,None)
        self.assertEqual(m["volume:5m"],1000)
        self.assertEqual(m["volChange:5m"],100)
        self.assertNotIn("trades:5m",m)
        self.assertNotIn("volumeDelta:5m",m)
        self.assertNotIn("volume:1d",m)
