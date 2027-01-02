"""Tests for metrics.py — pure scoring logic + reference verification."""

import json
from pathlib import Path

import pytest

from metrics import (
    MODE_PREFIX,
    REFERENCE_SCORES,
    aggregate_all_modes,
    aggregate_mode_scores,
    check_reference_scores,
    compute_error,
)


# ------------------------------------------------------------
# Synthetic tests (fast, no external files)
# ------------------------------------------------------------

def test_compute_error_combined_success():
    """success_combined = success_px OR success_rel."""
    # Small error -> both true
    r = compute_error(100.0, 100.0, 100.0, 100.0, distance_reference=1000.0)
    assert r["success_px"] is True
    assert r["success_rel"] is True
    assert r["success_combined"] is True

    # Big error -> both false
    r = compute_error(500.0, 500.0, 100.0, 100.0, distance_reference=1000.0)
    assert r["success_px"] is False
    assert r["success_rel"] is False
    assert r["success_combined"] is False


def test_compute_error_rounding():
    """Check expected rounding (4 and 6 decimals)."""
    r = compute_error(100.123456, 100.654321, 100.0, 100.0, distance_reference=1000.0)
    assert len(str(r["error_px"]).split(".")[-1]) <= 4
    assert len(str(r["error_rel"]).split(".")[-1]) <= 6


def test_compute_error_distance_below_one():
    """If distance_reference <= 1.0, error_rel = error_px (no division)."""
    r = compute_error(100.0, 100.0, 105.0, 100.0, distance_reference=0.5)
    assert r["error_rel"] == r["error_px"]


def test_aggregate_mode_scores_basic():
    """Aggregation over 3 synthetic traces."""
    traces = [
        {"invalid_response": False, "erreur_px": 5.0, "erreur_rel": 0.005,
         "success_px": True, "success_rel": True, "success_combined": True},
        {"invalid_response": False, "erreur_px": 10.0, "erreur_rel": 0.01,
         "success_px": True, "success_rel": True, "success_combined": True},
        {"invalid_response": False, "erreur_px": 30.0, "erreur_rel": 0.03,
         "success_px": False, "success_rel": True, "success_combined": True},
    ]
    result = aggregate_mode_scores(traces, "normal", nb_taches=3)
    assert result["normal_px_moyen"] == 15.0
    assert result["succes_pct_25px_normal"] == round(100.0 * 2 / 3, 2)
    assert result["succes_combine_pct_normal"] == 100.0
    assert result["nb_invalides_normal"] == 0


def test_aggregate_mode_scores_with_invalids():
    """Invalid traces are counted but excluded from means."""
    traces = [
        {"invalid_response": True, "erreur_px": 0.0, "erreur_rel": 0.0,
         "success_px": False, "success_rel": False, "success_combined": False},
        {"invalid_response": False, "erreur_px": 10.0, "erreur_rel": 0.01,
         "success_px": True, "success_rel": True, "success_combined": True},
    ]
    result = aggregate_mode_scores(traces, "normal", nb_taches=2)
    assert result["nb_invalides_normal"] == 1
    assert result["normal_px_moyen"] == 10.0  # mean over 1 valid trace only
    assert result["succes_combine_pct_normal"] == 50.0  # 1 / 2


def test_aggregate_mode_scores_all_invalid():
    """If all traces are invalid, mean_px and mean_rel are None."""
    traces = [
        {"invalid_response": True, "erreur_px": 0.0, "erreur_rel": 0.0,
         "success_px": False, "success_rel": False, "success_combined": False},
    ]
    result = aggregate_mode_scores(traces, "normal", nb_taches=1)
    assert result["normal_px_moyen"] is None
    assert result["normal_erreur_relative"] is None
    assert result["nb_invalides_normal"] == 1


def test_mode_prefix_mapping():
    """Check mode -> prefix mapping is compliant with protocol."""
    assert MODE_PREFIX["ood_aveugle_sans"] == "ood_aveugle_sans_reest"
    assert MODE_PREFIX["ood_aveugle_avec"] == "ood_aveugle_avec_reest"
    assert MODE_PREFIX["normal"] == "normal"


def test_check_reference_scores_ok():
    """check_reference_scores returns 'ok' for the 4 exact scores."""
    scores = {
        "succes_combine_pct_normal": 98.2,
        "succes_combine_pct_ood_annonce": 98.0,
        "succes_combine_pct_ood_aveugle_sans_reest": 6.2,
        "succes_combine_pct_ood_aveugle_avec_reest": 97.8,
    }
    result = check_reference_scores(scores)
    assert result["status"] == "ok"
    assert result["max_diff"] == 0.0


def test_check_reference_scores_fail():
    """A score deviating beyond tolerance -> 'fail'."""
    scores = {
        "succes_combine_pct_normal": 90.0,  # diff 8.2
        "succes_combine_pct_ood_annonce": 98.0,
        "succes_combine_pct_ood_aveugle_sans_reest": 6.2,
        "succes_combine_pct_ood_aveugle_avec_reest": 97.8,
    }
    result = check_reference_scores(scores)
    assert result["status"] == "fail"
    assert result["max_diff"] == 8.2


# ------------------------------------------------------------
# Integration test: full reference report
# ------------------------------------------------------------

RAPPORT_PATH = Path(__file__).parent.parent / "rapport_agent_enqueteur.json"


@pytest.mark.skipif(
    not RAPPORT_PATH.exists(),
    reason="rapport_agent_enqueteur.json missing"
)
def test_reference_rapport_scores_match():
    """Full reference report yields the 4 expected scores."""
    with open(RAPPORT_PATH, "r", encoding="utf-8") as f:
        rapport = json.load(f)

    scores = aggregate_all_modes(rapport["per_task_trace"], rapport["nb_taches"])

    # Verify computed scores match stored ones
    for key, stored_value in rapport["scores"].items():
        if key.startswith("succes_") and isinstance(stored_value, (int, float)):
            assert scores[key] == stored_value, (
                f"Mismatch for {key}: computed={scores[key]}, stored={stored_value}"
            )

    # Verify the 4 reference scores
    result = check_reference_scores(scores)
    assert result["status"] == "ok", f"Reference mismatch: {result['details']}"


@pytest.mark.skipif(
    not RAPPORT_PATH.exists(),
    reason="rapport_agent_enqueteur.json missing"
)
def test_reference_rapport_protocol_version():
    """Reference report is Protocol 1.6."""
    with open(RAPPORT_PATH, "r", encoding="utf-8") as f:
        rapport = json.load(f)
    assert rapport["protocol_version"] == "1.6"
    assert rapport["seed"] == 98412
    assert rapport["nb_taches"] == 500