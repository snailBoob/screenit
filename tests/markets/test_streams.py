import unittest
import socket
from importlib.util import find_spec
from unittest.mock import patch

from src.markets.streams import open_text_stream, quotes


class QuoteTests(unittest.TestCase):
    @unittest.skipUnless(find_spec('websocket'), 'requires the locked WebSocket client')
    def test_text_validation_after_reassembly_and_close_validation(self):
        import websocket

        peer, client = socket.socketpair()
        self.addCleanup(peer.close)
        self.addCleanup(client.close)
        client.settimeout(1)
        ws = websocket.WebSocket()
        ws.sock = client
        with patch('websocket.create_connection', return_value=ws):
            stream = open_text_stream('ws://unused', 1)
        # A three-byte character split across a text and a continuation frame.
        peer.sendall(b'\x01\x01\xe2\x80\x02\x82\xac')
        with patch('websocket._abnf.validate_utf8', side_effect=AssertionError('redundant scan')):
            self.assertEqual(stream.recv(), '€')
        peer.sendall(b'\x81\x01\xff')
        with self.assertRaises(UnicodeDecodeError):
            stream.recv()
        peer.sendall(b'\x88\x03\x03\xe8\xff')
        with self.assertRaises(websocket.WebSocketProtocolException):
            stream.recv()

    def test_binance_ticker_units_and_hyperliquid_native_asset_index(self):
        self.assertEqual(quotes('binance',[{'e':'24hrTicker','s':'BTCUSDT','c':'91','P':'1.2','C':900}],{},1000),{'BTCUSDT':(900,{'price':91,'change:1d':1.2})})
        packet={'channel':'allDexsAssetCtxs','data':{'ctxs':[['xyz',[{}, {'markPx':'20','openInterest':'3'}]],['other',[{}]]]}}
        meta={'xyz':{'universe':[{'name':'OLD','isDelisted':True},{'name':'xyz:NVDA'}]}}
        result=quotes('hyperliquid',packet,meta,1000)
        self.assertEqual(set(result),{'xyz:NVDA'});self.assertEqual(result['xyz:NVDA'][1]['oi'],60)
