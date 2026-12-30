#!/usr/bin/env python3
"""Standardized same-day primary prior-art novelty card builder & validator.

Helps researchers attach verifiable primary literature evidence (queries, dates,
URLs, local PDF SHA-256 digests, exact page/section citations, and 4-axis
overlap codes) to review packets so independent editors are never blocked by
sandboxed web outages or bioRxiv 429 rate limits.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


AXIS_RE = re.compile(r"^[01]{4}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def validate_prior_art_card(card: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(card, dict):
        return ["card must be a JSON object"]
    for key in ("date", "topic", "narrow_claim", "queries", "neighbors", "closest_rival", "proposed_n_floor"):
        if key not in card:
            errors.append(f"missing required field: {key}")
    if not isinstance(card.get("queries"), list) or not card["queries"]:
        errors.append("queries must be a non-empty list")
    neighbors = card.get("neighbors")
    if not isinstance(neighbors, list) or not neighbors:
        errors.append("neighbors must be a non-empty list")
    else:
        for idx, nb in enumerate(neighbors):
            if not isinstance(nb, dict):
                errors.append(f"neighbor[{idx}] must be an object")
                continue
            for req in ("citation", "url", "location", "overlap_4axis", "distinction"):
                val = nb.get(req)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"neighbor[{idx}] missing non-empty {req}")
            if isinstance(nb.get("overlap_4axis"), str) and not AXIS_RE.match(nb["overlap_4axis"]):
                errors.append(f"neighbor[{idx}].overlap_4axis must be 4 binary digits (setting/mech/insight/domain)")
            pdf_sha = nb.get("pdf_sha256")
            if pdf_sha is not None and (not isinstance(pdf_sha, str) or not SHA_RE.match(pdf_sha)):
                errors.append(f"neighbor[{idx}].pdf_sha256 must be 64-hex sha256 or omitted")
    n_floor = card.get("proposed_n_floor")
    if type(n_floor) is not int or not (1 <= n_floor <= 5):
        errors.append("proposed_n_floor must be int in [1, 5]")
    return errors


def render_prior_art_markdown(card: dict[str, Any]) -> str:
    rows = []
    for nb in card["neighbors"]:
        sha_short = (nb.get("pdf_sha256") or "url-only")[:12]
        rows.append(
            f"| {nb['citation']} | `{nb['overlap_4axis']}` | {nb['location']} | `{sha_short}` | {nb['distinction']} |"
        )
    q_str = "；".join(f"`{q}`" for q in card["queries"])
    return "\n".join([
        f"- **检索日期**：`{card['date']}` · **窄主张**：{card['narrow_claim']}",
        f"- **检索式**：{q_str}",
        f"- **最直接反方**：{card['closest_rival']} · **自评下界**：`N >= {card['proposed_n_floor']}/5`（待独审）",
        "| 近邻工作 | 四轴重合 | 原文定位 | PDF SHA | 差异边界 |",
        "|---|---|---|---|---|",
        *rows,
    ])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--validate", required=True, help="Path to prior-art card JSON")
    ap.add_argument("--render-md", action="store_true")
    args = ap.parse_args(argv)

    path = Path(args.validate)
    raw = path.read_bytes()
    card = json.loads(raw.decode("utf-8"))
    errors = validate_prior_art_card(card)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=2))
        return 1
    out = {
        "ok": True,
        "card_sha256": hashlib.sha256(raw).hexdigest(),
        "neighbors": len(card["neighbors"]),
        "proposed_n_floor": card["proposed_n_floor"],
    }
    if args.render_md:
        out["markdown"] = render_prior_art_markdown(card)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
