"""默认规则灵魂：以生存与繁衍为优先级，作为大模型灵魂的参考实现。"""
from __future__ import annotations

from ..cognition import Decision, Perception, Soul, register_soul


@register_soul("rule")
class RuleSoul(Soul):
    name = "rule"

    def decide(self, perception: Perception) -> Decision:
        state = perception.self_state
        env = perception.environment
        available = {action["key"] for action in perception.available_actions}
        goals = env.get("goals") or ["生存", "繁衍"]
        order = env.get("governance_order") or {}
        priority = str(order.get("priority", "growth"))

        food = env.get("food")
        own_food = env.get("own_food")
        house_food = env.get("house_food")
        gold = float(state.get("gold", 0) or 0)
        hunger = float(state.get("hunger", 0))
        source = "个人背包" if food and own_food == food else \
            "自家储备" if food and house_food == food else \
            "其他家庭互助" if food and env.get("shared_food") == food else "公共仓库"

        if not env.get("arrived", True) and "move" in available:
            return Decision(
                "move",
                target=env.get("travel_target"),
                reason="先抵达目标地点，再继续生存与繁衍活动。",
            )

        eat_threshold = float(env.get("eat_threshold", 25))
        if priority == "relief":
            eat_threshold *= 0.8
        if "eat" in available and food and hunger >= eat_threshold:
            return Decision(
                "eat",
                reason=(f"生存优先：饥饿达到 {round(hunger)}，"
                        f"{source}有可吃的{food}。"
                        + ("镇长救灾指令要求提前进食。" if priority == "relief" else "")),
            )

        if "build" in available and env.get("project"):
            project = env["project"]
            return Decision(
                "build", target=project.get("site_key"),
                reason=(f"服从镇长开荒令：{project.get('label')} "
                        f"进度 {project.get('progress')}/{project.get('required')}。"),
            )

        if "govern" in available and env.get("govern_due"):
            return Decision(
                "govern", target="home",
                reason=(f"镇长职责：当前镇务为{order.get('label', '发展人口')}，"
                        "根据人口、粮食与死亡情况更新全镇指令。"),
            )

        targets = env.get("available_targets") or []
        if "talk" in available and targets:
            user = next((item for item in targets if item.get("is_user")), None)
            if user and perception.tick % 4 == 0:
                return Decision(
                    "talk", target=str(user["id"]),
                    reason="看到你在附近，主动打声招呼。",
                    metadata={"text": "你好，今天想聊点什么？"},
                )
            if perception.tick % 11 == 0:
                other = targets[perception.tick % len(targets)]
                return Decision(
                    "talk", target=str(other["id"]),
                    reason=f"与{other.get('name')}闲聊，维持邻里关系。",
                    metadata={"text": f"{other.get('name')}，最近过得怎么样？"},
                )
        if "meet" in available and targets and perception.tick % 23 == 0:
            other = targets[perception.tick % len(targets)]
            return Decision(
                "meet", target=str(other["id"]),
                reason=f"想约{other.get('name')}稍后在市集碰面。",
                metadata={"place": "market", "text": f"{other.get('name')}，我们约个时间在市集见吧。"},
            )

        if "work" in available:
            reason = (
                f"生存优先：食物储备不足或私财仅 {gold:.0f} 金，需要劳动获取资源。"
                if not food or gold < 30
                else f"繁衍优先：劳动积累家庭食物与财富，当前 {gold:.0f} 金。"
            )
            return Decision(
                "work", target=env.get("work_location"),
                reason=f"听从镇长「{order.get('label', '发展人口')}」指令：{reason}",
            )

        if "hobby" in available and float(state.get("mood", 100)) < 40 and food:
            return Decision(
                "hobby",
                target=env.get("hobby_location"),
                reason="基本生存资源充足，通过爱好恢复心情以维持家庭关系。",
            )

        if "繁衍" in goals and not perception.relationships.get("spouse") \
                and "move" in available:
            return Decision(
                "move", target="home",
                reason="繁衍目标：尚无配偶，前往镇中心结识潜在伴侣。",
            )

        favourite = next(
            (item["place"] for item in perception.place_familiarity
             if item.get("familiarity", 0) >= 10), None
        )
        if "move" in available and favourite:
            return Decision(
                "move", target=favourite,
                reason=f"对{favourite}已形成熟悉与偏好，闲暇时想去看看。",
            )

        return Decision("idle", reason="生存与繁衍需求暂不紧迫，保持闲适。")
