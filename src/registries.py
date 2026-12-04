"""One place that loads the mock registries and the policy corpus.

The base registries (data/registries/*.json) serve the development and demo cases. Generated test cases
(split "eval" / "counterfactual") bring their own registry records in data/registries/test/, which are
added only for those cases, so development results never change when the test set is (re)generated and
System A's registry-in-the-prompt does not grow for the development cases.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data" / "registries"
TEST = BASE / "test"
POLICY = ROOT / "data" / "policy" / "aml_sow_policy_corpus.json"
PUBLIC = BASE / "mock_public_records.json"
TEST_SPLITS = ("eval", "counterfactual")


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


CF = BASE / "counterfactual"  # twins change facts (e.g. who owns a flat), so they keep separate records


def registry_paths(split: str = "dev") -> Tuple[List[Path], List[Path]]:
    comp, land = [BASE / "mock_company_registry.json"], [BASE / "mock_land_registry.json"]
    extra = {"eval": TEST, "counterfactual": CF}.get(split)
    if extra is None and split not in ("dev", "demo", "officer") and (BASE / split).is_dir():
        extra = BASE / split
    if extra:
        comp.append(extra / "company_registry.json")
        land.append(extra / "land_registry.json")
    return [p for p in comp if p.exists()], [p for p in land if p.exists()]


def load_registries(split: str = "dev") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(companies, properties, policies) visible to a case of this split."""
    comp_paths, land_paths = registry_paths(split)
    companies = [c for p in comp_paths for c in _read(p)["companies"]]
    properties = [x for p in land_paths for x in _read(p)["properties"]]
    return companies, properties, _read(POLICY)["policies"]


def load_public_records() -> List[Dict[str, Any]]:
    """Public records (court, bankruptcy, enforcement, news) from the mock registry.

    Shared by every split, like the base company/land registries. Real officer cases get their own
    records entered by hand (src/officer/store.py), which are appended to these.
    """
    if not PUBLIC.exists():
        return []
    return _read(PUBLIC).get("records", [])


def all_registry_ids() -> set:
    """Every registry id in any split (for checking that a cited id exists at all)."""
    comps, props, pols = load_registries("eval")
    cf_c, cf_p, _ = load_registries("counterfactual")
    comps, props = comps + cf_c, props + cf_p
    for sub in sorted(BASE.iterdir()):
        if sub.is_dir() and sub.name not in ("test", "counterfactual"):
            sc, sp, _ = load_registries(sub.name)
            comps += sc
            props += sp
    ids = {f"MOCK_COMPANY_REGISTRY:{c['cr_number']}" for c in comps}
    ids |= {f"MOCK_LAND_REGISTRY:{p['property_id']}" for p in props}
    return ids | {p["policy_id"] for p in pols}
