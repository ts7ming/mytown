"""职业行为注册表：新增职业只需注册一个行为函数并在配置中引用。"""
from __future__ import annotations

import sqlite3
from typing import Any, Callable, Dict

Behavior = Callable[[Any, sqlite3.Row], str]
_BEHAVIORS: Dict[str, Behavior] = {}


def register(name: str):
    def decorator(fn: Behavior) -> Behavior:
        _BEHAVIORS[name] = fn
        return fn
    return decorator


def get(name: str) -> Behavior | None:
    return _BEHAVIORS.get(name)


def names() -> list[str]:
    return sorted(_BEHAVIORS)


def _bonus(world: Any, agent: sqlite3.Row) -> int:
    divisor = int(world.registry.population.get("skill_bonus_per", 10))
    return agent["skill"] // divisor if divisor else 0


def _order_priority(world: Any) -> str:
    return str(world.governance_order().get("priority", "growth"))


def _ask(world: Any, agent: sqlite3.Row, item: str, reason: str,
         escalate: bool = False) -> None:
    world.request_resource(agent, item, 1, reason, escalate=escalate)


@register("build")
def build(world: Any, agent: sqlite3.Row) -> str:
    return world.advance_project(agent)


@register("govern")
def govern(world: Any, agent: sqlite3.Row) -> str:
    if not world.is_mayor(agent):
        return "非镇长"
    if not world.governor_due():
        return "镇务已定"
    cached = world.mind.last_decisions.get(int(agent["id"])) or {}
    cached_order = (cached.get("metadata") or {}).get("order")
    if cached.get("action") == "govern" and cached_order \
            and int(cached_order.get("tick", -1)) == world.tick():
        order = cached_order
    else:
        decision = world.mind.govern_decision(agent)
        order = decision.metadata.get("order") or {
            "priority": decision.target or "growth",
            "label": "发展人口", "reason": decision.reason,
        }
    situation = world.governance_context()
    labels = {
        "relief": "救灾减亡", "food": "保障粮食",
        "birth": "鼓励生育", "growth": "发展人口",
    }
    if situation["deaths"] > 0 or situation["hungry"] >= situation["hungry_alert"]:
        order = {
            **order, "priority": "relief", "label": labels["relief"],
            "reason": f"镇长职责强制：死亡 {situation['deaths']}、饥饿 {situation['hungry']} 人，先减少死亡。",
        }
    elif situation["food"] < situation["food_alert"] * 2:
        order = {
            **order, "priority": "food", "label": labels["food"],
            "reason": f"镇长职责强制：全镇食物仅 {situation['food']}，先保障粮食。",
        }
    world.issue_order(order)
    world.collect_taxes()
    world.process_mayor_requests()
    world.expand_town()
    relief = world.dispatch_relief()
    detail = (
        f"发布镇务：{order.get('label')}。{order.get('reason', '')}"
        f"（调度 {relief['delivered']} 份粮食救济）"
    )
    world.remember(
        int(agent["id"]), "govern", order.get("priority", "growth"), detail, 8,
    )
    world.adjust_trait(int(agent["id"]), "勤勉", 0.02)
    return "发布镇务·" + str(order.get("label", "发展人口"))


@register("research")
def research(world: Any, agent: sqlite3.Row) -> str:
    if not world.ensure_at("agents", agent, world.location("lab")):
        return "前往实验室"
    config = world.registry.science
    gain = max(1, int(
        int(config.get("research_per_tick", 2)) * world.facility_multiplier("lab")
    ))
    world.adjust_science(gain)
    world.log(agent["name"], "科研", f"科学点 +{gain}")
    request = world.db.one(
        "SELECT item FROM profession_requests WHERE status='open' AND item IS NOT NULL "
        "ORDER BY tick DESC,id DESC LIMIT 1"
    )
    kind = world.facility_for_item(request["item"]) if request else "field"
    if world.tick() % max(1, int(config.get("upgrade_interval_ticks", 12))) == 0:
        world.upgrade_facility(kind)
    if world.tick() % max(1, int(config.get("branch_interval_ticks", 24))) == 0:
        world.add_branch(kind)
    return "科研"


@register("gather")
def gather(world: Any, agent: sqlite3.Row) -> str:
    nodes = list(world.db.query("SELECT * FROM resource_nodes WHERE amount > 0 ORDER BY id"))
    if not nodes:
        _ask(world, agent, "food", "采集点已枯竭，请求镇长增派人手", escalate=True)
        return "无资源可采"
    requested = world.requested_item("gatherer")
    if requested:
        targeted = [n for n in nodes if n["item"] == requested]
        if targeted:
            nodes = targeted
    priority = _order_priority(world)
    preferred: list = []
    if world.total_item("seed") < 6:
        preferred = [n for n in nodes if n["item"] == "seed"]
    elif world.total_item("crop") >= 2 and world.total_item("firewood") < 6:
        preferred = [n for n in nodes if n["item"] == "firewood"]
    elif world.total_item("food") < 10:
        preferred = [n for n in nodes if n["item"] == "berry"]
    elif priority in ("food", "relief"):
        preferred = [n for n in nodes if n["item"] in ("berry", "water", "seed", "firewood")]
    if preferred:
        nodes = preferred
    node = min(nodes, key=lambda n: (world.total_item(n["item"]), n["id"]))
    if not world.ensure_at("agents", agent, world.node_location(node)):
        return "前往采集点"
    amount = min(
        max(1, int((3 + _bonus(world, agent)) * world.facility_multiplier(node["kind"]))),
        node["amount"],
    )
    world.db.execute(
        "UPDATE resource_nodes SET amount = amount - ? WHERE id=?", (amount, node["id"])
    )
    personal = world.produce(agent, node["item"], amount)
    world.log(agent["name"], "采集",
              f"{world.label(node['item'])} +{amount}（个人 +{personal}）")
    return "采集"


@register("farm")
def farm(world: Any, agent: sqlite3.Row) -> str:
    if not world.has(agent, "hoe"):
        _ask(world, agent, "hoe", "农民缺少锄头")
        return "缺少锄头"
    bonus = _bonus(world, agent)
    if world.requested_item("farmer") == "crop":
        bonus += 2
    if _order_priority(world) in ("food", "relief"):
        bonus += 2
    harvest_qty = max(1, int(
        (int(world.registry.rules["yield_per_harvest"]) + bonus)
        * world.facility_multiplier("field")
    ))
    seed_back = int(world.registry.rules.get("seed_per_harvest", 1))

    ready = world.db.one(
        "SELECT * FROM plots WHERE crop IS NOT NULL AND growth >= grow_need LIMIT 1"
    )
    if ready:
        if not world.ensure_at("agents", agent, world.plot_location(ready["id"])):
            return "前往农田"
        world.db.execute("UPDATE plots SET crop=NULL, growth=0, water=0 WHERE id=?", (ready["id"],))
        crop_personal = world.produce(agent, "crop", harvest_qty)
        world.produce(agent, "seed", seed_back)
        world.log(agent["name"], "收割",
                  f"谷物 +{harvest_qty}（个人 +{crop_personal}），种子 +{seed_back}")
        return "收割"

    thirsty = world.db.one(
        "SELECT * FROM plots WHERE crop IS NOT NULL AND water = 0 AND growth < grow_need LIMIT 1"
    )
    if thirsty:
        if not world.has(agent, "water"):
            _ask(world, agent, "water", "田地缺水")
        else:
            if not world.ensure_at("agents", agent, world.plot_location(thirsty["id"])):
                return "前往农田"
            world.take_for(agent, "water", 1)
            world.db.execute("UPDATE plots SET water = water + 1 WHERE id=?", (thirsty["id"],))
            world.log(agent["name"], "灌溉", "水 -1")
            return "灌溉"

    empty = world.db.one("SELECT * FROM plots WHERE crop IS NULL LIMIT 1")
    if empty and not world.has(agent, "seed"):
        _ask(world, agent, "seed", "农田缺种子")
    if empty and not world.has(agent, "water"):
        _ask(world, agent, "water", "农田缺水")
    if empty and world.has(agent, "seed") and world.has(agent, "water"):
        if not world.ensure_at("agents", agent, world.plot_location(empty["id"])):
            return "前往农田"
        world.take_for(agent, "seed", 1)
        world.take_for(agent, "water", 1)
        world.db.execute(
            "UPDATE plots SET crop='crop', growth=0, water=1, owner_id=? WHERE id=?",
            (agent["id"], empty["id"]),
        )
        world.log(agent["name"], "播种", "种子 -1，水 -1")
        return "播种"
    _ask(world, agent, "crop", "耕地不足，请求镇长增派农民", escalate=True)
    return "等待田地"


@register("cook")
def cook(world: Any, agent: sqlite3.Row) -> str:
    if not world.has(agent, "pot"):
        _ask(world, agent, "pot", "厨房缺少铁锅")
        return "缺少铁锅"
    if not world.ensure_at("agents", agent, world.location("kitchen")):
        return "前往厨房"
    for item in ("crop", "firewood"):
        if not world.has(agent, item):
            _ask(world, agent, item, f"烹饪缺少{item}")
    bonus = _bonus(world, agent)
    if world.requested_item("chef") == "food":
        bonus += 1
    if _order_priority(world) in ("food", "relief"):
        bonus += 1
    for recipe in world.registry.recipes:
        if recipe.tool != "pot":
            continue
        if not world.element_available_for(agent, recipe.element):
            continue
        if not world.consume_for(agent, recipe.inputs):
            continue
        qty = max(1, int((recipe.qty + bonus) * world.facility_multiplier("kitchen")))
        personal = world.produce(agent, recipe.output, qty)
        world.log(agent["name"], recipe.label,
                  f"{world.label(recipe.output)} +{qty}（个人 +{personal}）")
        return recipe.label
    _ask(world, agent, "food", "厨房原料不足，请求镇长增派采集或农夫", escalate=True)
    return "食材不足"


@register("craft")
def craft(world: Any, agent: sqlite3.Row) -> str:
    if not world.ensure_at("agents", agent, world.location("workshop")):
        return "前往工坊"
    if not world.has(agent, "hammer"):
        _ask(world, agent, "hammer", "工匠缺少铁锤")
    for item in ("ore", "wood"):
        if not world.has(agent, item):
            _ask(world, agent, item, f"工坊缺少{item}")
    bonus = _bonus(world, agent)
    if world.requested_item("craftsman"):
        bonus += 1
    tool_recipes = [r for r in world.registry.recipes if world.category(r.output) == "tool"]
    tool_recipes.sort(key=lambda r: 0 if r.tool is None else 1)
    for recipe in tool_recipes:
        target = int(world.registry.tool_targets.get(recipe.output, 1))
        if world.has(agent, recipe.output, target):
            continue
        if recipe.tool and not world.has(agent, recipe.tool):
            continue
        if not world.element_available_for(agent, recipe.element):
            continue
        if not world.consume_for(agent, recipe.inputs):
            continue
        qty = max(1, int(
            (recipe.qty + (bonus if recipe.qty == 1 else 0))
            * world.facility_multiplier("workshop")
        ))
        personal = world.produce(agent, recipe.output, qty)
        world.log(agent["name"], recipe.label,
                  f"{world.label(recipe.output)} +{qty}（个人 +{personal}）")
        return recipe.label
    result = transform(world, agent) if world.element_recipes_available() else "打造停滞"
    if result in ("无转化", "打造停滞"):
        _ask(world, agent, "ore", "工坊原料不足，请求镇长招募临时采集者", escalate=True)
    return result


@register("transform")
def transform(world: Any, agent: sqlite3.Row) -> str:
    if not world.ensure_at("agents", agent, world.location("workshop")):
        return "前往工坊"
    recipes = list(world.registry.element_recipes)
    if _order_priority(world) in ("food", "relief"):
        recipes.sort(key=lambda r: 0 if world.category(r.output) == "food" else 1)
    for recipe in recipes:
        if world.has(agent, recipe.output, recipe.target):
            continue
        if not all(world.element_available_for(agent, e) for e in recipe.element_names):
            continue
        if not world.consume_for(agent, recipe.inputs):
            continue
        qty = max(1, int(recipe.qty * world.facility_multiplier("workshop")))
        personal = world.produce(agent, recipe.output, qty)
        world.log(agent["name"], recipe.label,
                  f"{world.label(recipe.output)} +{qty}（个人 +{personal}）")
        return recipe.label
    return "无转化"


@register("trade")
def trade(world: Any, agent: sqlite3.Row) -> str:
    """商人与市场交易：买卖都使用自己的钱包与背包，不再围绕全镇仓库。"""
    if not world.ensure_at("agents", agent, world.location("market")):
        return "前往市集"
    market = world.registry.market
    impact = float(market.get("price_impact", 0.05))
    agent_id = int(agent["id"])
    preferred = agent["preference"]

    for item, bag_qty in sorted(world.inventory(agent_id).items()):
        if bag_qty < 2 or item == preferred or world.category(item) == "tool":
            continue
        price = world.price(item)
        if price <= 0:
            continue
        qty = min(bag_qty - 1, 5)
        revenue = round(qty * price, 2)
        world.inv_take(agent_id, item, qty)
        world.adjust_agent_gold(agent_id, revenue)
        world.set_price(item, price * (1 - impact))
        world.log(agent["name"], "出售",
                  f"{world.label(item)} x{qty} +{revenue:.0f}金（个人）")
        world.record_trade("卖出", item, qty, price, revenue)
        world.remember(agent_id, "trade", item,
                       f"在市场出售 {world.label(item)} x{qty}，赚得 {revenue:.0f} 金。", 2)
        return "出售"

    need_order = (
        ("food", preferred, "seed", "water", "ale", "tea")
        if _order_priority(world) in ("food", "relief", "birth")
        else (preferred, "food", "seed", "water", "ale", "tea")
    )
    needs = [item for item in need_order if item]
    for item in dict.fromkeys(needs):
        price = world.price(item)
        if price <= 0:
            continue
        affordable = int(world.agent_gold(agent_id) // price)
        demand = max(0, 4 - world.inv_qty(agent_id, item))
        qty = min(demand, affordable, max(1, int(5 * world.facility_multiplier("market"))))
        if qty <= 0:
            continue
        cost = round(qty * price, 2)
        world.inv_add(agent_id, item, qty)
        world.adjust_agent_gold(agent_id, -cost)
        world.set_price(item, price * (1 + impact))
        world.log(agent["name"], "采购",
                  f"{world.label(item)} x{qty} -{cost:.0f}金（个人）")
        world.record_trade("买入", item, qty, price, -cost)
        world.remember(agent_id, "trade", item,
                       f"在市场采购 {world.label(item)} x{qty}，花费 {cost:.0f} 金。", 2)
        world.adjust_trait(agent_id, "勤勉", 0.01)
        return "采购"
    if world.total_item("food") < 8:
        _ask(world, agent, "food", "市集无粮可买，请求镇长调配", escalate=True)
    return "观望"


@register("hobby")
def hobby(world: Any, agent: sqlite3.Row) -> str:
    definition = world.registry.hobbies.get(agent["hobby"])
    if not definition:
        return "休闲"
    if definition.requires and not world.has(agent, definition.requires):
        return f"缺少{world.label(definition.requires)}"
    if not world.ensure_at("agents", agent, world.location(definition.location)):
        return "前往休闲"
    if definition.consumes and not world.take_for(agent, definition.consumes, 1):
        return f"缺少{world.label(definition.consumes)}"

    gain = float(world.registry.rules.get("mood_gain_per_hobby", 8))
    if definition.effect == "mood":
        gain += 4
    education = 1 if definition.effect in ("education", "skill") else 0
    world.db.execute(
        "UPDATE agents SET mood = MIN(100, mood + ?), education = education + ? WHERE id=?",
        (gain, education, agent["id"]),
    )
    return "休闲·" + definition.label


def _social_target(world: Any, agent: sqlite3.Row) -> Any:
    agent_id = int(agent["id"])
    decision = world.mind.last_decisions.get(agent_id, {})
    target = str(decision.get("target") or "")
    if target.isdigit():
        other = world.db.one("SELECT * FROM agents WHERE id=? AND alive=1", (int(target),))
        if other and abs(other["x"] - agent["x"]) + abs(other["y"] - agent["y"]) <= 8:
            return other
    radius = int(world.registry.mind.get("nearby_radius", 8))
    return world.db.one(
        "SELECT * FROM agents WHERE alive=1 AND id!=? "
        "AND ABS(x-?)+ABS(y-?)<=? ORDER BY id LIMIT 1",
        (agent_id, agent["x"], agent["y"], radius),
    )


def _social_text(world: Any, agent: sqlite3.Row) -> str:
    decision = world.mind.last_decisions.get(int(agent["id"]), {})
    return str((decision.get("metadata") or {}).get("text") or "").strip()


@register("talk")
def talk(world: Any, agent: sqlite3.Row) -> str:
    other = _social_target(world, agent)
    if not other:
        return "无人交谈"
    text = _social_text(world, agent)
    if not text:
        decision = world.mind.dialogue_decision(
            agent, other, {"topic": world.world_value("weather") or "天气"}
        )
        text = str(decision.metadata.get("text") or decision.reason)
    world.add_chat(int(agent["id"]), int(other["id"]), text, kind="talk", log_event=True)
    world.adjust_relation(int(agent["id"]), int(other["id"]), 2, 1)
    world.adjust_trait(int(agent["id"]), "友善", 0.01)
    world.mark_social(int(agent["id"]))
    return "交谈·" + other["name"]


@register("gift")
def gift(world: Any, agent: sqlite3.Row) -> str:
    other = _social_target(world, agent)
    if not other:
        return "无人可赠"
    qty = max(1, int(world.registry.social.get("gift_qty", 1)))
    item = next(
        (name for name, amount in world.inventory(int(agent["id"])).items()
         if amount >= qty and world.category(name) != "tool"),
        None,
    )
    if not item:
        return "无物可赠"
    world.inv_take(int(agent["id"]), item, qty)
    world.inv_add(int(other["id"]), item, qty)
    world.adjust_relation(int(agent["id"]), int(other["id"]), 3 * qty, 2 * qty)
    text = _social_text(world, agent) or f"送你 {world.label(item)} x{qty}。"
    world.add_chat(int(agent["id"]), int(other["id"]), text, kind="gift", log_event=True)
    world.remember(int(other["id"]), "gift", agent["name"],
                   f"收到{agent['name']}赠送的{world.label(item)} x{qty}。", 6)
    world.mark_social(int(agent["id"]))
    return "赠礼·" + other["name"]


@register("meet")
def meet(world: Any, agent: sqlite3.Row) -> str:
    other = _social_target(world, agent)
    if not other:
        return "无人可邀"
    config = world.registry.social
    decision = world.mind.last_decisions.get(int(agent["id"]), {})
    metadata = decision.get("metadata") or {}
    place = str(metadata.get("place") or config.get("appointment_place", "market"))
    lead = int(config.get("appointment_lead_ticks", 6))
    title = str(metadata.get("text") or f"与{other['name']}相约").strip()[:40]
    result = world.propose_appointment(
        int(agent["id"]), int(other["id"]), world.tick() + lead, place, title
    )
    if result.get("ok") and not other["is_user"]:
        response = world.mind.appointment_decision(
            other, agent, {"place": place, "topic": title}
        )
        world.respond_appointment(
            int(result["appointment_id"]), response.action == "meet"
        )
    world.mark_social(int(agent["id"]))
    return "邀约·" + other["name"]


@register("teach")
def teach(world: Any, agent: sqlite3.Row) -> str:
    if not world.ensure_at("agents", agent, world.location("school")):
        return "前往学堂"
    adult_age = int(world.registry.population.get("adult_age", 60))
    pupils = world.db.query(
        "SELECT id FROM agents WHERE alive = 1 AND age < ? AND id != ?", (adult_age, agent["id"])
    )
    if pupils:
        gain = max(1, int(2 * world.facility_multiplier("school")))
        for pupil in pupils:
            world.db.execute(
                "UPDATE agents SET education = education + ? WHERE id=?",
                (gain, pupil["id"]),
            )
        return "授课"
    return "研修"
