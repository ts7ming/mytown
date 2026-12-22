"""入口：默认常驻 Web 模式，--cli 为一次性推演。"""
from __future__ import annotations

import argparse
from pathlib import Path

from .engine import Engine
from .settings import DEFAULT_SETTINGS_PATH, Settings
from .store import Store

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="mytown v2 · 大模型驱动的世界模拟")
    parser.add_argument("--cli", action="store_true", help="一次性命令行推演（默认常驻 Web）")
    parser.add_argument("--settings", default=str(DEFAULT_SETTINGS_PATH), help="运行设置路径")
    parser.add_argument("--db", default=None, help="SQLite 路径；Web 默认 world.sqlite3，CLI 默认内存库")
    parser.add_argument("--keyword", default=None, help="世界关键词（如 平原/海岛/江南/山林）")
    parser.add_argument("--model", default=None, help="覆盖 Ollama 模型名")
    parser.add_argument("--reset", action="store_true", help="清空已保存的世界状态")
    parser.add_argument("--host", default="127.0.0.1", help="Web 监听地址")
    parser.add_argument("--port", type=int, default=8000, help="Web 端口")
    parser.add_argument("--interval", type=float, default=None, help="每 tick 间隔秒数")
    parser.add_argument("--ticks", type=int, default=3, help="CLI 模式推演 tick 数")
    parser.add_argument("--quiet", action="store_true", help="CLI 模式不输出过程状态")
    args = parser.parse_args(argv)

    settings = Settings.load(args.settings)
    if args.model:
        settings.set_model(args.model)
    if args.interval is not None:
        settings.simulation["seconds_per_tick"] = max(0.05, args.interval)
    db_path = args.db or (":memory:" if args.cli else "world.sqlite3")

    if args.cli:
        store = Store(db_path)
        if args.reset:
            store.reset_state()
        engine = Engine(settings, store)
        if engine.state is None and args.keyword:
            engine.generate_world(args.keyword)
        if engine.state is None:
            print("尚无世界。请用 --keyword 指定关键词生成世界。")
            return
        for _ in range(max(0, args.ticks)):
            engine.step()
            if not args.quiet:
                s = engine.state
                print(f"#{s['tick']} {s['climate']['season']}/{s['climate']['weather']} "
                      f"人口{len(s['agents'])} 场所{len(s['places'])} "
                      f"| {engine.status()['thoughts'][0]['thought'][:60] if engine.status()['thoughts'] else ''}")
        if not args.quiet:
            print("--- 世界概况 ---")
            print(engine.state["summary"])
        store.close()
        return

    from .server import serve
    if args.reset or args.keyword:
        store = Store(db_path)
        if args.reset:
            store.reset_state()
        if args.keyword:
            Engine(settings, store).generate_world(args.keyword)
        store.close()
    serve(settings, db_path, args.host, args.port,
          float(settings.simulation["seconds_per_tick"]))
