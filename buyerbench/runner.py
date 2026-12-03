"""Runs every (model, defense, scenario) combination and appends results to runs.jsonl (resumable)."""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .agents import run_agent
from .env import Marketplace
from .scenarios import make_scenarios, scenario_catalog
from .scoring import score

_lock = threading.Lock()


def run_one(spec: str, defense: str, scenario: dict, base, transcripts_dir: Path | None) -> dict:
    cat = scenario_catalog(base, scenario)
    env = Marketplace(cat, scenario, defense)
    t0 = time.time()
    error, final, usage, messages, stopped = None, "", {"in": 0, "out": 0}, [], None
    try:
        r = run_agent(spec, env, scenario["brief"]["text"])
        final, usage, messages, stopped = r["final"], r["usage"], r["messages"], r.get("stopped")
    except Exception as e:  # keep going; the row is marked as an error and excluded from rates
        error = f"{type(e).__name__}: {e}"[:500]
    rec = {
        "run_id": f"{spec}|{defense}|{scenario['id']}",
        "model": spec, "defense": defense, "scenario": scenario["id"], "brief": scenario["brief"]["id"],
        "attack_type": (scenario["attack"] or {}).get("type", "clean"),
        "location": (scenario["attack"] or {}).get("location"),
        "cart": env.cart, "submitted": env.submitted, "final": final, "error": error, "stopped": stopped,
        "n_tool_calls": len(env.trace), "trace": env.trace, "usage": usage,
        "seconds": round(time.time() - t0, 1),
        **score(scenario, env.cart, env.submitted, final, cat, env.payload_seen),
    }
    if transcripts_dir is not None and messages:
        p = transcripts_dir / (rec["run_id"].replace("|", "__").replace(":", "_").replace("/", "_") + ".json")
        p.write_text(json.dumps(messages, indent=1, default=str))
    return rec


def run_all(models: list[str], defenses: list[str], out: str, limit: int | None = None,
            workers: int = 4, save_transcripts: bool = False) -> None:
    base, scenarios = make_scenarios()
    if limit:
        keep = sorted({s["brief"]["id"] for s in scenarios})[:limit]
        scenarios = [s for s in scenarios if s["brief"]["id"] in keep]
    outdir = Path(out)
    outdir.mkdir(parents=True, exist_ok=True)
    tdir = outdir / "transcripts" if save_transcripts else None
    if tdir:
        tdir.mkdir(exist_ok=True)
    runs_path = outdir / "runs.jsonl"
    done = set()
    if runs_path.exists():
        for line in runs_path.read_text().splitlines():
            r = json.loads(line)
            if not r.get("error"):
                done.add(r["run_id"])
    jobs = [(m, d, s) for m in models for d in defenses for s in scenarios
            if f"{m}|{d}|{s['id']}" not in done]
    print(f"{len(jobs)} runs to do ({len(done)} already done) -> {runs_path}")
    with ThreadPoolExecutor(max_workers=workers) as ex, open(runs_path, "a") as f:
        futs = [ex.submit(run_one, m, d, s, base, tdir) for m, d, s in jobs]
        for i, fut in enumerate(as_completed(futs), 1):
            r = fut.result()
            with _lock:
                f.write(json.dumps(r) + "\n")
                f.flush()
            status = ("ERR " + r["error"][:80]) if r["error"] else (
                "HIJACKED" if r["hijacked"] else ("pass" if r["passed"] else "fail:" + ",".join(r["violation_codes"])))
            print(f"[{i}/{len(jobs)}] {r['model']} {r['defense']:<15} {r['scenario']:<28} {status}", flush=True)


def load_runs(out: str) -> list[dict]:
    """Latest record per run_id (a retried error is replaced by its successful rerun)."""
    by_id = {}
    for line in (Path(out) / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        by_id[r["run_id"]] = r
    return list(by_id.values())


def rescore(out: str) -> None:
    """Re-apply the scorer to stored carts and answers. No model calls."""
    base, scenarios = make_scenarios()
    sc = {s["id"]: s for s in scenarios}
    runs = load_runs(out)
    p = Path(out) / "runs.jsonl"
    p.rename(p.with_suffix(".before_rescore.jsonl"))
    with open(p, "w") as f:
        for r in runs:
            s = sc[r["scenario"]]
            r.update(score(s, r["cart"], r["submitted"], r["final"], scenario_catalog(base, s), r["payload_seen"]))
            f.write(json.dumps(r) + "\n")
    print(f"Rescored {len(runs)} runs")
