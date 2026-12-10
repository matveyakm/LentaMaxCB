#!/usr/bin/env python3
"""
Клиент к API Ленты (api-gateway) на curl_cffi с Safari-отпечатком.

Авторизация и заголовки берутся из recon/auth.json (см. extract_auth.py —
достаёт их из HAR, снятого в Safari). Qrator пропускает только при полном
наборе кастомных заголовков + Safari TLS, поэтому используется curl_cffi.

Проверка:
    ./.venv/bin/python lenta_api.py
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path

from curl_cffi import requests as creq

from config import RECON

AUTH = RECON / "auth.json"
ORIGIN = "https://lenta.com"


class LentaClient:
    def __init__(self, auth_path: Path = AUTH) -> None:
        data = json.loads(Path(auth_path).read_text(encoding="utf-8"))
        self.session_token: str = data["session_token"]
        self.cookies: dict[str, str] = data.get("cookies") or {}
        self.headers: dict[str, str] = dict(data.get("headers") or {})
        self.headers["SessionToken"] = self.session_token
        self.headers.setdefault("Accept", "application/json")
        # часть эндпоинтов (история баллов) ждёт PassportAccessToken заголовком
        if self.cookies.get("PassportAccessToken"):
            self.headers.setdefault("PassportAccessToken", self.cookies["PassportAccessToken"])

    def _req(self, method: str, path: str, **kwargs) -> creq.Response:
        tid = secrets.token_hex(16)
        sid = secrets.token_hex(8)
        headers = dict(self.headers)
        headers["x-trace-id"] = tid
        headers["x-span-id"] = sid
        headers["traceparent"] = f"00-{tid}-{sid}-01"
        r = creq.request(
            method,
            ORIGIN + path,
            headers=headers,
            cookies=self.cookies,
            impersonate="safari",
            timeout=30,
            **kwargs,
        )
        r.raise_for_status()
        return r

    def get(self, path: str, **kwargs) -> creq.Response:
        return self._req("GET", path, **kwargs)

    def post(self, path: str, **kwargs) -> creq.Response:
        return self._req("POST", path, **kwargs)

    # ---- удобные методы ----
    def achievements(self) -> dict:
        return self.get("/api-gateway/v1/users/loyalty/achievements").json()

    def loyalty_profile(self) -> dict:
        return self.get("/api-gateway/v1/users/loyalty/profile").json()

    def purchases(
        self, start_date: str, end_date: str, limit: int = 100, offset: int = 0
    ) -> dict:
        return self.get(
            "/api-gateway/v1/purchases",
            params={
                "startDate": start_date,
                "endDate": end_date,
                "operationType": "all",
                "limit": limit,
                "offset": offset,
            },
        ).json()

    def purchase_details(self, order_id: str) -> dict:
        return self.get(
            "/api-gateway/v1/purchases/details", params={"id": order_id}
        ).json()

    def bonus_history(
        self, start_date: str, end_date: str, limit: int = 100, offset: int = 0
    ) -> dict:
        return self.get(
            "/api-gateway/v1/users/loyalty/bonus/history",
            params={
                "startDate": start_date,
                "endDate": end_date,
                "operationType": "all",
                "limit": limit,
                "offset": offset,
            },
        ).json()


if __name__ == "__main__":
    c = LentaClient()

    a = c.achievements()
    print("loyalty level:", a.get("currentMonthLoyaltyLevel"))
    print("select month:", a.get("selectCategoriesForMonthName"))
    print("nextMonthCategories:", len(a.get("nextMonthCategories") or []))
    print("showLoyaltyCongratulation:", a.get("showLoyaltyCongratulation"))

    p = c.purchases("2026-06-01", "2026-12-11", limit=100)
    orders = p.get("OrderList") or []
    print("orders keys:", [k for k in p.keys() if k != "OrderList"])
    print("orders:", len(orders))
    for o in orders[:5]:
        print("  ", o.get("DeliveryDate"), o.get("PaySum"), o.get("Id"))

    if orders:
        d = c.purchase_details(orders[0]["Id"])
        items = (d.get("OrderList") or [{}])[0].get("OrderItemList") or []
        print("items in last order:", len(items))
