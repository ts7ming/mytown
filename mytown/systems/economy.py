"""经济系统：物价向基价回归；交易行为由商人职业在行为模块中执行。"""
from __future__ import annotations

from .core import System


class EconomySystem(System):
    def setup(self) -> None:
        market = self.world.registry.market
        self.world.db.execute(
            "INSERT OR REPLACE INTO world_state(key,value) VALUES('gold',?)",
            (str(market.get("initial_gold", 0)),),
        )
        for item, price in market["base_prices"].items():
            self.world.db.execute(
                "INSERT OR REPLACE INTO market_prices(item,base_price,current_price) VALUES(?,?,?)",
                (item, price, price),
            )

    def update(self) -> None:
        rate = float(self.world.registry.market.get("reversion_rate", 0.1))
        db = self.world.db
        for row in db.query("SELECT item, base_price, current_price FROM market_prices"):
            base = float(row["base_price"])
            current = float(row["current_price"])
            self.world.set_price(row["item"], current + (base - current) * rate)
