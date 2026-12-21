"""入口：默认常驻 Web 模式，--cli 为一次性模拟。"""
from __future__ import annotations

import argparse
from pathlib import Path

from .registry import Registry
from .world import World

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_DIR = ROOT / "config"


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="mytown 世界模拟")
    parser.add_argument("--cli", action="store_true", help="一次性命令行模拟（默认常驻 Web）")
    parser.add_argument("--config-dir", default=str(DEFAULT_CONFIG_DIR), help="配置目录")
    parser.add_argument("--db", default=None, help="SQLite 路径；Web 默认 world.sqlite3，CLI 默认内存库")
    parser.add_argument("--host", default="127.0.0.1", help="Web 监听地址")
    parser.add_argument("--port", type=int, default=8000, help="Web 端口")
    parser.add_argument("--interval", type=float, default=None,
                        help="每 tick 间隔秒数（默认取 config/world.json 的 simulation.seconds_per_tick）")
    parser.add_argument("--ticks", type=int, default=60, help="CLI 模式模拟 tick 数")
    parser.add_argument("--reset", action="store_true", help="重置动态世界状态")
    parser.add_argument("--quiet", action="store_true", help="CLI 模式不输出过程状态")
    args = parser.parse_args(argv)

    if args.cli:
        registry = Registry.load(args.config_dir)
        world = World(registry, db_path=args.db or ":memory:")
        world.initialize(reset=args.reset)
        world.run(args.ticks, verbose=not args.quiet)
        if not args.quiet:
            print("--- 最终状态 ---")
            world.print_status()
        return

    from .server import serve
    registry = Registry.load(args.config_dir)
    interval = args.interval
    if interval is None:
        interval = float(registry.simulation.get("seconds_per_tick", 15.0))
    serve(args.config_dir, args.db or "world.sqlite3", args.host, args.port,
          interval, args.reset)


if __name__ == "__main__":
    main()
