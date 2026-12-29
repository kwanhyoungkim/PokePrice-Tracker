import os
import requests
import base64
import re
import time
from dotenv import load_dotenv

load_dotenv()

class EbayError(Exception):
    """eBay 인증 또는 API 호출 실패"""


# 낱장 시세를 왜곡하는 매물(묶음, 모조, 등급 카드)
EXCLUDE = re.compile(r"\b(lot|bundle|proxy|custom|psa|bgs|cgc)\b", re.I)


class EbayScraper:
    def __init__(self):
        self.client_id = os.getenv("EBAY_CLIENT_ID")
        self.client_secret = os.getenv("EBAY_CLIENT_SECRET")
        self.auth_token = None
        self.expires_at = 0

    def _get_access_token(self):
        if self.auth_token and time.time() < self.expires_at:
            return self.auth_token
        if not self.client_id or not self.client_secret:
            raise EbayError(".env에 eBay 키가 없습니다.")
        try:
            res = requests.post(
                "https://api.ebay.com/identity/v1/oauth2/token",
                auth=(self.client_id, self.client_secret),
                data={"grant_type": "client_credentials",
                      "scope": "https://api.ebay.com/oauth/api_scope"},
                timeout=10)
            res.raise_for_status()
            body = res.json()
            self.auth_token = body["access_token"]
        except (requests.RequestException, ValueError, KeyError) as e:
            raise EbayError(f"eBay 인증 실패: {e}")
        # 만료 1분 전에 다시 발급
        self.expires_at = time.time() + body.get("expires_in", 7200) - 60
        return self.auth_token

    def fetch_recent_sales(self, query):
        """판매 중인 매물을 조회합니다. (실제 낙찰 내역이 아님)"""
        headers = {"Authorization": f"Bearer {self._get_access_token()}",
                   "X-EBAY-C-MARKETPLACE-ID": "EBAY_US"}
        try:
            res = requests.get(
                "https://api.ebay.com/buy/browse/v1/item_summary/search",
                headers=headers, params={"q": query, "limit": 30}, timeout=10)
            res.raise_for_status()
            items = res.json().get("itemSummaries", [])
        except (requests.RequestException, ValueError) as e:
            raise EbayError(f"eBay 조회 실패: {e}")
        return [{
            "title": i.get("title", "No Title"),
            "price": i["price"]["value"],
            "currency": i["price"].get("currency", "USD"),
            "listed_date": i.get("itemCreationDate", "")[:10],
            "link": i.get("itemWebUrl", ""),
        } for i in items
            if i.get("price", {}).get("value") and not EXCLUDE.search(i.get("title", ""))][:10]
