"""F27: what a draft rule configuration would change, before a checker activates it.

back_test: every website's latest stored input snapshot is scored again with the active configuration and with the
draft, by the same pure scorer; the result is the rank and level of each website under both. Nothing is written except
one audit event. reachable: which risk levels a configuration can ever give, worked out from its rules' weights,
its thresholds and its hard rules; an action of the fixed Action Recommended rules (C39) that needs a level no case can
reach makes the configuration unusable, and activation is refused with the reason.
"""

from __future__ import annotations

import json
from fractions import Fraction

import psycopg

from app import scoring
from app.audit import record_event
from app.blobstore import BlobError

MAX_SITES = 5000
# Action Recommended (app/output.py, C39) and the levels each action needs. Verify and Other need no level.
ACTION_NEEDS = {"Monitor": ("low",), "Notice": ("high", "critical"), "Block": ("high", "critical")}


class Unreachable(Exception):
    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def _pairs(weights: list[int]):
    """Every (triggered weight, evaluated weight) the scorer can meet: a rule may be not applicable or unknown (left
    out), evaluated false, or true. Bitset over the false weight for each triggered weight (weights are 1 to 10)."""
    total = sum(weights)
    dp = [0] * (total + 1)
    dp[0] = 1
    for w in weights:
        new = dp[:]
        for t in range(total - w, -1, -1):
            if dp[t]:
                new[t + w] |= dp[t]
        for t in range(total + 1):
            new[t] |= dp[t] << w
        dp = new
    for t, bits in enumerate(dp):
        f = 0
        while bits:
            if bits & 1 and t + f:
                yield t, t + f
            bits >>= 1
            f += 1


def reachable(config: dict) -> set[str]:
    """The levels some case can get: from the red-flag % (triggered / evaluated weight), then the hard rules."""
    levels = [(lv["level"], scoring._min_pct(lv["min_pct"])) for lv in config["levels"]]
    built = [r for r in config["rules"] if r.get("detector") != "not_built"]
    out: set[str] = set()
    for t, e in _pairs([r["weight"] for r in built]):
        pct = Fraction(t * 100, e)
        out.add(max((lv for lv in levels if pct >= lv[1]), key=lambda lv: lv[1])[0])
        if len(out) == len(levels):
            break
    codes = {r["code"] for r in built}
    for h in config.get("hard_rules", []):
        if h["rule"] in codes and out:                 # a hard rule raises a lower level to its own
            out.add(h["min_level"])
    return out


def unreachable_actions(config: dict) -> list[str]:
    got = reachable(config)
    reasons = []
    for action, needs in ACTION_NEEDS.items():
        if not got & set(needs):
            reasons.append(f"'{action}' could never be recommended: it needs the level {' or '.join(needs)}, "
                           f"and with these weights, thresholds and hard rules no case can reach it "
                           f"(reachable: {', '.join(lv for lv in scoring.LEVELS if lv in got) or 'none'})")
    return reasons


def _rank(scores: dict[int, dict]) -> dict[int, int]:
    order = sorted(scores, key=lambda i: (scores[i]["red_flag_pct"] is None, -(scores[i]["red_flag_pct"] or 0), i))
    return {i: n + 1 for n, i in enumerate(order)}


def back_test(conn: psycopg.Connection, store, draft_id: int, user_id) -> dict:
    row = conn.execute("SELECT version, state::text, body FROM cfg.rule_config WHERE id = %s", (draft_id,)).fetchone()
    if row is None:
        raise LookupError(draft_id)
    version, state, body = row
    act = conn.execute("SELECT id, version, body FROM cfg.rule_config WHERE state = 'active'").fetchone()
    if act is None:
        raise LookupError("no active configuration")
    draft, active = json.loads(body), json.loads(act[2])
    runs = conn.execute(
        "SELECT DISTINCT ON (r.indicator_id) r.indicator_id, i.value_norm, encode(r.inputs_sha256, 'hex') FROM app.score_run r "
        "JOIN app.indicator i ON i.id = r.indicator_id ORDER BY r.indicator_id, r.id DESC LIMIT %s", (MAX_SITES + 1,)).fetchall()
    if len(runs) > MAX_SITES:
        raise OverflowError(MAX_SITES)
    now, new, names, unreadable = {}, {}, {}, []
    for ind, name, sha in runs:
        try:
            inputs = json.loads(b"".join(store.read_verified(sha)))
        except BlobError:
            unreadable.append(name)
            continue
        names[ind] = name
        now[ind], new[ind] = scoring.score(inputs, active), scoring.score(inputs, draft)
    r_now, r_new = _rank(now), _rank(new)
    sites = []
    for ind in sorted(names, key=lambda i: r_new[i]):
        a, b = now[ind], new[ind]
        sites.append({"website_id": ind, "website": names[ind],
                      "now": {"rank": r_now[ind], "pct": a["red_flag_pct"], "level": a["level"]},
                      "draft": {"rank": r_new[ind], "pct": b["red_flag_pct"], "level": b["level"]},
                      "rank_change": r_now[ind] - r_new[ind], "level_changed": a["level"] != b["level"]})
    out = {"draft": {"id": draft_id, "version": version, "state": state}, "active": {"id": act[0], "version": act[1]},
           "websites": len(sites), "moved_up": sum(s["rank_change"] > 0 for s in sites),
           "moved_down": sum(s["rank_change"] < 0 for s in sites), "level_changed": sum(s["level_changed"] for s in sites),
           "unreadable": unreadable, "unreachable": unreachable_actions(draft), "sites": sites,
           "note": "Each website's latest stored inputs, scored again with both configurations by the same scorer. "
                   "Rank 1 = highest red-flag %. Nothing was changed."}
    record_event(conn, action="rule_config.back_tested", entity_type="rule_config", entity_id=draft_id, actor_id=user_id,
                 payload={"against_version": act[1], "websites": len(sites), "moved_up": out["moved_up"],
                          "moved_down": out["moved_down"], "level_changed": out["level_changed"]})
    return out
