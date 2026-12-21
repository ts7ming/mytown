"""快照系统：把世界状态整理为前端所需的统一数据结构。"""
from __future__ import annotations

import json
from typing import Any, Dict, List

from .core import System
from ..navigation import decode_path, segment_tiles


class SnapshotSystem(System):
    def _rows(self, sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
        return [dict(row) for row in self.world.db.query(sql, params)]

    def build(self, running: bool = False) -> Dict[str, Any]:
        world = self.world
        registry = world.registry
        db = world.db
        mind = world.systems.get("mind")

        agents = self._rows(
            "SELECT id,name,profession,gender,spouse_id,parent_id,education,skill,"
            "personality,hobby,preference,mood,hunger,gold,house_id,task,alive,age,x,y,"
            "target_x,target_y,travel_ticks,travel_path,travel_index,"
            "former_profession,temporary,temp_until,is_user,behavior_mode FROM agents ORDER BY id"
        )
        for agent in agents:
            agent["travel_path"] = decode_path(agent["travel_path"])
            agent["gold"] = round(float(agent["gold"] or 0), 2)
            agent["house_label"] = world.house_location(agent["house_id"])["label"]
            agent["inventory"] = world.inventory(agent["id"])
            agent["inventory_label"] = {
                item: world.label(item) for item in agent["inventory"]
            }
            agent["traits"] = world.traits(agent["id"])
            agent["relations"] = world.relations_for(agent["id"], 4)
            agent["familiar_places"] = world.familiar_places(agent["id"], 4)
            agent["memories"] = world.relevant_memories(agent["id"], 5)
            definition = registry.professions.get(agent["profession"])
            agent["profession_label"] = definition.label if definition else agent["profession"]
            agent["is_mayor"] = world.is_mayor(agent)
            agent["is_temporary"] = bool(agent["temporary"])
            former = agent["former_profession"]
            agent["former_profession_label"] = (
                registry.professions[former].label if former in registry.professions else former or "-"
            )
            agent["role_label"] = agent["profession_label"]
            if agent["is_mayor"] and former:
                agent["role_label"] = f"镇长（原{agent['former_profession_label']}）"
            if agent["is_temporary"]:
                agent["role_label"] += f"（临时至{agent['temp_until']}）"
            agent["color"] = "#cf222e" if agent["is_user"] else (
                definition.color if definition else "#656d76"
            )
            agent["is_user"] = bool(agent["is_user"])
            agent["behavior_mode"] = agent["behavior_mode"] or "rule"
            agent["role_label"] = "你（化身）" if agent["is_user"] else agent["role_label"]
            hobby = registry.hobbies.get(agent["hobby"])
            agent["hobby_label"] = hobby.label if hobby else agent["hobby"]
            agent["hobby_desc"] = hobby.desc if hobby else ""
            agent["preference_label"] = world.label(agent["preference"]) if agent["preference"] else "-"

        by_id = {agent["id"]: agent for agent in agents}
        for agent in agents:
            spouse = by_id.get(agent["spouse_id"])
            parent = by_id.get(agent["parent_id"])
            agent["spouse_name"] = spouse["name"] if spouse else "-"
            agent["parent_name"] = parent["name"] if parent else "-"
            agent["children"] = [child["name"] for child in agents if child["parent_id"] == agent["id"]]
            family = f"配偶 {spouse['name']}。" if spouse else "未婚。"
            if agent["children"]:
                family += f"子女 {len(agent['children'])} 人。"
            agent["bio"] = (
                f"{agent['name']}，{agent['age']}岁{agent['gender']}性"
                f"{agent['role_label']}。性格{agent['personality']}，"
                f"爱好{agent['hobby_label']}，偏好{agent['preference_label']}。"
                f"{family}技能{agent['skill']}，教育{agent['education']}，"
                f"心情{round(agent['mood'])}，私财{agent['gold']:.0f}金，"
                f"住所{agent['house_label']}。当前{agent['task']}。"
            )
            agent["mind"] = mind.mind_for(agent["id"]) if mind else {
                "soul": "rule", "decision": None, "actions": [],
            }

        ollama_active = 0
        ollama_fallback = 0
        for agent in agents:
            metadata = (agent["mind"].get("decision") or {}).get("metadata") or {}
            if metadata.get("ollama"):
                ollama_active += 1
            elif metadata.get("fallback"):
                ollama_fallback += 1

        relationships = []
        for agent in agents:
            spouse = by_id.get(agent["spouse_id"])
            if spouse and agent["id"] < spouse["id"]:
                relationships.append({
                    "type": "婚姻", "a": agent["name"], "b": spouse["name"],
                    "detail": "配偶",
                })
            parent = by_id.get(agent["parent_id"])
            if parent:
                relationships.append({
                    "type": "亲子", "a": parent["name"], "b": agent["name"],
                    "detail": f"{agent['gender']}·{agent['profession_label']}",
                })

        animals = self._rows(
            "SELECT id,kind,hunger,alive,age,x,y,target_x,target_y,travel_ticks,travel_path,"
            "travel_index FROM animals ORDER BY id"
        )
        for animal in animals:
            animal["travel_path"] = decode_path(animal["travel_path"])
            definition = registry.animals.get(animal["kind"])
            animal["color"] = definition.color if definition else "#57606a"

        plots = []
        for plot in self._rows("SELECT id,crop,growth,water,grow_need FROM plots ORDER BY id"):
            plots.append({**plot, **world.plot_location(plot["id"])})

        nodes = []
        for node in self._rows(
            "SELECT id,kind,item,amount,max_amount,x,y,empty_ticks FROM resource_nodes ORDER BY id"
        ):
            raw = world.location(node["kind"])
            nodes.append({
                **node, "label": world.label(node["item"]),
                "color": raw["color"], "desc": raw["desc"],
            })

        prices = [
            {
                "item": row["item"], "label": world.label(row["item"]),
                "base": round(row["base_price"], 2), "current": round(row["current_price"], 2),
            }
            for row in self._rows("SELECT item,base_price,current_price FROM market_prices ORDER BY item")
        ]

        requests = [
            {
                **dict(row),
                "item_label": world.label(row["item"]) if row["item"] else "-",
                "requester_name": by_id.get(row["requester_id"], {}).get("name", "离镇居民"),
            }
            for row in self._rows(
                "SELECT * FROM profession_requests "
                "ORDER BY (status='open') DESC, tick DESC, id DESC LIMIT 30"
            )
        ]

        facility_colors = {name: loc.color for name, loc in registry.locations.items()}
        for row in self._rows("SELECT site_key,color FROM build_sites"):
            facility_colors[row["site_key"]] = row["color"]
        facilities = [
            {
                **dict(row),
                "multiplier": world.facility_multiplier(row["kind"]),
                "color": facility_colors.get(row["site_key"])
                or facility_colors.get(row["kind"], "#8250df"),
            }
            for row in self._rows(
                "SELECT id,site_key,kind,label,x,y,level,branch,built_tick "
                "FROM facilities ORDER BY kind,branch,id"
            )
        ]
        projects = [
            {
                **dict(row),
                "worker_name": by_id.get(row["worker_id"], {}).get("name", "离镇居民"),
            }
            for row in self._rows(
                "SELECT * FROM projects ORDER BY (status='active') DESC,id DESC LIMIT 20"
            )
        ]
        built_roads = self._rows("SELECT * FROM built_roads ORDER BY id")
        built_bridges = self._rows("SELECT * FROM built_bridges ORDER BY id")
        road_tiles = set(registry.navigation.roads)
        road_tiles.update(segment_tiles(built_roads))
        terrain_data = registry.terrain.snapshot()
        home = registry.locations.get("home")
        center = {"x": home.x, "y": home.y} if home else {"x": 24, "y": 16}

        return {
            "tick": world.tick(),
            "game_time": world.game_time(),
            "user_agent_id": user["id"] if (user := world.user_agent()) else None,
            "chat": world.recent_chat(),
            "appointments": self._rows(
                "SELECT * FROM appointments ORDER BY tick_due DESC,id DESC LIMIT 30"
            ),
            "plans": [
                {
                    **row,
                    "steps": json.loads(row["steps"] or "[]"),
                    "agent_name": world.agent_name(row["agent_id"]),
                }
                for row in self._rows(
                    "SELECT * FROM agent_plans WHERE status='active' ORDER BY agent_id,id DESC"
                )
            ],
            "season": world.world_value("season") or "-",
            "weather": world.world_value("weather") or "-",
            "gold": round(world.gold(), 2),
            "running": running,
            "world_name": registry.rules["name"],
            "mayor_id": world.mayor_id(),
            "mayor_name": world.mayor()["name"] if world.mayor() else "空缺",
            "governance_order": world.governance_order(),
            "science": world.science(),
            "facilities": facilities,
            "projects": projects,
            "built_roads": built_roads,
            "built_bridges": built_bridges,
            "requests": requests,
            "souls": world.soul_names(),
            "agent_souls": {
                str(agent["id"]): mind.soul_name_for(agent) if mind
                else registry.mind.get("default_soul", "rule")
                for agent in agents
            },
            "ollama_model": registry.mind.get("ollama", {}).get("model"),
            "default_soul": registry.mind.get("default_soul", "rule"),
            "ollama_active": ollama_active,
            "ollama_fallback": ollama_fallback,
            "map": {
                "width": int(registry.map_config["width"]),
                "height": int(registry.map_config["height"]),
                "unbounded": True,
                "center": center,
                "terrain": terrain_data,
                "river": registry.map_config.get("river", []),
                "river_tiles": terrain_data["river_tiles"],
                "bridges": [
                    {"x": int(bridge["x"]), "y": int(bridge["y"])}
                    for bridge in registry.map_config.get("bridges", [])
                ] + [
                    {"x": row["x"], "y": row["y"]} for row in built_bridges
                ],
                "bridge_suggestions": world.suggest_bridge_sites(),
                "roads": [
                    {"x": x, "y": y} for x, y in sorted(road_tiles)
                ],
                "locations": [
                    {
                        "key": loc.name, "label": loc.label, "x": loc.x, "y": loc.y,
                        "color": loc.color, "desc": loc.desc,
                    }
                    for loc in registry.locations.values()
                ],
                "houses": [
                    {
                        "id": row["id"], "label": row["label"],
                        "x": row["x"], "y": row["y"], "color": row["color"],
                        "household_id": row["household_id"],
                        "members": world.household_members(row["id"]),
                    }
                    for row in self._rows(
                        "SELECT id,label,x,y,color,household_id FROM houses ORDER BY id"
                    )
                ],
                "facilities": facilities,
            },
            "warehouse": [
                {"item": r["item"], "label": world.label(r["item"]), "qty": r["qty"]}
                for r in self._rows("SELECT item, qty FROM warehouse ORDER BY item")
            ],
            "agents": agents,
            "relationships": relationships,
            "animals": animals,
            "plots": plots,
            "resource_nodes": nodes,
            "prices": prices,
            "events": self._rows(
                "SELECT tick,who,action,detail FROM event_log ORDER BY id DESC LIMIT 30"
            ),
            "trades": self._rows(
                "SELECT tick,side,item,qty,price,gold FROM trade_log ORDER BY id DESC LIMIT 30"
            ),
        }
