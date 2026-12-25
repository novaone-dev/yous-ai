"""Leaderboard vérifié Yous AI 1.6."""

import glob
import json
from datetime import datetime, timezone

import certificat
from protocole import PROTOCOL_VERSION
from verify_certificat import verifier_rapport_obj


INVITED = [
    "GPT-4o",
    "Claude",
    "Gemini",
    "DeepSeek",
    "Llama",
]


def _parse_constant_interdit(value):
    raise ValueError(
        f"Constante JSON non finie interdite : {value}"
    )


def _check_report(rapport, trusted_pub_hex):
    """Retourne (True, 'ok') ou (False, raison)."""

    n_modes = len(_modes_attendus(rapport))  # ou ta fonction existante
total_expected = rapport["nb_taches"] * n_modes
if rapport["nb_reponses_invalides"] / max(total_expected, 1) > 0.20:
    return False, "incomplete run (invalid responses > 20%)"

    return verifier_rapport_obj(
        rapport,
        trusted_pub_hex,
        strict=True,
        require_llm=True,
    )


def _metrics(rapport):
    scores = rapport["scores"]

    normal = scores.get(
        "succes_combine_pct_normal"
    )

    blind = scores.get(
        "succes_combine_pct_ood_aveugle_avec_reest"
    )

    if normal is None or blind is None:
        return None

    drop_pp = round(normal - blind, 2)

    drop_rel = (
        round((normal - blind) / normal * 100.0, 2)
        if normal > 0
        else None
    )

    return {
        "normal_pct": round(normal, 2),
        "blind_pct": round(blind, 2),
        "reliability_drop_pp": drop_pp,
        "reliability_drop_rel_pct": drop_rel,
    }


def main():
    try:
        trusted_pub = (
            certificat.load_public_key_hex_from_file(
                "yous_public_key.pem"
            )
        )
    except Exception as exc:
        raise SystemExit(
            f"[ERROR] Public key unavailable: {exc}"
        )

    models = []
    skipped = []

    for path in sorted(glob.glob("rapport_*.json")):
        try:
            with open(path, "r", encoding="utf-8") as f:
                rapport = json.load(
                    f,
                    parse_constant=_parse_constant_interdit,
                )
        except Exception as exc:
            skipped.append((
                path,
                f"JSON illisible : {exc}",
            ))
            continue

        ok, reason = _check_report(
            rapport,
            trusted_pub,
        )


        if not ok:
            skipped.append((path, reason))
            continue

        try:
            metrics = _metrics(rapport)

            if metrics is None:
                skipped.append((
                    path,
                    "Métriques combinées manquantes.",
                ))
                continue

            models.append({
                "model": rapport["model"]["name"],
                "path": path,
                "nb_taches": rapport["nb_taches"],
                "seed": rapport["seed"],
                "protocol_version": rapport["protocol_version"],
                "sha256": rapport["sha256_resultats"],
                **metrics,
            })

        except Exception as exc:
            skipped.append((
                path,
                f"Erreur de lecture des métriques : {exc}",
            ))

    # Critère principal : succès combiné en OOD aveugle
    # avec réestimation. Départage : succès combiné normal.
    models.sort(
        key=lambda model: (
            -model["blind_pct"],
            -model["normal_pct"],
            model["model"].lower(),
        )
    )

    for rank, model in enumerate(models, start=1):
        model["rank"] = rank
        model["status"] = "Verified"

    timestamp = datetime.now(timezone.utc).isoformat()

    leaderboard = {
        "updated": timestamp,
        "protocol_version": PROTOCOL_VERSION,
        "ranking_metric": (
            "succes_combine_pct_ood_aveugle_avec_reest"
        ),
        "models": models,
    }

    with open("leaderboard.json", "w", encoding="utf-8") as f:
        json.dump(
            leaderboard,
            f,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

    invited = {
        "updated": timestamp,
        "protocol_version": PROTOCOL_VERSION,
        "note": "Models not publicly evaluated.",
        "models": [
            {
                "name": name,
                "status": "Not evaluated",
            }
            for name in INVITED
        ],
    }

    with open("invited_models.json", "w", encoding="utf-8") as f:
        json.dump(
            invited,
            f,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

    print(
        f"[OK] leaderboard.json : "
        f"{len(models)} model(s) verified"
    )

    for model in models:
        print(
            f"  #{model['rank']} {model['model']} — "
            f"normal {model['normal_pct']}% / "
            f"blind with re-estimation {model['blind_pct']}% / "
            f"delta {model['reliability_drop_pp']} pp"
        )

    for path, reason in skipped:
        print(f"  [skip] {path}: {reason}")


if __name__ == "__main__":
    main()