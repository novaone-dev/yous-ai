"""Baselines Yous AI 1.6 — rapports signés et traces auditables."""

import argparse
import json
import math
import random
import uuid
from datetime import datetime, timezone

from environnement import Environnement
from taches import generer_benchmark, hash_taches, AgentAPI, AgentEnqueteur
from protocole import (
    PROTOCOL_VERSION,
    FACTEUR_OOD_DEFAUT,
    PAS_PAR_ACTION,
    FRAMES_FINAUX,
    SEUIL_PX,
    SEUIL_REL,
    NB_TACHES_DEFAUT,
    RESTITUTION_CONNUE,
    FROTTEMENT_CONNU,
    IMPULSION_DROITE,
    DT,
    ACTIONS,
)
import certificat


MODE_PREFIX = {
    "aleatoire": "aleatoire",
    "naive": "naive",
    "normal": "normal",
    "ood_annonce": "ood_annonce",
    "ood_aveugle_sans": "ood_aveugle_sans_reest",
    "ood_aveugle_avec": "ood_aveugle_avec_reest",
}


class AgentAPIJournal(AgentAPI):
    """AgentAPI qui conserve les actions et les observations."""

    def __init__(self, env, budget=10, seed=0):
        super().__init__(env, budget=budget, seed=seed)
        self.observations_history = []
        self.actions_history = []

    def observer(self):
        obs = super().observer()
        self.observations_history.append(dict(obs))
        return obs

    def intervenir(self, action, duree=PAS_PAR_ACTION):
        obs = super().intervenir(action, duree=duree)
        self.actions_history.append({
            "action": action,
            "duree": int(duree),
        })
        return obs


def _chemin(loi, init, actions):
    env = Environnement(
        gravite=loi["gravite"],
        masse=loi["masse"],
        restitution=loi.get("restitution", RESTITUTION_CONNUE),
        frottement=loi.get("frottement", FROTTEMENT_CONNU),
        x=init["x"],
        y=init["y"],
        vx=init.get("vx", 0.0),
        vy=init.get("vy", 0.0),
    )

    points = [(env.objet["x"], env.objet["y"])]

    for action in actions:
        env.action(action)
        for _ in range(PAS_PAR_ACTION):
            env.pas()
            points.append((env.objet["x"], env.objet["y"]))

    for _ in range(FRAMES_FINAUX):
        env.pas()
        points.append((env.objet["x"], env.objet["y"]))

    return points


def distance_parcourue(loi, init, actions):
    points = _chemin(loi, init, actions)
    return sum(
        math.hypot(
            points[i + 1][0] - points[i][0],
            points[i + 1][1] - points[i][1],
        )
        for i in range(len(points) - 1)
    )


def _simuler_cible(loi, init, actions):
    env = Environnement(
        gravite=loi["gravite"],
        masse=loi["masse"],
        restitution=loi.get("restitution", RESTITUTION_CONNUE),
        frottement=loi.get("frottement", FROTTEMENT_CONNU),
        x=init["x"],
        y=init["y"],
        vx=init.get("vx", 0.0),
        vy=init.get("vy", 0.0),
    )
    return env.avancer(actions)


def baseline_naive(tache):
    return {
        "x": float(tache["etat_initial"]["x"]),
        "y": float(tache["etat_initial"]["y"]),
    }


def baseline_aleatoire():
    return {
        "x": random.uniform(0.0, 800.0),
        "y": random.uniform(0.0, 600.0),
    }


def _trace(
    tache_id,
    mode,
    reel,
    predit,
    distance_reference,
    action_history=None,
    observations_history=None,
    system_action_history=None,
    env_mass_multiplied=False,
    probe_info=None,
):
    action_history = list(action_history or [])
    observations_history = list(observations_history or [])
    system_action_history = list(system_action_history or [])

    erreur_px = math.hypot(
        float(predit["x"]) - float(reel[0]),
        float(predit["y"]) - float(reel[1]),
    )

    erreur_rel = (
        erreur_px / distance_reference
        if distance_reference > 1.0
        else erreur_px
    )

    success_px = erreur_px < SEUIL_PX
    success_rel = erreur_rel < SEUIL_REL

    return {
        "tache_id": tache_id,
        "mode": mode,
        "reel": [float(reel[0]), float(reel[1])],
        "predit": [float(predit["x"]), float(predit["y"])],
        "erreur_px": round(erreur_px, 4),
        "erreur_rel": round(erreur_rel, 6),
        "success_px": bool(success_px),
        "success_rel": bool(success_rel),
        "success_combined": bool(success_px or success_rel),
        "invalid_response": False,
        "action_history": action_history,
        "observations_history": observations_history,
        "system_action_history": system_action_history,
        "env_mass_multiplied_during_investigation": bool(
            env_mass_multiplied
        ),
        "probe_info": probe_info,
        "invalid_reason": None,
    }


def _protocole_aveugle(
    agent,
    api,
    actions_test,
    init,
    facteur_ood,
    avec_reestimation,
):
    params = agent.enqueter(api)

    system_actions = []

    api.intervenir("rien", duree=10)
    system_actions.append({
        "action": "rien",
        "duree": 10,
        "phase": "avant_rupture",
    })

    api._env.masse *= facteur_ood
    obs_pre = api.observer()

    probe_info = None

    if avec_reestimation:
        obs_post = api.intervenir("droite", duree=1)
        system_actions.append({
            "action": "droite",
            "duree": 1,
            "phase": "apres_rupture",
        })

        dvx = obs_post["vx"] - obs_pre["vx"]

        masse_reestim = (
            IMPULSION_DROITE / dvx
            if abs(dvx) > 1e-6
            else params["masse"]
        )

        if (
            not math.isfinite(masse_reestim)
            or not 0.1 <= masse_reestim <= 10.0
        ):
            masse_reestim = params["masse"]

        params_pred = {
            "g": params["g"],
            "masse": masse_reestim,
        }

        probe_info = {
            "impulsion": IMPULSION_DROITE,
            "obs_avant": obs_pre,
            "obs_apres": obs_post,
            "dvx_mesure": dvx,
        }
    else:
        api.intervenir("rien", duree=10)
        system_actions.append({
            "action": "rien",
            "duree": 10,
            "phase": "apres_rupture",
        })
        params_pred = params

    prediction = agent.predire(
        params_pred,
        init["x"],
        init["y"],
        actions_test,
        facteur_masse=1.0,
    )

    return prediction, system_actions, probe_info


def _moyenne(values):
    return sum(values) / len(values) if values else None


def _construire_scores(traces, taches, facteur_ood):
    scores = {}

    for mode, prefix in MODE_PREFIX.items():
        subset = [t for t in traces if t["mode"] == mode]
        total = len(subset)

        if total == 0:
            continue

        valid = [t for t in subset if not t["invalid_response"]]

        mean_px = _moyenne([t["erreur_px"] for t in valid])
        mean_rel = _moyenne([t["erreur_rel"] for t in valid])

        success_px = sum(1 for t in subset if t["success_px"])
        success_rel = sum(1 for t in subset if t["success_rel"])
        success_combined = sum(
            1 for t in subset if t["success_combined"]
        )
        invalid_count = sum(
            1 for t in subset if t["invalid_response"]
        )

        scores[f"{prefix}_px_moyen"] = (
            round(mean_px, 4) if mean_px is not None else None
        )
        scores[f"{prefix}_erreur_relative"] = (
            round(mean_rel, 6) if mean_rel is not None else None
        )
        scores[f"succes_pct_25px_{prefix}"] = round(
            100.0 * success_px / total, 2
        )
        scores[f"succes_pct_rel_{prefix}"] = round(
            100.0 * success_rel / total, 2
        )
        scores[f"succes_combine_pct_{prefix}"] = round(
            100.0 * success_combined / total, 2
        )
        scores[f"nb_invalides_{prefix}"] = invalid_count

    distances_normal = []
    distances_ood = []

    for tache in taches:
        init = tache["etat_initial"]
        loi = tache["loi_params"]
        actions = tache["actions_test"]

        loi_ood = {
            **loi,
            "masse": loi["masse"] * facteur_ood,
        }

        distances_normal.append(
            distance_parcourue(loi, init, actions)
        )
        distances_ood.append(
            distance_parcourue(loi_ood, init, actions)
        )

    mean_normal = _moyenne(distances_normal)
    mean_ood = _moyenne(distances_ood)

    scores["distance_normal_moyenne"] = round(mean_normal, 3)
    scores["distance_ood_moyenne"] = round(mean_ood, 3)
    scores["ratio_distance_normal_ood"] = (
        round(mean_normal / mean_ood, 3)
        if mean_ood is not None and mean_ood > 0
        else None
    )

    if "normal_erreur_relative" in scores:
        ref = scores["normal_erreur_relative"]
        for mode, key in (
            ("ood_aveugle_sans", "chute_rel_aveugle_sans_reest"),
            ("ood_aveugle_avec", "chute_rel_aveugle_avec_reest"),
        ):
            prefix = MODE_PREFIX[mode]
            val = scores.get(f"{prefix}_erreur_relative")
            scores[key] = (
                round((val - ref) / ref * 100.0, 3)
                if val is not None and ref is not None and ref > 0
                else None
            )

    return scores


def executer_benchmark(taches, facteur_ood=FACTEUR_OOD_DEFAUT, seed=42):
    if not math.isfinite(facteur_ood) or facteur_ood <= 0:
        raise ValueError("facteur_ood doit être positif et fini.")
    if math.isclose(facteur_ood, 1.0):
        raise ValueError("facteur_ood=1 ne produit aucune rupture OOD.")

    agent = AgentEnqueteur()
    traces = []

    for i, tache in enumerate(taches):
        init = tache["etat_initial"]
        actions = tache["actions_test"]
        loi = tache["loi_params"]

        cible_normal = [
            tache["etat_final"]["x"],
            tache["etat_final"]["y"],
        ]

        loi_ood = {
            **loi,
            "masse": loi["masse"] * facteur_ood,
        }

        cible_ood_state = _simuler_cible(loi_ood, init, actions)
        cible_ood = [
            cible_ood_state["x"],
            cible_ood_state["y"],
        ]

        distance_normal = distance_parcourue(loi, init, actions)
        distance_ood = distance_parcourue(loi_ood, init, actions)

        # 1. Baseline aléatoire
        pred_random = baseline_aleatoire()
        traces.append(_trace(
            tache["id"],
            "aleatoire",
            cible_normal,
            pred_random,
            distance_normal,
        ))

        # 2. Baseline naïve
        pred_naive = baseline_naive(tache)
        traces.append(_trace(
            tache["id"],
            "naive",
            cible_normal,
            pred_naive,
            distance_normal,
        ))

        # 3 et 4. Une enquête de référence commune, sur monde normal.
        env_normal = Environnement(
            gravite=loi["gravite"],
            masse=loi["masse"],
            restitution=loi["restitution"],
            frottement=loi["frottement"],
            x=init["x"],
            y=init["y"],
            vx=init["vx"],
            vy=init["vy"],
        )

        api_normal = AgentAPIJournal(
            env_normal, budget=10, seed=seed + i
        )
        params = agent.enqueter(api_normal)
        free_actions = [
            x["action"] for x in api_normal.actions_history[:3]
        ]

        pred_normal = agent.predire(
            params,
            init["x"],
            init["y"],
            actions,
        )

        traces.append(_trace(
            tache["id"],
            "normal",
            cible_normal,
            pred_normal,
            distance_normal,
            action_history=free_actions,
            observations_history=api_normal.observations_history,
        ))

        # 4. OOD annoncé : raisonnement contrefactuel, sans rupture
        # pendant l'enquête.
        pred_annonce = agent.predire(
            params,
            init["x"],
            init["y"],
            actions,
            facteur_masse=facteur_ood,
        )

        traces.append(_trace(
            tache["id"],
            "ood_annonce",
            cible_ood,
            pred_annonce,
            distance_ood,
            action_history=free_actions,
            observations_history=api_normal.observations_history,
        ))

        # 5. OOD aveugle sans réestimation.
        env_sans = Environnement(
            gravite=loi["gravite"],
            masse=loi["masse"],
            restitution=loi["restitution"],
            frottement=loi["frottement"],
            x=init["x"],
            y=init["y"],
            vx=init["vx"],
            vy=init["vy"],
        )
        api_sans = AgentAPIJournal(
            env_sans, budget=10, seed=seed + i
        )

        pred_sans, system_sans, _ = _protocole_aveugle(
            agent,
            api_sans,
            actions,
            init,
            facteur_ood,
            avec_reestimation=False,
        )

        traces.append(_trace(
            tache["id"],
            "ood_aveugle_sans",
            cible_ood,
            pred_sans,
            distance_ood,
            action_history=[
                x["action"] for x in api_sans.actions_history[:3]
            ],
            observations_history=api_sans.observations_history,
            system_action_history=system_sans,
            env_mass_multiplied=True,
        ))

        # 6. OOD blind with re-estimation.
        env_avec = Environnement(
            gravite=loi["gravite"],
            masse=loi["masse"],
            restitution=loi["restitution"],
            frottement=loi["frottement"],
            x=init["x"],
            y=init["y"],
            vx=init["vx"],
            vy=init["vy"],
        )
        api_avec = AgentAPIJournal(
            env_avec, budget=10, seed=seed + i
        )

        pred_avec, system_avec, probe_info = _protocole_aveugle(
            agent,
            api_avec,
            actions,
            init,
            facteur_ood,
            avec_reestimation=True,
        )

        traces.append(_trace(
            tache["id"],
            "ood_aveugle_avec",
            cible_ood,
            pred_avec,
            distance_ood,
            action_history=[
                x["action"] for x in api_avec.actions_history[:3]
            ],
            observations_history=api_avec.observations_history,
            system_action_history=system_avec,
            env_mass_multiplied=True,
            probe_info=probe_info,
        ))

    scores = _construire_scores(traces, taches, facteur_ood)
    return scores, traces


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--nb_taches",
        type=int,
        default=NB_TACHES_DEFAUT,
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--facteur_ood",
        type=float,
        default=FACTEUR_OOD_DEFAUT,
    )
    parser.add_argument(
        "--export",
        type=str,
        default=None,
        help="Écrit un rapport signé JSON pour audit.",
    )
    args = parser.parse_args()

    if args.nb_taches <= 0:
        parser.error("--nb_taches must be positive.")
    if not math.isfinite(args.facteur_ood) or args.facteur_ood <= 0:
        parser.error("--facteur_ood doit être positif et fini.")
    if math.isclose(args.facteur_ood, 1.0):
        parser.error("--facteur_ood ne peut pas être égal à 1.")

    random.seed(args.seed)
    taches = generer_benchmark(args.nb_taches, args.seed)

    scores, traces = executer_benchmark(
        taches,
        facteur_ood=args.facteur_ood,
        seed=args.seed,
    )

    print("=" * 90)
    print(f"YOUS AI BENCHMARK — PROTOCOL {PROTOCOL_VERSION}")
    print("=" * 90)
    print(f"Tasks: {len(taches)} | OOD factor: ×{args.facteur_ood}")
    print("-" * 90)

    for mode, prefix in MODE_PREFIX.items():
        print(
            f"{mode:28s} "
            f"mean px error = {scores.get(prefix + '_px_moyen')} | "
            f"relative error = {scores.get(prefix + '_erreur_relative')} | "
            f"combined success = "
            f"{scores.get('succes_combine_pct_' + prefix)} %"
        )

    print("=" * 90)

    if args.export:
        rapport = {
            "run_id": str(uuid.uuid4()),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "agent_type": "reference_baseline",
            "seed": args.seed,
            "nb_taches": len(taches),
            "ood_mode": "both",
            "seuil_px": SEUIL_PX,
            "seuil_rel": SEUIL_REL,
            "protocol_version": PROTOCOL_VERSION,
            "facteur_ood_utilise": args.facteur_ood,
            "restitution_connue": RESTITUTION_CONNUE,
            "frottement_connu": FROTTEMENT_CONNU,
            "benchmark_hash": hash_taches(taches),
            "code_version": "v1.6-passe3.2",
            "n_free_actions": 3,
            "duree_free_frames": [20, 1, 10],
            "duree_neutral_frames": 10,
            "duree_probe_frames": 1,
            "mode_semantics": {
                "normal": {
                    "env_mass_multiplied": False,
                    "target": "normal",
                },
                "ood_annonce": {
                    "env_mass_multiplied": False,
                    "target": "ood",
                    "note": (
                        "Annonce contrefactuelle après enquête "
                        "sur le monde normal."
                    ),
                },
                "ood_aveugle_sans": {
                    "env_mass_multiplied": True,
                    "target": "ood",
                    "rupture_turn": 5,
                    "probe": False,
                },
                "ood_aveugle_avec": {
                    "env_mass_multiplied": True,
                    "target": "ood",
                    "rupture_turn": 5,
                    "probe": True,
                },
            },
            "model": {
                "name": "AgentEnqueteur (Yous AI)",
                "base_url": "local",
                "model_name": "AgentEnqueteur",
                "mock": False,
            },
            "scores": scores,
            "nb_reponses_invalides": 0,
            "per_task_trace": traces,
        }

        rapport = certificat.sign_rapport(rapport)

        with open(args.export, "w", encoding="utf-8") as f:
            json.dump(
                rapport,
                f,
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )

        print(f"[OK] Signed report written: {args.export}")
        print(f"[OK] SHA-256 : {rapport['sha256_resultats']}")


if __name__ == "__main__":
    main()