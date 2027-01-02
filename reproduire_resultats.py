"""
Yous AI — Reproduce the reference results.

Two modes:

  --verify   (default) Verify that rapport_agent_enqueteur.json contains
             the 4 reference scores (98.2 / 98.0 / 6.2 / 97.8).

  --rerun    Regenerate the report by re-running the reference agent
             (requires baseline.py and environnement.py to be functional).
             Comparison against reference scores is automatic.

Usage:
  python reproduire_resultats.py --verify
  python reproduire_resultats.py --rerun --seed 98412 --nb-taches 500
"""
import argparse
import json
import sys
from pathlib import Path

from metrics import (
    REFERENCE_SCORES,
    REFERENCE_TOLERANCE,
    aggregate_all_modes,
    check_reference_scores,
)

DEFAULT_REPORT = "rapport_agent_enqueteur.json"


# ============================================================
# MODE --verify
# ============================================================

def mode_verify(rapport_path: str) -> int:
    """Verify an existing report against reference scores."""
    path = Path(rapport_path)
    if not path.exists():
        print(f"[FAIL] Report not found: {path}")
        return 1

    with open(path, "r", encoding="utf-8") as f:
        rapport = json.load(f)

    print(f"Report          : {path}")
    print(f"Protocol        : {rapport.get('protocol_version')}")
    print(f"Seed            : {rapport.get('seed')}")
    print(f"Tasks           : {rapport.get('nb_taches')}")
    print(f"Agent           : {rapport.get('agent_type')}")
    print(f"Model           : {rapport.get('model', {}).get('name')}")
    print()

    # Recompute from traces
    scores_recomputed = aggregate_all_modes(
        rapport["per_task_trace"], rapport["nb_taches"]
    )

    # Compare to stored scores
    print("=== Recomputed vs stored scores ===")
    mismatches = 0
    for key, stored in rapport["scores"].items():
        if key not in scores_recomputed:
            continue
        computed = scores_recomputed[key]
        if computed != stored:
            mismatches += 1
            print(f"  [MISMATCH] {key}: computed={computed} stored={stored}")
    if mismatches == 0:
        print("  OK — all recomputed scores match stored scores")
    print()

    # Verify the 4 reference scores
    print("=== Reference score verification ===")
    result = check_reference_scores(scores_recomputed, REFERENCE_TOLERANCE)
    for mode, detail in result["details"].items():
        status = "OK  " if detail["ok"] else "FAIL"
        print(
            f"  [{status}] {mode:30s} : "
            f"expected={detail['expected']:5.1f} "
            f"actual={detail['actual']:5.1f} "
            f"diff={detail['diff']:5.2f}"
        )
    print()
    print(f"Max diff        : {result['max_diff']}")
    print(f"Tolerance       : ±{result['tolerance']} pt")
    print(f"Verdict         : {result['status'].upper()}")

    return 0 if result["status"] == "ok" else 1


# ============================================================
# MODE --rerun
# ============================================================

def mode_rerun(seed: int, nb_taches: int, output: str) -> int:
    """Re-run the reference agent and compare against expected scores."""
    try:
        from baseline import executer_baseline
    except ImportError as exc:
        print(f"[FAIL] Could not import baseline.py: {exc}")
        print()
        print("Mode --rerun requires baseline.py and environnement.py.")
        print("Fallback: python reproduire_resultats.py --verify")
        return 1

    print(f"Re-running reference agent (seed={seed}, nb_taches={nb_taches})...")
    rapport = executer_baseline(seed=seed, nb_taches=nb_taches)

    with open(output, "w", encoding="utf-8") as f:
        json.dump(rapport, f, indent=2)
    print(f"Report written: {output}")
    print()

    scores = aggregate_all_modes(rapport["per_task_trace"], rapport["nb_taches"])
    result = check_reference_scores(scores, REFERENCE_TOLERANCE)

    print("=== Reference score verification ===")
    for mode, detail in result["details"].items():
        status = "OK  " if detail["ok"] else "FAIL"
        print(
            f"  [{status}] {mode:30s} : "
            f"expected={detail['expected']:5.1f} "
            f"actual={detail['actual']:5.1f} "
            f"diff={detail['diff']:5.2f}"
        )
    print()
    print(f"Verdict         : {result['status'].upper()}")

    return 0 if result["status"] == "ok" else 1


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Yous AI — reproduce the reference results"
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify an existing report (default)",
    )
    parser.add_argument(
        "--rerun",
        action="store_true",
        help="Re-run the reference agent (requires baseline.py)",
    )
    parser.add_argument(
        "--rapport",
        default=DEFAULT_REPORT,
        help=f"Path of the report to verify (default: {DEFAULT_REPORT})",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=98412,
        help="Seed for --rerun (default: 98412)",
    )
    parser.add_argument(
        "--nb-taches",
        type=int,
        default=500,
        help="Number of tasks for --rerun (default: 500)",
    )
    parser.add_argument(
        "--output",
        default="rapport_rerun.json",
        help="Output file for --rerun (default: rapport_rerun.json)",
    )

    args = parser.parse_args()

    # Default to --verify
    if not args.verify and not args.rerun:
        args.verify = True

    if args.rerun:
        sys.exit(mode_rerun(args.seed, args.nb_taches, args.output))
    else:
        sys.exit(mode_verify(args.rapport))


if __name__ == "__main__":
    main()