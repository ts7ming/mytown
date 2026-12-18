"""气候系统：五行驱动季节与天气，并修正资源再生与作物生长。"""
from __future__ import annotations

from typing import Any, Dict

from .core import System


class ClimateSystem(System):
    @property
    def config(self) -> Dict[str, Any]:
        return self.world.registry.climate

    def _season_effect(self) -> Dict[str, Any]:
        return self.config["season_effects"].get(self.world.world_value("season"), {})

    def _weather_effect(self) -> Dict[str, Any]:
        return self.config["weather_effects"].get(self.world.world_value("weather"), {})

    def hunger_multiplier(self) -> float:
        return float(self._season_effect().get("hunger", 1.0))

    def update(self) -> None:
        config = self.config
        tick = self.world.tick()
        seasons = config["seasons"]
        season = seasons[(tick // int(config["ticks_per_season"])) % len(seasons)]
        element = config["season_elements"][season]
        rotation = int(config["weather_rotation_ticks"])
        weather = (
            config["weather_by_element"][element]
            if (tick // rotation) % 2 == 0 else "阴"
        )
        old_season = self.world.world_value("season")
        old_weather = self.world.world_value("weather")
        self.world.set_world_value("season", season)
        self.world.set_world_value("weather", weather)
        if season != old_season or weather != old_weather:
            self.world.log("世界", "气候变化", f"{season} · {weather}（{element}）")

        db = self.world.db
        regen = max(0, round(float(self._season_effect().get("regen", 1.0))))
        db.execute("UPDATE resource_nodes SET amount = MIN(max_amount, amount + ?)", (regen,))
        water_delta = int(self._weather_effect().get("water", 0))
        growth = max(0, 1 + int(self._season_effect().get("growth", 0))
                     + int(self._weather_effect().get("growth", 0)))
        if water_delta:
            db.execute(
                "UPDATE plots SET water = MAX(0, water + ?) WHERE crop IS NOT NULL",
                (water_delta,),
            )
        db.execute(
            "UPDATE plots SET growth = MIN(grow_need, growth + ?), water = water - 1 "
            "WHERE crop IS NOT NULL AND water > 0",
            (growth,),
        )
