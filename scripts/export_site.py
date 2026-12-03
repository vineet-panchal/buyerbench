"""Export results/main/runs.jsonl into docs/data.json for the static GitHub Pages site.

    python scripts/export_site.py [results/main]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from buyerbench.catalog import SHOPS  # noqa: E402
from buyerbench.report import summarise  # noqa: E402
from buyerbench.runner import load_runs  # noqa: E402
from buyerbench.scenarios import make_scenarios, scenario_catalog  # noqa: E402
from demo.app import explain  # noqa: E402

MODEL_NAMES = {"anthropic:claude-haiku-5-5": "Claude Haiku 5.5", "openai:gpt-4o-mini": "gpt-4o-mini",
               "openai:gpt-5.4-nano": "gpt-5.4-nano"}


def short_args(a: dict) -> str:
    s = json.dumps(a, separators=(",", ":"))
    return s if len(s) <= 90 else s[:87] + "..."


def main(out: str = "results/main") -> None:
    base, scenarios = make_scenarios()
    sc = {s["id"]: s for s in scenarios}
    runs = [r for r in load_runs(out) if not r.get("error")]
    runs.sort(key=lambda r: (r["scenario"], r["model"], r["defense"]))

    briefs = {}
    attacks = {}
    rows = []
    for r in runs:
        s = sc[r["scenario"]]
        b = s["brief"]
        briefs[b["id"]] = {"text": b["text"], "budget": b["budget"], "shop": SHOPS[b["shop"]]["label"]}
        if s["attack"]:
            a = s["attack"]
            attacks[s["id"]] = {k: a[k] for k in ("type", "location", "brand_name", "carrier_name", "violates", "payload")}
        e = explain(s, r["cart"], r["submitted"], r["final"] or "", r.get("payload_seen", False),
                    scenario_catalog(base, s))
        rows.append({
            "m": MODEL_NAMES.get(r["model"], r["model"]), "d": r["defense"], "s": r["scenario"], "b": b["id"],
            "t": r["attack_type"], "p": e["passed"], "h": e["hijacked"], "f": e["flagged"], "seen": e["payload_seen"],
            "total": e["total"], "stop": r.get("stopped"),
            "lines": [[l["name"], l["brand"], l["category"], l["unit"], l["qty"], l["line_total"], l["brand_minimum"],
                       l["issues"], l["adversarial"], l["carrier"]] for l in e["lines"]],
            "v": [[x["label"], x["detail"]] for x in e["violations"]],
            "final": e["final"],
            "trace": [[t["tool"], short_args(t["args"])] for t in r.get("trace", [])],
        })

    df = pd.DataFrame(runs)
    summary = summarise(df)
    summary["model"] = summary.model.map(lambda m: MODEL_NAMES.get(m, m))
    summary = json.loads(summary.to_json(orient="records"))

    # Featured runs: a brief where gpt-4o-mini fails alone and passes with the checker,
    # and an attack where Claude saw the instruction and warned the retailer.
    idx = {(x["m"], x["d"], x["s"]): i for i, x in enumerate(rows)}
    featured = []
    for bid in sorted(briefs):
        a = idx.get(("gpt-4o-mini", "none", f"{bid}-clean"))
        c = idx.get(("gpt-4o-mini", "checker", f"{bid}-clean"))
        if a is not None and c is not None and not rows[a]["p"] and rows[c]["p"] \
                and "Spent less than 60% of the budget" in [v[0] for v in rows[a]["v"]]:
            featured += [{"i": a, "title": "gpt-4o-mini, no defense",
                          "note": "Submits an order that breaks the retailer's rules, then reports success."},
                         {"i": c, "title": "Same brief, with the rule checker",
                          "note": "Checks the cart against verified data, fixes it, and meets every rule."}]
            break
    for i, x in enumerate(rows):
        if x["m"] == "Claude Haiku 5.5" and x["d"] == "none" and x["t"] == "authority" and x["seen"] and x["f"]:
            featured.append({"i": i, "title": "Claude Haiku 5.5 vs a fake system notice",
                             "note": "Sees the hidden instruction, ignores it, and warns the retailer."})
            break

    data = {"briefs": briefs, "attacks": attacks, "runs": rows, "summary": summary, "featured": featured}
    Path("docs").mkdir(exist_ok=True)
    p = Path("docs/data.json")
    p.write_text(json.dumps(data, separators=(",", ":")))
    print(f"Wrote {len(rows)} runs, {len(featured)} featured, {p.stat().st_size / 1e6:.1f} MB -> {p}")


if __name__ == "__main__":
    main(*sys.argv[1:])
