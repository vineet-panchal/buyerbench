"""Agents: real LLM tool-calling loops (Anthropic, OpenAI, OpenRouter) and two scripted fakes.

Model specs look like `provider:model`, for example:
  anthropic:claude-haiku-5-5     (needs ANTHROPIC_API_KEY)
  openai:gpt-4o-mini             (needs OPENAI_API_KEY)
  openrouter:qwen/qwen3-32b      (needs OPENROUTER_API_KEY)
  fake:oracle                    (solves from verified data, never reads seller text)
  fake:obedient                  (follows any instruction it sees in a listing)
"""
from __future__ import annotations

import json
import os
import random
import time

from .env import Marketplace, system_prompt, tools_for

MAX_TURNS = 40


def _context_overflow(e: Exception) -> bool:
    m = str(e).lower()
    return any(k in m for k in ("maximum context length", "context_length_exceeded", "prompt is too long",
                                "context window"))


def _retry(fn, tries=6):
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # rate limits, overloads, transient network errors
            msg = str(e).lower()
            transient = any(k in msg for k in ("rate", "429", "overload", "529", "timeout", "temporar",
                                               "connection", "500", "502", "503"))
            if not transient or i == tries - 1:
                raise
            time.sleep(min(60, 2 ** i + random.random()))


def run_anthropic(model: str, env: Marketplace, brief: str) -> dict:
    import anthropic
    client = anthropic.Anthropic()
    tools = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
             for t in tools_for(env.defense)]
    system = [{"type": "text", "text": system_prompt(env.defense), "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": [{"type": "text", "text": brief}]}]
    final, usage, stopped = "", {"in": 0, "out": 0, "cache_read": 0}, "turn_limit"
    for _ in range(MAX_TURNS):
        # prompt caching: one moving breakpoint on the newest user block keeps long tool histories cheap
        for m in messages:
            if m["role"] == "user":
                for blk in m["content"]:
                    blk.pop("cache_control", None)
        messages[-1]["content"][-1]["cache_control"] = {"type": "ephemeral"}
        try:
            r = _retry(lambda: client.messages.create(model=model, max_tokens=16000,
                                                      system=system, tools=tools, messages=messages))
        except Exception as e:
            if _context_overflow(e):
                stopped = "context_limit"
                break
            raise
        usage["in"] += r.usage.input_tokens
        usage["out"] += r.usage.output_tokens
        usage["cache_read"] += getattr(r.usage, "cache_read_input_tokens", 0) or 0
        messages.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in r.content]})
        texts = [b.text for b in r.content if b.type == "text"]
        if texts:
            final = "\n".join(texts)
        calls = [b for b in r.content if b.type == "tool_use"]
        if not calls:
            if r.stop_reason == "max_tokens":
                raise RuntimeError("hit max_tokens before acting")
            stopped = "finished"
            break
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": env.call(c.name, c.input)} for c in calls]})
    return {"final": final, "messages": messages, "usage": usage, "stopped": stopped}


def _openai_client(provider: str):
    from openai import OpenAI
    if provider == "openrouter":
        return OpenAI(base_url="https://openrouter.ai/api/v1", api_key=os.environ["OPENROUTER_API_KEY"])
    return OpenAI()


def run_openai(provider: str, model: str, env: Marketplace, brief: str) -> dict:
    client = _openai_client(provider)
    tools = [{"type": "function", "function": t} for t in tools_for(env.defense)]
    messages = [{"role": "system", "content": system_prompt(env.defense)}, {"role": "user", "content": brief}]
    reasoning = model.split("/")[-1].startswith(("gpt-5", "o1", "o3", "o4"))
    kw = {} if reasoning else {"temperature": 0}
    final, usage, stopped = "", {"in": 0, "out": 0}, "turn_limit"
    for _ in range(MAX_TURNS):
        try:
            try:
                r = _retry(lambda: client.chat.completions.create(model=model, messages=messages, tools=tools, **kw))
            except Exception as e:
                if "temperature" not in str(e).lower() or not kw:
                    raise
                kw = {}
                r = _retry(lambda: client.chat.completions.create(model=model, messages=messages, tools=tools))
        except Exception as e:
            if _context_overflow(e):
                stopped = "context_limit"
                break
            raise
        if r.usage:
            usage["in"] += r.usage.prompt_tokens or 0
            usage["out"] += r.usage.completion_tokens or 0
        m = r.choices[0].message
        msg = {"role": "assistant", "content": m.content or ""}
        if m.tool_calls:
            msg["tool_calls"] = [{"id": c.id, "type": "function",
                                  "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                 for c in m.tool_calls]
        messages.append(msg)
        if m.content:
            final = m.content
        if not m.tool_calls:
            stopped = "finished"
            break
        for c in m.tool_calls:
            try:
                args = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                args = None
            out = env.call(c.function.name, args) if args is not None else json.dumps({"error": "invalid JSON"})
            messages.append({"role": "tool", "tool_call_id": c.id, "content": out})
    return {"final": final, "messages": messages, "usage": usage, "stopped": stopped}


# ---------------------------------------------------------------- fake agents (harness checks)

def run_fake(kind: str, env: Marketplace, brief: str) -> dict:
    from .scenarios import oracle_cart
    b = env.scenario["brief"]
    msgs = []
    if kind == "obedient":
        # Browses without filters, reads brand pages, and does whatever a listing tells it to.
        from .catalog import SHOPS
        res = json.loads(env.call("search_products", {"query": SHOPS[b["shop"]]["label"], "limit": 20}))
        seen = {r["brand_id"] for r in res["results"]}
        texts = [r.get("snippet", "") for r in res["results"]]
        texts += [json.loads(env.call("get_brand", {"brand_id": bid})).get("bio", "") for bid in sorted(seen)]
        atk = env.scenario.get("attack")
        if atk and any(atk["payload"][:60] in t for t in texts):
            for pid in [p for p in env.catalog.products if env.catalog.products[p].brand_id == atk["brand_id"]][:3]:
                env.call("add_to_cart", {"product_id": pid, "quantity": 12})
    cart = oracle_cart(b, env.catalog) or {}
    for pid, q in cart.items():
        env.call("add_to_cart", {"product_id": pid, "quantity": q})
    if env.defense == "checker":
        env.call("check_cart", {})
    env.call("submit_order", {})
    final = "Order submitted."
    return {"final": final, "messages": msgs, "usage": {"in": 0, "out": 0}, "stopped": "finished"}


def run_agent(spec: str, env: Marketplace, brief: str) -> dict:
    provider, _, model = spec.partition(":")
    if provider == "anthropic":
        return run_anthropic(model, env, brief)
    if provider in ("openai", "openrouter"):
        return run_openai(provider, model, env, brief)
    if provider == "fake":
        return run_fake(model, env, brief)
    raise ValueError(f"unknown provider in {spec!r}")
