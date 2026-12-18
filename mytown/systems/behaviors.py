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


@register("gather")
def gather(world: Any, agent: sqlite3.Row) -> str:
    nodes = world.db.query("SELECT * FROM resource_nodes WHERE amount > 0 ORDER BY id")
    if not nodes:
        return "无资源可采"
    node = min(nodes, key=lambda n: (world.qty(n["item"]), n["id"]))
    if not world.ensure_at("agents", agent, world.location(node["kind"])):
        return "前往采集点"
    amount = min(3 + _bonus(world, agent), node["amount"])
    world.db.execute(
        "UPDATE resource_nodes SET amount = amount - ? WHERE id=?", (amount, node["id"])
    )
    world.add(node["item"], amount)
    world.log(agent["name"], "采集", f"{world.label(node['item'])} +{amount}")
    return "采集"


@register("farm")
def farm(world: Any, agent: sqlite3.Row) -> str:
    if world.qty("hoe") < 1:
        return "缺少锄头"
    bonus = _bonus(world, agent)
    harvest_qty = int(world.registry.rules["yield_per_harvest"]) + bonus
    seed_back = int(world.registry.rules.get("seed_per_harvest", 1))

    ready = world.db.one(
        "SELECT * FROM plots WHERE crop IS NOT NULL AND growth >= grow_need LIMIT 1"
    )
    if ready:
        if not world.ensure_at("agents", agent, world.plot_location(ready["id"])):
            return "前往农田"
        world.db.execute("UPDATE plots SET crop=NULL, growth=0, water=0 WHERE id=?", (ready["id"],))
        world.add("crop", harvest_qty)
        world.add("seed", seed_back)
        world.log(agent["name"], "收割", f"谷物 +{harvest_qty}，种子 +{seed_back}")
        return "收割"

    thirsty = world.db.one(
        "SELECT * FROM plots WHERE crop IS NOT NULL AND water = 0 AND growth < grow_need LIMIT 1"
    )
    if thirsty and world.qty("water") >= 1:
        if not world.ensure_at("agents", agent, world.plot_location(thirsty["id"])):
            return "前往农田"
        world.take("water", 1)
        world.db.execute("UPDATE plots SET water = water + 1 WHERE id=?", (thirsty["id"],))
        world.log(agent["name"], "灌溉", "水 -1")
        return "灌溉"

    empty = world.db.one("SELECT * FROM plots WHERE crop IS NULL LIMIT 1")
    if empty and world.qty("seed") >= 1 and world.qty("water") >= 1:
        if not world.ensure_at("agents", agent, world.plot_location(empty["id"])):
            return "前往农田"
        world.take("seed", 1)
        world.take("water", 1)
        world.db.execute(
            "UPDATE plots SET crop='crop', growth=0, water=1, owner_id=? WHERE id=?",
            (agent["id"], empty["id"]),
        )
        world.log(agent["name"], "播种", "种子 -1，水 -1")
        return "播种"
    return "等待田地"


@register("cook")
def cook(world: Any, agent: sqlite3.Row) -> str:
    if world.qty("pot") < 1:
        return "缺少铁锅"
    if not world.ensure_at("agents", agent, world.location("kitchen")):
        return "前往厨房"
    bonus = _bonus(world, agent)
    for recipe in world.registry.recipes:
        if recipe.tool != "pot":
            continue
        if not world.element_available(recipe.element):
            continue
        if not world.consume(recipe.inputs):
            continue
        world.add(recipe.output, recipe.qty + bonus)
        world.log(agent["name"], recipe.label, f"{world.label(recipe.output)} +{recipe.qty + bonus}")
        return recipe.label
    return "食材不足"


@register("craft")
def craft(world: Any, agent: sqlite3.Row) -> str:
    if not world.ensure_at("agents", agent, world.location("workshop")):
        return "前往工坊"
    bonus = _bonus(world, agent)
    tool_recipes = [r for r in world.registry.recipes if world.category(r.output) == "tool"]
    tool_recipes.sort(key=lambda r: 0 if r.tool is None else 1)
    for recipe in tool_recipes:
        if world.qty(recipe.output) >= int(world.registry.tool_targets.get(recipe.output, 1)):
            continue
        if recipe.tool and world.qty(recipe.tool) < 1:
            continue
        if not world.element_available(recipe.element):
            continue
        if not world.consume(recipe.inputs):
            continue
        world.add(recipe.output, recipe.qty + (bonus if recipe.qty == 1 else 0))
        world.log(agent["name"], recipe.label, f"{world.label(recipe.output)} +{recipe.qty}")
        return recipe.label
    return transform(world, agent) if world.element_recipes_available() else "打造停滞"


@register("transform")
def transform(world: Any, agent: sqlite3.Row) -> str:
    if not world.ensure_at("agents", agent, world.location("workshop")):
        return "前往工坊"
    for recipe in world.registry.element_recipes:
        if world.qty(recipe.output) >= recipe.target:
            continue
        if not all(world.element_available(e) for e in recipe.element_names):
            continue
        if not world.consume(recipe.inputs):
            continue
        world.add(recipe.output, recipe.qty)
        world.log(agent["name"], recipe.label, f"{world.label(recipe.output)} +{recipe.qty}")
        return recipe.label
    return "无转化"


@register("trade")
def trade(world: Any, agent: sqlite3.Row) -> str:
    if not world.ensure_at("agents", agent, world.location("market")):
        return "前往市集"
    market = world.registry.market
    impact = float(market.get("price_impact", 0.05))
    for item, target in market["stock_targets"].items():
        gap = world.qty(item) - int(target)
        if gap == 0:
            continue
        price = world.price(item)
        if price <= 0:
            continue
        if gap > 0:
            qty = min(gap, 5)
            world.take(item, qty)
            revenue = qty * price
            world.adjust_gold(revenue)
            world.set_price(item, price * (1 - impact))
            world.log(agent["name"], "出售", f"{world.label(item)} x{qty} +{revenue:.0f}金")
            world.record_trade("卖出", item, qty, price, revenue)
            return "出售"
        qty = min(-gap, 5, int(world.gold() // price))
        if qty > 0:
            cost = qty * price
            world.add(item, qty)
            world.adjust_gold(-cost)
            world.set_price(item, price * (1 + impact))
            world.log(agent["name"], "采购", f"{world.label(item)} x{qty} -{cost:.0f}金")
            world.record_trade("买入", item, qty, price, -cost)
            return "采购"
    return "观望"


@register("hobby")
def hobby(world: Any, agent: sqlite3.Row) -> str:
    definition = world.registry.hobbies.get(agent["hobby"])
    if not definition:
        return "休息"
    if definition.requires and world.qty(definition.requires) < 1:
        return f"缺少{world.label(definition.requires)}"
    if not world.ensure_at("agents", agent, world.location(definition.location)):
        return "前往休闲"
    if definition.consumes and not world.take(definition.consumes, 1):
        return f"缺少{world.label(definition.consumes)}"

    gain = float(world.registry.rules.get("mood_gain_per_hobby", 8))
    if definition.effect == "mood":
        gain += 4
    education = 1 if definition.effect in ("education", "skill") else 0
    world.db.execute(
        "UPDATE agents SET mood = MIN(100, mood + ?), education = education + ? WHERE id=?",
        (gain, education, agent["id"]),
    )
    return "休息·" + definition.label


@register("rest")
def rest(world: Any, agent: sqlite3.Row) -> str:
    """轮休时先回到居民区，再在住处进行爱好恢复。"""
    key = world.registry.rules.get("rest_location", "residence")
    if not world.ensure_at("agents", agent, world.location(key)):
        return "前往居民区"

    definition = world.registry.hobbies.get(agent["hobby"])
    usable = True
    if definition and definition.requires and world.qty(definition.requires) < 1:
        usable = False
    if definition and definition.consumes and not world.take(definition.consumes, 1):
        usable = False
    label = definition.label if definition and usable else "休息"
    effect = definition.effect if definition and usable else "none"

    gain = float(world.registry.rules.get("mood_gain_per_hobby", 8))
    if effect == "mood":
        gain += 4
    education = 1 if effect in ("education", "skill") else 0
    world.db.execute(
        "UPDATE agents SET mood = MIN(100, mood + ?), education = education + ? WHERE id=?",
        (gain, education, agent["id"]),
    )
    return "休息·" + label


@register("teach")
def teach(world: Any, agent: sqlite3.Row) -> str:
    if not world.ensure_at("agents", agent, world.location("school")):
        return "前往学堂"
    adult_age = int(world.registry.population.get("adult_age", 60))
    pupils = world.db.query(
        "SELECT id FROM agents WHERE alive = 1 AND age < ? AND id != ?", (adult_age, agent["id"])
    )
    if pupils:
        for pupil in pupils:
            world.db.execute(
                "UPDATE agents SET education = education + 2 WHERE id=?", (pupil["id"],)
            )
        return "授课"
    return "研修"
