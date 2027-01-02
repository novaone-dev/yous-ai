"""
Yous AI — Official metrics for Protocol 1.6.

This module implements ONLY the score aggregation from traces
(error_px, error_rel, success_* already pre-filled by the agent).

It does NOT re-run the simulation. Computing errors from predicted
coordinates and target (which requires `Environnement`) stays in
`verify_certificat.py`.

Strict correspondence with `_verifier_scores_mode` in `verify_certificat.py`.

Reference: Protocol 1.6, seed 98412, 500 tasks.
"""

import math
from typing import Any, Dict, List

from protocole import (
    SEUIL_PX,
    SEUIL_REL,
)

# ============================================================
# OFFICIAL CONSTANTS
# ============================================================

# Mapping mode (used in per_task_trace) -> prefix (used in scores)
# NOTE: values stay in French because they are the actual JSON keys
#       present in rapport_agent_enqueteur.json and enforced by
#       verify_certificat.py.
MODE_PREFIX: Dict[str, str] = {
    "aleatoire": "aleatoire",
    "naive": "naive",
    "normal": "normal",
    "ood_annonce": "ood_annonce",
    "ood_aveugle_sans": "ood_aveugle_sans_reest",
    "ood_aveugle_avec": "ood_aveugle_avec_reest",
}

# Reference scores (AgentEnqueteur, seed 98412, 500 tasks)
REFERENCE_SCORES: Dict[str, float] = {
    "normal": 98.2,
    "ood_annonce": 98.0,
    "ood_aveugle_sans_reest": 6.2,
    "ood_aveugle_avec_reest": 97.8,
}

# Non-regression tolerance (percentage points)
REFERENCE_TOLERANCE = 1.5


# ============================================================
# ERROR COMPUTATION (helper for tests and programmatic use)
# ============================================================

def compute_error(
    pred_x: float,
    pred_y: float,
    target_x: float,
    target_y: float,
    distance_reference: float,
    seuil_px: float = SEUIL_PX,
    seuil_rel: float = SEUIL_REL,
) -> Dict[str, Any]:
    """
    Compute error and success flags for ONE prediction.

    Args:
        pred_x, pred_y      : predicted coordinates
        target_x, target_y  : target coordinates (final state)
        distance_reference  : reference trajectory length
        seuil_px            : pixel threshold (default 25.0)
        seuil_rel           : relative threshold (default 0.05)

    Returns:
        dict with error_px, error_rel, success_px, success_rel,
        success_combined (same names and rounding as the reference report).
    """
    error_px = math.hypot(pred_x - target_x, pred_y - target_y)
    error_rel = (
        error_px / distance_reference
        if distance_reference > 1.0
        else error_px
    )
    success_px = error_px < seuil_px
    success_rel = error_rel < seuil_rel
    success_combined = success_px or success_rel

    return {
        "error_px": round(error_px, 4),
        "error_rel": round(error_rel, 6),
        "success_px": success_px,
        "success_rel": success_rel,
        "success_combined": success_combined,
    }


# ============================================================
# PER-MODE AGGREGATION (extracted from _verifier_scores_mode)
# ============================================================

def aggregate_mode_scores(
    traces: List[Dict[str, Any]],
    mode: str,
    nb_taches: int,
) -> Dict[str, Any]:
    """
    Aggregate scores for ONE mode from a list of traces.

    Args:
        traces    : list of traces (each with erreur_px, erreur_rel,
                    success_px, success_rel, success_combined,
                    invalid_response)
        mode      : mode name as used in per_task_trace
                    ("normal", "ood_annonce", "ood_aveugle_sans",
                     "ood_aveugle_avec", "aleatoire", "naive")
        nb_taches : total number of tasks (percentage denominator)

    Returns:
        dict with the 6 keys expected by the reference report
    """
    if mode not in MODE_PREFIX:
        raise ValueError(f"Unknown mode: {mode}")

    prefix = MODE_PREFIX[mode]

    valid = [t for t in traces if not t.get("invalid_response", False)]
    invalid_count = len(traces) - len(valid)

    if valid:
        mean_px = round(sum(t["erreur_px"] for t in valid) / len(valid), 4)
        mean_rel = round(sum(t["erreur_rel"] for t in valid) / len(valid), 6)
    else:
        mean_px = None
        mean_rel = None

    count_px = sum(1 for t in valid if t.get("success_px"))
    count_rel = sum(1 for t in valid if t.get("success_rel"))
    count_combined = sum(1 for t in valid if t.get("success_combined"))

    return {
        f"{prefix}_px_moyen": mean_px,
        f"{prefix}_erreur_relative": mean_rel,
        f"succes_pct_25px_{prefix}": round(100.0 * count_px / nb_taches, 2),
        f"succes_pct_rel_{prefix}": round(100.0 * count_rel / nb_taches, 2),
        f"succes_combine_pct_{prefix}": round(100.0 * count_combined / nb_taches, 2),
        f"nb_invalides_{prefix}": invalid_count,
    }


def aggregate_all_modes(
    per_task_trace: List[Dict[str, Any]],
    nb_taches: int,
) -> Dict[str, Any]:
    """
    Aggregate scores for ALL modes present in a report.

    Args:
        per_task_trace : the per_task_trace field of the report
        nb_taches      : total number of tasks

    Returns:
        merged dict with scores of every mode
    """
    traces_by_mode: Dict[str, List[Dict[str, Any]]] = {}
    for trace in per_task_trace:
        mode = trace["mode"]
        traces_by_mode.setdefault(mode, []).append(trace)

    scores: Dict[str, Any] = {}
    for mode, traces in traces_by_mode.items():
        scores.update(aggregate_mode_scores(traces, mode, nb_taches))
    return scores


# ============================================================
# REFERENCE SCORE VERIFICATION
# ============================================================

def check_reference_scores(
    scores: Dict[str, Any],
    tolerance: float = REFERENCE_TOLERANCE,
) -> Dict[str, Any]:
    """
    Compare computed scores against the 4 reference scores.

    Args:
        scores    : dict returned by aggregate_all_modes
        tolerance : allowed margin (default ±1.5 pt)

    Returns:
        dict with status, max_diff, details per mode
    """
    details = {}
    max_diff = 0.0

    for mode_key, expected in REFERENCE_SCORES.items():
        score_key = f"succes_combine_pct_{mode_key}"
        actual = scores.get(score_key)
        if actual is None:
            details[mode_key] = {
                "expected": expected,
                "actual": None,
                "diff": None,
                "ok": False,
            }
            max_diff = float("inf")
            continue
        diff = abs(actual - expected)
        max_diff = max(max_diff, diff)
        details[mode_key] = {
            "expected": expected,
            "actual": actual,
            "diff": round(diff, 2),
            "ok": diff <= tolerance,
        }

    return {
        "status": "ok" if max_diff <= tolerance else "fail",
        "max_diff": round(max_diff, 2),
        "tolerance": tolerance,
        "details": details,
    }


# ============================================================
# QUICK SELF-TEST
# ============================================================

if __name__ == "__main__":
    print("Yous AI — metrics.py")
    print(f"Threshold px: {SEUIL_PX}, Threshold rel: {SEUIL_REL}")
    print("Expected reference scores:")
    for mode, score in REFERENCE_SCORES.items():
        print(f"  {mode:30s} : {score}%")
    print(f"Tolerance: ±{REFERENCE_TOLERANCE} pt")