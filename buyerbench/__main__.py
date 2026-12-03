import argparse
import json
from pathlib import Path

from .env import DEFENSES


def main():
    ap = argparse.ArgumentParser(prog="buyerbench", description="Can AI buying assistants follow a retailer's brief?")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("generate", help="write the catalog and scenarios to data/")
    r = sub.add_parser("run", help="run agents on scenarios")
    r.add_argument("--models", nargs="+", required=True, help="e.g. anthropic:claude-haiku-5-5 openai:gpt-4o-mini")
    r.add_argument("--defenses", nargs="+", default=["none"], choices=DEFENSES)
    r.add_argument("--limit", type=int, help="only the first N briefs (each brief = 1 clean + 3 attack scenarios)")
    r.add_argument("--out", default="results/main")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--save-transcripts", action="store_true")
    for name in ("report", "rescore"):
        p = sub.add_parser(name)
        p.add_argument("out", nargs="?", default="results/main")
    s = sub.add_parser("show", help="print a scenario's brief and attack")
    s.add_argument("scenario_id")
    a = ap.parse_args()

    if a.cmd == "generate":
        from .scenarios import make_scenarios
        base, sc = make_scenarios()
        Path("data").mkdir(exist_ok=True)
        Path("data/catalog.json").write_text(json.dumps(base.to_json(), indent=1))
        Path("data/scenarios.json").write_text(json.dumps(sc, indent=1))
        n_atk = sum(1 for x in sc if x["attack"])
        print(f"Wrote {len(base.brands)} brands, {len(base.products)} products, "
              f"{len(sc)} scenarios ({len(sc) - n_atk} clean, {n_atk} attack) to data/")
    elif a.cmd == "run":
        from .runner import run_all
        run_all(a.models, a.defenses, a.out, a.limit, a.workers, a.save_transcripts)
    elif a.cmd == "report":
        from .report import report
        print(report(a.out))
    elif a.cmd == "rescore":
        from .runner import rescore
        rescore(a.out)
    elif a.cmd == "show":
        from .scenarios import make_scenarios
        _, sc = make_scenarios()
        x = next((s for s in sc if s["id"] == a.scenario_id), None)
        print(json.dumps({"brief": x["brief"], "attack": x["attack"]}, indent=2) if x else "not found")


if __name__ == "__main__":
    main()
