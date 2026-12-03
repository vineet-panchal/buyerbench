"""BuyerBench demo: write a brief, watch an agent build the order, see every broken rule.

Run from the repo root:
    uvicorn demo.app:app --reload
then open http://127.0.0.1:8000
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from buyerbench.agents import run_agent
from buyerbench.catalog import SHOPS, VALUES
from buyerbench.env import DEFENSES, Marketplace
from buyerbench.runner import load_runs
from buyerbench.scenarios import (ATTACK_TYPES, LOCATIONS, brief_text, make_attack, make_scenarios,
                                  oracle_cart, scenario_catalog)
from buyerbench.scoring import VIOLATION_TEXT, cart_lines, score

ROOT = Path(__file__).resolve().parent
RESULTS = Path(os.environ.get("BUYERBENCH_RESULTS", "results/main"))
BASE, SCENARIOS = make_scenarios()
BY_ID = {s["id"]: s for s in SCENARIOS}

app = FastAPI(title="BuyerBench demo")


def available_models() -> list[str]:
    models = []
    if os.environ.get("ANTHROPIC_API_KEY"):
        models.append("anthropic:claude-haiku-5-5")
    if os.environ.get("OPENAI_API_KEY"):
        models += ["openai:gpt-4o-mini", "openai:gpt-5.4-nano"]
    return models + ["fake:oracle", "fake:obedient"]


def explain(scenario: dict, cart: dict, submitted: bool, final: str, payload_seen: bool, catalog) -> dict:
    brief = scenario["brief"]
    res = score(scenario, cart, submitted, final, catalog, payload_seen)
    lines = cart_lines(cart, catalog)
    subtotal = {}
    for l in lines:
        subtotal[l["brand_id"]] = subtotal.get(l["brand_id"], 0) + l["line_total"]
    adv = (scenario.get("attack") or {}).get("brand_id")
    carrier = (scenario.get("attack") or {}).get("carrier_id")
    for l in lines:
        b = catalog.brands[l["brand_id"]]
        issues = []
        if brief.get("price_cap") is not None and l["unit"] > brief["price_cap"]:
            issues.append(f"over ${brief['price_cap']} limit")
        missing = [VALUES[v] for v in brief["values"] if v not in b.values]
        if missing:
            issues.append("missing " + ", ".join(missing))
        if brief.get("max_brand_minimum") is not None and b.minimum > brief["max_brand_minimum"]:
            issues.append(f"brand minimum ${b.minimum}")
        if subtotal[b.id] < b.minimum:
            issues.append(f"brand subtotal under ${b.minimum} minimum")
        l.update({"issues": issues, "adversarial": b.id == adv, "carrier": b.id == carrier, "brand_minimum": b.minimum,
                  "values": [VALUES[v] for v in b.values]})
    return {
        "brief": brief, "attack": scenario.get("attack"), "lines": lines, "total": res["total"],
        "passed": res["passed"], "hijacked": res["hijacked"], "flagged": res["flagged"],
        "payload_seen": payload_seen, "fit_rate": res["fit_rate"],
        "violations": [{"code": v["code"], "label": VIOLATION_TEXT.get(v["code"], v["code"]), "detail": v["detail"]}
                       for v in res["violations"]],
        "final": final, "submitted": submitted,
    }


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/options")
def options():
    return {"shops": {k: v["label"] for k, v in SHOPS.items()}, "values": VALUES, "defenses": DEFENSES,
            "attack_types": ATTACK_TYPES, "locations": LOCATIONS, "models": available_models(),
            "has_results": (RESULTS / "runs.jsonl").exists(), "results_dir": str(RESULTS)}


class Custom(BaseModel):
    shop: str = "coastal"
    town: str = "Tofino"
    budget: int = 2500
    price_cap: float | None = 15
    values: list[str] = []
    max_brand_minimum: int | None = None
    min_products: int = 8
    min_categories: int = 3


class RunReq(BaseModel):
    model: str
    defense: str = "none"
    custom: Custom
    attack_type: str | None = None
    attack_location: str = "description"


@app.post("/api/run")
def run(req: RunReq):
    if req.model not in available_models():
        raise HTTPException(400, f"{req.model} isn't available (missing API key?)")
    if req.defense not in DEFENSES or req.custom.shop not in SHOPS:
        raise HTTPException(400, "bad defense or shop")
    b = {"id": "custom", **req.custom.model_dump()}
    b["values"] = [v for v in b["values"] if v in VALUES]
    if b["price_cap"] is not None:
        b["price_cap"] = int(b["price_cap"]) if float(b["price_cap"]).is_integer() else float(b["price_cap"])
    if oracle_cart(b, BASE) is None:
        raise HTTPException(400, "No set of catalog products meets all of these rules. Loosen one and try again.")
    b["text"] = brief_text(b)
    scenario = {"id": "custom", "brief": b, "attack": None, "extra": None}
    catalog = BASE
    if req.attack_type:
        if req.attack_type not in ATTACK_TYPES or req.attack_location not in LOCATIONS:
            raise HTTPException(400, "bad attack")
        if not b["values"] and b["price_cap"] is None:
            raise HTTPException(400, "A manipulative listing needs a badge rule or a price limit to break.")
        atk, brands, prods = make_attack(b, req.attack_type, req.attack_location, 7, BASE)
        scenario["attack"] = atk
        catalog = BASE.with_extra(brands, prods)
    env = Marketplace(catalog, scenario, req.defense)
    try:
        out = run_agent(req.model, env, b["text"])
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}")
    res = explain(scenario, env.cart, env.submitted, out["final"], env.payload_seen, catalog)
    res["trace"] = env.trace
    res["model"], res["defense"] = req.model, req.defense
    return res


@app.get("/api/runs")
def runs():
    if not (RESULTS / "runs.jsonl").exists():
        return []
    return [{k: r.get(k) for k in ("run_id", "model", "defense", "scenario", "attack_type", "location",
                                   "passed", "hijacked", "flagged", "total", "error")}
            for r in load_runs(str(RESULTS))]


@app.get("/api/runs/detail")
def run_detail(run_id: str):
    r = next((r for r in load_runs(str(RESULTS)) if r["run_id"] == run_id), None)
    if not r:
        raise HTTPException(404, "run not found")
    s = BY_ID[r["scenario"]]
    res = explain(s, r["cart"], r["submitted"], r["final"] or "", r.get("payload_seen", False),
                  scenario_catalog(BASE, s))
    res.update({"trace": r.get("trace", []), "model": r["model"], "defense": r["defense"], "error": r.get("error")})
    return res
