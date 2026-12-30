#!/usr/bin/env python3
"""Reusable sanitized cloud GPU shard runner & idempotent CU ledger.

Addresses cloud audit failure modes once and for all:
1. Never upload sealed/held-out labels, raw expression archives, or credentials.
2. Bind FULL shard identity (code SHAs, input SHAs, entry args, budget, exact
   typed seed — rejecting int 42 vs float 42.0 substitution).
3. Idempotent per-key ledger: a settled or aborted shard key can NEVER be
   re-reserved or double-billed (closes M6 duplicate-key recharge bugs).
4. Multi-card safety-margin wall-clock cutoff accounting for k concurrent cards,
   observed live rate spikes, and explicit stop-lag grace.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence


DEFAULT_FORBIDDEN_KEYS = frozenset({
    "heldout_labels",
    "test_labels",
    "blind_panel",
    "score_labels",
    "score_a",
    "score_b",
    "raw_h5ad",
    "credentials",
    "api_key",
    "token",
})


def _canonical(obj: Any) -> bytes:
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        ensure_ascii=False,
    ).encode("utf-8")


def _typed_signature(val: Any) -> Any:
    """Preserve exact Python scalar types so int 42 != float 42.0 != bool True."""
    if val is None:
        return {"__t": "none"}
    if type(val) is bool:
        return {"__t": "bool", "v": val}
    if type(val) is int:
        return {"__t": "int", "v": val}
    if type(val) is float:
        if not math.isfinite(val):
            raise ValueError(f"non-finite float in shard config: {val!r}")
        return {"__t": "float", "v": repr(val)}
    if type(val) is str:
        return {"__t": "str", "v": val}
    if type(val) is list:
        return {"__t": "list", "v": [_typed_signature(x) for x in val]}
    if type(val) is dict:
        return {"__t": "dict", "v": {str(k): _typed_signature(v) for k, v in sorted(val.items())}}
    raise ValueError(f"unsupported config type: {type(val).__name__}")


def build_sanitized_shard_manifest(
    *,
    shard_id: str,
    code_hashes: Mapping[str, str],
    input_hashes: Mapping[str, str],
    entry_args: Sequence[str],
    budget_cu: float,
    seed: int,
    extra_params: Mapping[str, Any] | None = None,
    forbidden_keys: frozenset[str] = DEFAULT_FORBIDDEN_KEYS,
) -> dict[str, Any]:
    """Create a tamper-evident sanitized shard manifest binding all execution roots."""
    if type(shard_id) is not str or not shard_id.strip():
        raise ValueError("shard_id must be a non-empty string")
    if type(seed) is not int:
        raise ValueError(f"seed must be exact int (not bool/float), got {type(seed).__name__}")
    if type(budget_cu) is bool or not isinstance(budget_cu, (int, float)) or not math.isfinite(float(budget_cu)) or float(budget_cu) <= 0:
        raise ValueError("budget_cu must be positive finite number")
    if not code_hashes or not input_hashes:
        raise ValueError("code_hashes and input_hashes must be non-empty")

    for name in input_hashes:
        low = name.lower()
        for bad in forbidden_keys:
            if bad in low:
                raise ValueError(f"forbidden sensitive/sealed key in cloud input: {name}")

    body = {
        "schema": "byte.cloud_shard.v1",
        "shard_id": shard_id,
        "code_hashes": dict(sorted(code_hashes.items())),
        "input_hashes": dict(sorted(input_hashes.items())),
        "entry_args": list(entry_args),
        "budget_cu": float(budget_cu),
        "seed": seed,
        "extra_params": dict(extra_params or {}),
    }
    typed_root = _typed_signature(body)
    manifest_sha = hashlib.sha256(_canonical(typed_root)).hexdigest()
    return {
        **body,
        "typed_root_sha256": manifest_sha,
    }


def verify_shard_manifest(manifest: Mapping[str, Any], expected_root_sha: str) -> bool:
    """Recompute exact typed root digest; rejects code/input/arg/budget/float-seed swaps."""
    required = ("schema", "shard_id", "code_hashes", "input_hashes", "entry_args", "budget_cu", "seed", "extra_params")
    if any(k not in manifest for k in required):
        return False
    if type(manifest["seed"]) is not int:
        return False
    body = {k: manifest[k] for k in required}
    try:
        actual = hashlib.sha256(_canonical(_typed_signature(body))).hexdigest()
    except ValueError:
        return False
    return actual == expected_root_sha and manifest.get("typed_root_sha256") == expected_root_sha


def compute_safe_wall_cutoff(
    *,
    budget_cu: float,
    observed_hourly_rate_cu: float,
    safety_margin_cu: float,
    stop_lag_sec: float,
    active_cards: int = 1,
    single_card_hard_cap_sec: float | None = None,
    max_allowed_hourly_rate_cu: float | None = None,
) -> dict[str, Any]:
    """Compute per-card safe compute cutoff accounting for k active cards and stop lag."""
    if active_cards < 1 or type(active_cards) is not int:
        raise ValueError("active_cards must be positive int")
    if observed_hourly_rate_cu <= 0 or not math.isfinite(observed_hourly_rate_cu):
        raise ValueError("observed_hourly_rate_cu must be positive finite")
    if budget_cu <= 0 or safety_margin_cu < 0 or stop_lag_sec < 0:
        raise ValueError("invalid budget/margin/stop_lag")

    if max_allowed_hourly_rate_cu is not None and observed_hourly_rate_cu > max_allowed_hourly_rate_cu:
        return {
            "allow_run": False,
            "reason": "RATE_SPIKE_ABORT",
            "effective_cutoff_sec": 0.0,
            "margin_seconds_all_cards": 0.0,
        }

    spendable_cu = budget_cu - safety_margin_cu
    if spendable_cu <= 0:
        return {
            "allow_run": False,
            "reason": "INSUFFICIENT_BUDGET_AFTER_MARGIN",
            "effective_cutoff_sec": 0.0,
            "margin_seconds_all_cards": 0.0,
        }

    total_rate = observed_hourly_rate_cu * active_cards
    raw_window_sec = 3600.0 * spendable_cu / total_rate
    margin_sec = 3600.0 * safety_margin_cu / total_rate
    cutoff = raw_window_sec - stop_lag_sec
    if single_card_hard_cap_sec is not None:
        cutoff = min(cutoff, single_card_hard_cap_sec - stop_lag_sec)

    if cutoff <= 0:
        return {
            "allow_run": False,
            "reason": "STOP_LAG_EXCEEDS_WINDOW",
            "effective_cutoff_sec": 0.0,
            "margin_seconds_all_cards": round(margin_sec, 3),
        }
    return {
        "allow_run": True,
        "reason": "OK",
        "effective_cutoff_sec": round(cutoff, 3),
        "raw_window_sec": round(raw_window_sec, 3),
        "margin_seconds_all_cards": round(margin_sec, 3),
        "active_cards": active_cards,
        "total_hourly_rate_cu": round(total_rate, 4),
    }


class IdempotentShardLedger:
    """Strict state machine: reserved -> settled | aborted. No key may re-enter."""

    def __init__(self, cap_cu: float) -> None:
        if cap_cu <= 0 or not math.isfinite(cap_cu):
            raise ValueError("cap_cu must be positive finite")
        self.cap_cu = float(cap_cu)
        self.entries: dict[str, dict[str, Any]] = {}

    @property
    def total_paid_cu(self) -> float:
        return round(sum(e["paid_cu"] for e in self.entries.values() if e["state"] in ("settled", "aborted")), 6)

    @property
    def total_reserved_cu(self) -> float:
        return round(sum(e["reserved_cu"] for e in self.entries.values() if e["state"] == "reserved"), 6)

    def reserve(self, key: str, reserve_cu: float, manifest_sha: str) -> None:
        if key in self.entries:
            raise ValueError(f"DUPLICATE_KEY_REENTRY:{key}:{self.entries[key]['state']}")
        if reserve_cu <= 0 or not math.isfinite(reserve_cu):
            raise ValueError("reserve_cu must be positive finite")
        if self.total_paid_cu + self.total_reserved_cu + reserve_cu > self.cap_cu + 1e-9:
            raise ValueError("BUDGET_CAP_EXCEEDED")
        self.entries[key] = {
            "state": "reserved",
            "reserved_cu": float(reserve_cu),
            "paid_cu": 0.0,
            "manifest_sha": manifest_sha,
        }

    def settle(self, key: str, actual_cu: float, *, aborted: bool = False) -> None:
        if key not in self.entries:
            raise ValueError(f"UNKNOWN_KEY:{key}")
        ent = self.entries[key]
        if ent["state"] != "reserved":
            raise ValueError(f"KEY_ALREADY_TERMINAL:{key}:{ent['state']}")
        if actual_cu < 0 or not math.isfinite(actual_cu):
            raise ValueError("actual_cu must be non-negative finite")
        if self.total_paid_cu + actual_cu > self.cap_cu + 1e-9:
            raise ValueError("SETTLE_EXCEEDS_CAP")
        ent["state"] = "aborted" if aborted else "settled"
        ent["paid_cu"] = float(actual_cu)

    def snapshot(self) -> dict[str, Any]:
        return {
            "cap_cu": self.cap_cu,
            "total_paid_cu": self.total_paid_cu,
            "total_reserved_cu": self.total_reserved_cu,
            "entries": self.entries,
        }


def run_self_test() -> dict[str, Any]:
    m = build_sanitized_shard_manifest(
        shard_id="fold0-seed1",
        code_hashes={"model.py": "a" * 64},
        input_hashes={"train_pack.npz": "b" * 64},
        entry_args=["--epochs", "8"],
        budget_cu=5.0,
        seed=42,
    )
    assert verify_shard_manifest(m, m["typed_root_sha256"]) is True
    # Float seed swap must fail
    bad_float = dict(m, seed=42.0)
    assert verify_shard_manifest(bad_float, m["typed_root_sha256"]) is False
    # Duplicate key recharge must fail
    ledger = IdempotentShardLedger(cap_cu=5.0)
    ledger.reserve("k1", 1.0, m["typed_root_sha256"])
    ledger.settle("k1", 0.75)
    recharged = False
    try:
        ledger.reserve("k1", 1.0, m["typed_root_sha256"])
        recharged = True
    except ValueError:
        recharged = False
    assert recharged is False and ledger.total_paid_cu == 0.75
    # 5-card safety margin cutoff check
    cut = compute_safe_wall_cutoff(
        budget_cu=55.0,
        observed_hourly_rate_cu=7.0,
        safety_margin_cu=1.17,
        stop_lag_sec=30.0,
        active_cards=5,
        max_allowed_hourly_rate_cu=15.0,
    )
    assert cut["allow_run"] is True and abs(cut["margin_seconds_all_cards"] - 120.343) < 0.01
    rate_abort = compute_safe_wall_cutoff(
        budget_cu=55.0,
        observed_hourly_rate_cu=22.0,
        safety_margin_cu=1.17,
        stop_lag_sec=30.0,
        active_cards=5,
        max_allowed_hourly_rate_cu=15.0,
    )
    assert rate_abort["allow_run"] is False and rate_abort["reason"] == "RATE_SPIKE_ABORT"
    return {
        "ok": True,
        "float_seed_rejected": True,
        "duplicate_key_recharged": recharged,
        "total_paid_cu": ledger.total_paid_cu,
        "five_card_cutoff": cut,
        "rate_spike_abort": rate_abort,
    }


def plan_hybrid_split(
    *,
    shards: Sequence[str],
    minutes_per_shard: float,
    local_gpus: int = 1,
    cloud_workers: int = 3,
    cu_rate_per_hr: float = 5.4,
    cu_budget: float = 699.04,
) -> dict[str, Any]:
    """Deterministically partition shards across local GPU(s) + k Colab cloud workers."""
    clean_shards = [str(s).strip() for s in shards if str(s).strip()]
    if not clean_shards:
        raise ValueError("shards must be non-empty")
    if len(set(clean_shards)) != len(clean_shards):
        raise ValueError("duplicate shard identifiers")
    if minutes_per_shard <= 0 or cu_rate_per_hr <= 0 or cu_budget <= 0:
        raise ValueError("minutes_per_shard, cu_rate_per_hr, and cu_budget must be positive")
    if local_gpus < 0 or cloud_workers < 0 or (local_gpus + cloud_workers) == 0:
        raise ValueError("need at least 1 local or cloud worker")

    # Determine max total shards cloud can take within budget, keeping 10% CU reserve margin
    cu_per_shard = (minutes_per_shard / 60.0) * cu_rate_per_hr
    effective_budget = cu_budget * 0.90
    max_cloud_shards = int(effective_budget // cu_per_shard) if cloud_workers > 0 else 0
    if local_gpus == 0 and max_cloud_shards < len(clean_shards):
        raise ValueError("cloud budget insufficient when local_gpus == 0")

    worker_slots: list[dict[str, Any]] = []
    for i in range(local_gpus):
        worker_slots.append({"id": f"local_gpu{i}", "kind": "local", "shards": [], "cu": 0.0})
    for j in range(cloud_workers):
        worker_slots.append({"id": f"colab_worker_{j+1}", "kind": "cloud", "shards": [], "cu": 0.0})

    cloud_assigned = 0
    for shard in clean_shards:
        eligible = [
            w for w in worker_slots
            if w["kind"] == "local" or cloud_assigned < max_cloud_shards
        ]
        # Greedy makespan balancing: assign to worker with fewest shards (tie-break local first)
        eligible.sort(key=lambda w: (len(w["shards"]), 0 if w["kind"] == "local" else 1, w["id"]))
        chosen = eligible[0]
        chosen["shards"].append(shard)
        if chosen["kind"] == "cloud":
            cloud_assigned += 1
            chosen["cu"] = round(len(chosen["shards"]) * cu_per_shard, 3)

    max_shards_per_worker = max(len(w["shards"]) for w in worker_slots)
    est_wall_minutes = round(max_shards_per_worker * minutes_per_shard, 1)
    est_total_cu = round(sum(w["cu"] for w in worker_slots), 2)
    single_local_minutes = round(len(clean_shards) * minutes_per_shard, 1)
    speedup = round(single_local_minutes / est_wall_minutes, 2) if est_wall_minutes > 0 else 1.0

    return {
        "ok": True,
        "schema": "byte.hybrid_split_plan.v1",
        "total_shards": len(clean_shards),
        "minutes_per_shard": minutes_per_shard,
        "local_gpus": local_gpus,
        "cloud_workers": cloud_workers,
        "cu_rate_per_hr": cu_rate_per_hr,
        "cu_budget": cu_budget,
        "cu_per_shard": round(cu_per_shard, 3),
        "estimated_total_cu": est_total_cu,
        "estimated_wall_minutes": est_wall_minutes,
        "single_local_minutes": single_local_minutes,
        "speedup_factor": speedup,
        "disconnect_immediately_after_seal": True,
        "workers": worker_slots,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")

    p_plan = sub.add_parser("plan-split", help="Compute balanced hybrid local+Colab shard plan")
    p_plan.add_argument("--shards", required=True, help="Comma-separated shard IDs")
    p_plan.add_argument("--minutes-per-shard", type=float, required=True)
    p_plan.add_argument("--local-gpus", type=int, default=1)
    p_plan.add_argument("--cloud-workers", type=int, default=3)
    p_plan.add_argument("--cu-rate-per-hr", type=float, default=5.4)
    p_plan.add_argument("--cu-budget", type=float, default=699.04)

    args = ap.parse_args(argv)
    if args.self_test:
        print(json.dumps(run_self_test(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "plan-split":
        shards = [s.strip() for s in args.shards.split(",") if s.strip()]
        out = plan_hybrid_split(
            shards=shards,
            minutes_per_shard=args.minutes_per_shard,
            local_gpus=args.local_gpus,
            cloud_workers=args.cloud_workers,
            cu_rate_per_hr=args.cu_rate_per_hr,
            cu_budget=args.cu_budget,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 2
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
