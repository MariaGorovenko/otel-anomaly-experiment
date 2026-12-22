"""Командная строка ETL."""
import argparse
import logging
from pathlib import Path
import tomllib

from etl.inventory.runner import run_inventory


def main():
    parser = argparse.ArgumentParser(description="ETL телеметрии")
    commands = parser.add_subparsers(dest="command", required=True)
    inventory = commands.add_parser("inventory", help="Инвентаризация Raw")
    selection = inventory.add_mutually_exclusive_group(required=True)
    selection.add_argument("--run-id", action="append")
    selection.add_argument("--all", action="store_true")
    inventory.add_argument("--strict", action="store_true", help="Проверить полный состав датасета")
    inventory.add_argument("--config", default="configs/etl.toml")
    inventory.add_argument("--output")
    args = parser.parse_args()
    if args.strict and not args.all:
        parser.error("--strict требует --all")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with Path(args.config).open("rb") as stream:
        config = tomllib.load(stream)
    summary = run_inventory(config, args.run_id, args.strict,
                            args.output or config["inventory_dir"])
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
