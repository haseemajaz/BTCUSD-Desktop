import unittest
from unittest.mock import patch
import public_data as p

class AdapterParsingTests(unittest.TestCase):
    def test_coinbase(self):
        payload={"best_bid":"99990","best_ask":"100010","trades":[{"price":"100000"}]}
        with patch.object(p,"_get_json",return_value=payload):
            self.assertEqual(p._coinbase(1)["price"],100000)

    def test_kraken(self):
        with patch.object(p,"_get_json",return_value={"error":[],"result":{"XXBTZUSD":{"c":["100000"],"b":["99990"],"a":["100010"]}}}):
            self.assertEqual(p._kraken(1)["price"],100000)

    def test_binance_normalizes_open_interest_to_usd(self):
        def fake(url,timeout,*args):
            if "bookTicker" in url:return {"bidPrice":"99990","askPrice":"100010"}
            if "premiumIndex" in url:return {"markPrice":"100000","indexPrice":"99980","lastFundingRate":"0.0001"}
            if "openInterest" in url:return {"openInterest":"100"}
            if "ticker/24hr" in url:return {"priceChangePercent":"2","quoteVolume":"1000000"}
            if "depth" in url:return {"bids":[["99990","2"]],"asks":[["100010","1"]]}
            if "takerlongshort" in url:return [{"buySellRatio":"1.2"}]
            return {}
        with patch.object(p,"_get_json",side_effect=fake):
            d=p._binance(1)
        self.assertEqual(d["price"],100000)
        self.assertEqual(d["open_interest_usd"],10_000_000)
        self.assertGreater(d["book_imbalance"],0)

    def test_bybit(self):
        row={"lastPrice":"100000","bid1Price":"99990","ask1Price":"100010","markPrice":"100005","indexPrice":"100000","fundingRate":"0.0001","openInterestValue":"5000000"}
        with patch.object(p,"_get_json",return_value={"retCode":0,"result":{"list":[row]}}):
            self.assertEqual(p._bybit(1)["open_interest_usd"],5_000_000)

    def test_okx(self):
        responses=[{"data":[{"last":"100000","bidPx":"99990","askPx":"100010","open24h":"99000"}]},{"data":[{"markPx":"100005","indexPx":"100000","fundingRate":"0.0001"}]},{"data":[{"oiUsd":"6000000"}]},{"data":[{"bids":[["99990","2"]],"asks":[["100010","1"]]}]}]
        with patch.object(p,"_get_json",side_effect=responses):
            self.assertEqual(p._okx(1)["open_interest_usd"],6_000_000)

    def test_deribit(self):
        row={"last_price":100000,"best_bid_price":99990,"best_ask_price":100010,"mark_price":100005,"index_price":100000,"funding_8h":0.0001}
        with patch.object(p,"_get_json",return_value={"result":row}):
            self.assertEqual(p._deribit(1)["symbol"],"BTC-PERPETUAL")

    def test_hyperliquid(self):
        response=[{"universe":[{"name":"ETH"},{"name":"BTC"}]},[{"markPx":"3000"},{"markPx":"100000","oraclePx":"99980","openInterest":"50","funding":"0.0001"}]]
        with patch.object(p,"_get_json",return_value=response):
            self.assertEqual(p._hyperliquid(1)["open_interest_usd"],5_000_000)

if __name__=="__main__":unittest.main()
