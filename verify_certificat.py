"""Vérification stricte des rapports signés Yous AI 1.6."""

import argparse
import json
import math
import sys

import certificat
from environnement import Environnement
from taches import generer_benchmark, hash_taches
from protocole import (
    PROTOCOL_VERSION,
    NB_TACHES_MIN_PUBLIABLES,
    SEUIL_PX,
    SEUIL_REL,
    RESTITUTION_CONNUE,
    FACTEUR_OOD_DEFAUT,
    FROTTEMENT_CONNU,
    PAS_PAR_ACTION,
    FRAMES_FINAUX,
    IMPULSION_DROITE,
)

REQUIRED = [
    "agent_type",
    "protocol_version",
    "seed",
    "nb_taches",
    "model",
    "scores",
    "benchmark_hash",
    "sha256_resultats",
    "certificat",
    "facteur_ood_utilise",
    "ood_mode",
    "per_task_trace",
    "nb_reponses_invalides",
    "code_version",
    "seuil_px",
    "seuil_rel",
    "restitution_connue",
    "frottement_connu",
    "mode_semantics",
]

MODE_PREFIX = {
    "aleatoire": "aleatoire",
    "naive": "naive",
    "normal": "normal",
    "ood_annonce": "ood_annonce",
    "ood_aveugle_sans": "ood_aveugle_sans_reest",
    "ood_aveugle_avec": "ood_aveugle_avec_reest",
}

OOD_MODES_VALIDES = {
    "annonce",
    "aveugle",
    "aveugle_sans",
    "aveugle_avec",
    "both",
}

ACTIONS_SYSTEME_ATTENDUES = {
    "ood_aveugle_sans": [
        ("rien", 10, "avant_rupture"),
        ("rien", 10, "apres_rupture"),
    ],
    "ood_aveugle_avec": [
        ("rien", 10, "avant_rupture"),
        ("droite", 1, "apres_rupture"),
    ],
}


class VerificationError(Exception):
    """Erreur contrôlée de validation d'un rapport."""


def _fail(message):
    raise VerificationError(message)


def _nombre_fini(value):
    return type(value) in (int, float) and math.isfinite(float(value))


def _entier_strict(value):
    return type(value) is int


def _proche(a, b, tolerance):
    return abs(float(a) - float(b)) <= tolerance


def _parse_constant_interdit(value):
    raise ValueError(f"Constante JSON non finie interdite : {value}")


def _verifier_json_fini(value, chemin="root"):
    if value is None or isinstance(value, bool):
        return
    if type(value) in (int, float):
        if not math.isfinite(float(value)):
            _fail(f"Non-finite value in {chemin}.")
        return
    if isinstance(value, str):
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _verifier_json_fini(item, f"{chemin}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                _fail(f"Non-string key in {chemin}.")
            _verifier_json_fini(item, f"{chemin}.{key}")
        return
    _fail(f"Non-JSON type in {chemin}: {type(value).__name__}")


def _modes_attendus(rapport):
    agent_type = rapport["agent_type"]
    if agent_type == "reference_baseline":
        if rapport["ood_mode"] != "both":
            _fail("Le baseline doit utiliser ood_mode='both'.")
        return [
            "aleatoire",
            "naive",
            "normal",
            "ood_annonce",
            "ood_aveugle_sans",
            "ood_aveugle_avec",
        ]
    if agent_type != "llm":
        _fail(f"agent_type inconnu : {agent_type}")

    ood_mode = rapport["ood_mode"]
    if ood_mode not in OOD_MODES_VALIDES:
        _fail(f"ood_mode invalide : {ood_mode}")

    modes = ["normal"]
    if ood_mode in ("annonce", "both"):
        modes.append("ood_annonce")
    if ood_mode in ("aveugle", "aveugle_sans", "both"):
        modes.append("ood_aveugle_sans")
    if ood_mode in ("aveugle", "aveugle_avec", "both"):
        modes.append("ood_aveugle_avec")
    return modes


def _distance_trajectoire(loi, init, actions):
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
    return sum(
        math.hypot(
            points[i + 1][0] - points[i][0],
            points[i + 1][1] - points[i][1],
        )
        for i in range(len(points) - 1)
    )


def _cible_et_distance(tache, mode, facteur_ood):
    init = tache["etat_initial"]
    loi = tache["loi_params"]
    actions = tache["actions_test"]

    if mode in ("aleatoire", "naive", "normal"):
        cible = [
            float(tache["etat_final"]["x"]),
            float(tache["etat_final"]["y"]),
        ]
        distance = _distance_trajectoire(loi, init, actions)
        return cible, distance

    loi_ood = {**loi, "masse": loi["masse"] * facteur_ood}
    env_ood = Environnement(
        gravite=loi_ood["gravite"],
        masse=loi_ood["masse"],
        restitution=loi_ood.get("restitution", RESTITUTION_CONNUE),
        frottement=loi_ood.get("frottement", FROTTEMENT_CONNU),
        x=init["x"],
        y=init["y"],
        vx=init.get("vx", 0.0),
        vy=init.get("vy", 0.0),
    )
    etat_ood = env_ood.avancer(actions)
    distance_ood = _distance_trajectoire(loi_ood, init, actions)
    cible = [float(etat_ood["x"]), float(etat_ood["y"])]
    return cible, distance_ood


def _verifier_observations(trace, mode):
    observations = trace.get("observations_history")
    if not isinstance(observations, list):
        _fail(
            f"observations_history invalide "
            f"({trace.get('tache_id')}/{mode})."
        )
    if mode not in ("aleatoire", "naive") and not observations:
        _fail(
            f"Historique d'observations vide "
            f"({trace.get('tache_id')}/{mode})."
        )
    for index, observation in enumerate(observations):
        if not isinstance(observation, dict):
            _fail("Observation non-dict.")
        for champ in ("x", "y", "vx", "vy"):
            if champ not in observation:
                _fail(
                    f"Champ {champ} absent d'une observation "
                    f"({trace.get('tache_id')})."
                )
            if not _nombre_fini(observation[champ]):
                _fail(
                    f"Observation non finie "
                    f"({trace.get('tache_id')}/{index}/{champ})."
                )


def _verifier_actions_libres(trace, mode, invalide):
    actions = trace.get("action_history")
    if not isinstance(actions, list):
        _fail(
            f"action_history invalide "
            f"({trace.get('tache_id')}/{mode})."
        )
    autorisees = {"rien", "gauche", "droite", "saut"}
    for action in actions:
        if not isinstance(action, str) or action not in autorisees:
            _fail(f"Action libre inconnue ({trace.get('tache_id')}).")
    if mode in ("aleatoire", "naive"):
        if actions:
            _fail(f"Action libre inattendue pour {mode}.")
        return
    if len(actions) > 3:
        _fail("Plus de trois actions libres dans une trace.")
    if not invalide and len(actions) != 3:
        _fail(
            f"Une enquête valide doit avoir trois actions "
            f"({trace.get('tache_id')}/{mode})."
        )


def _verifier_system_actions(trace, mode, invalide):
    actions = trace.get("system_action_history")
    if not isinstance(actions, list):
        _fail(
            f"system_action_history invalide "
            f"({trace.get('tache_id')}/{mode})."
        )
    if mode in ("normal", "ood_annonce", "aleatoire", "naive"):
        if actions:
            _fail(f"Action système inattendue pour {mode}.")
        return
    attendues = ACTIONS_SYSTEME_ATTENDUES[mode]
    if not invalide and len(actions) != len(attendues):
        _fail(
            f"Nombre d'actions système incorrect "
            f"({trace.get('tache_id')}/{mode})."
        )
    if len(actions) > len(attendues):
        _fail("Trop d'actions système.")
    for index, action in enumerate(actions):
        if not isinstance(action, dict):
            _fail("Action système non-dict.")
        attendu = attendues[index]
        if action.get("action") != attendu[0]:
            _fail("Nom d'action système incorrect.")
        if not _entier_strict(action.get("duree")):
            _fail("Durée d'action système invalide.")
        if action["duree"] != attendu[1]:
            _fail("Durée d'action système incorrecte.")
        if action.get("phase") != attendu[2]:
            _fail("Phase d'action système incorrecte.")


def _verifier_sonde(trace, mode, invalide):
    probe = trace.get("probe_info")
    if mode != "ood_aveugle_avec":
        if probe is not None:
            _fail(f"Sonde inattendue pour {mode} ({trace.get('tache_id')}).")
        return
    if invalide and probe is None:
        return
    if not isinstance(probe, dict):
        _fail(f"Informations de sonde absentes ({trace.get('tache_id')}).")
    if not _nombre_fini(probe.get("impulsion")):
        _fail("Impulsion de sonde invalide.")
    if not _proche(probe["impulsion"], IMPULSION_DROITE, 1e-12):
        _fail("Impulsion de sonde incorrecte.")
    avant = probe.get("obs_avant")
    apres = probe.get("obs_apres")
    if not isinstance(avant, dict) or not isinstance(apres, dict):
        _fail("Observations de sonde invalides.")
    if not _nombre_fini(avant.get("vx")):
        _fail("Vitesse avant sonde invalide.")
    if not _nombre_fini(apres.get("vx")):
        _fail("Vitesse après sonde invalide.")
    dvx = probe.get("dvx_mesure")
    if not _nombre_fini(dvx):
        _fail("dvx_mesure invalide.")
    dvx_recalcule = apres["vx"] - avant["vx"]
    if not _proche(dvx, dvx_recalcule, 1e-9):
        _fail("dvx_mesure incohérent avec les observations.")


def _verifier_flag_mass(trace, mode, invalide):
    flag = trace.get("env_mass_multiplied_during_investigation")
    if type(flag) is not bool:
        _fail(
            "env_mass_multiplied_during_investigation "
            "doit être un booléen strict."
        )
    if mode in ("aleatoire", "naive", "normal", "ood_annonce"):
        if flag:
            _fail(f"Bascule de masse interdite pour {mode}.")
        return
    if not invalide and not flag:
        _fail(f"Bascule OOD absente pour {mode}.")
    if invalide and not flag:
        if trace.get("system_action_history"):
            _fail(
                "Trace invalide sans bascule de masse mais "
                "avec action système post-rupture."
            )


def _verifier_trace_individuelle(trace, mode, tache, facteur_ood, seuil_rel):
    task_id = tache["id"]
    invalide = trace.get("invalid_response")
    if type(invalide) is not bool:
        _fail(f"invalid_response doit être booléen ({task_id}/{mode}).")

    cible, distance_reference = _cible_et_distance(tache, mode, facteur_ood)
    reel = trace.get("reel")
    if (
        not isinstance(reel, list)
        or len(reel) != 2
        or not all(_nombre_fini(v) for v in reel)
    ):
        _fail(f"Coordonnées réelles invalides ({task_id}/{mode}).")
    if not _proche(reel[0], cible[0], 1e-6):
        _fail(f"Coordonnée réelle x falsifiée ({task_id}/{mode}).")
    if not _proche(reel[1], cible[1], 1e-6):
        _fail(f"Coordonnée réelle y falsifiée ({task_id}/{mode}).")

    _verifier_actions_libres(trace, mode, invalide)
    _verifier_observations(trace, mode)
    _verifier_system_actions(trace, mode, invalide)
    _verifier_flag_mass(trace, mode, invalide)
    _verifier_sonde(trace, mode, invalide)

    if invalide:
        if trace.get("predit") is not None:
            _fail(f"Prédiction présente dans une trace invalide ({task_id}/{mode}).")
        if trace.get("erreur_px") is not None:
            _fail(f"erreur_px présente dans une trace invalide ({task_id}/{mode}).")
        if trace.get("erreur_rel") is not None:
            _fail(f"erreur_rel présente dans une trace invalide ({task_id}/{mode}).")
        for field in ("success_px", "success_rel", "success_combined"):
            if trace.get(field) is not False:
                _fail(
                    f"{field} doit être False pour une trace invalide "
                    f"({task_id}/{mode})."
                )
        reason = trace.get("invalid_reason")
        if not isinstance(reason, str) or not reason:
            _fail(f"invalid_reason manquant ({task_id}/{mode}).")
        return {
            "invalid": True,
            "error_px": None,
            "error_rel": None,
            "success_px": False,
            "success_rel": False,
            "success_combined": False,
        }

    if trace.get("invalid_reason") is not None:
        _fail(f"invalid_reason doit être None pour une trace valide ({task_id}/{mode}).")

    prediction = trace.get("predit")
    if (
        not isinstance(prediction, list)
        or len(prediction) != 2
        or not all(_nombre_fini(v) for v in prediction)
    ):
        _fail(f"Prédiction absente ou non finie ({task_id}/{mode}).")

    error_px = math.hypot(
        float(prediction[0]) - cible[0],
        float(prediction[1]) - cible[1],
    )
    error_rel = (
        error_px / distance_reference
        if distance_reference > 1.0
        else error_px
    )

    declared_px = trace.get("erreur_px")
    declared_rel = trace.get("erreur_rel")
    if not _nombre_fini(declared_px):
        _fail(f"erreur_px invalide ({task_id}/{mode}).")
    if not _nombre_fini(declared_rel):
        _fail(f"erreur_rel invalide ({task_id}/{mode}).")

    if not _proche(declared_px, round(error_px, 4), 0.000051):
        _fail(f"erreur_px incompatible avec les coordonnées ({task_id}/{mode}).")
    if not _proche(declared_rel, round(error_rel, 6), 0.00000051):
        _fail(f"erreur_rel incompatible avec les coordonnées ({task_id}/{mode}).")

    success_px = error_px < SEUIL_PX
    success_rel = error_rel < seuil_rel
    success_combined = success_px or success_rel

    for field, expected in (
        ("success_px", success_px),
        ("success_rel", success_rel),
        ("success_combined", success_combined),
    ):
        actual = trace.get(field)
        if type(actual) is not bool:
            _fail(f"{field} doit être un booléen strict ({task_id}/{mode}).")
        if actual is not expected:
            _fail(f"{field} incohérent ({task_id}/{mode}).")

    return {
        "invalid": False,
        "error_px": float(declared_px),
        "error_rel": float(declared_rel),
        "success_px": success_px,
        "success_rel": success_rel,
        "success_combined": success_combined,
    }


def _verifier_scores_mode(mode, results, scores, nb_taches):
    prefix = MODE_PREFIX[mode]
    valid_px = [r["error_px"] for r in results if not r["invalid"]]
    valid_rel = [r["error_rel"] for r in results if not r["invalid"]]
    invalid_count = sum(1 for r in results if r["invalid"])

    mean_px = round(sum(valid_px) / len(valid_px), 4) if valid_px else None
    mean_rel = round(sum(valid_rel) / len(valid_rel), 6) if valid_rel else None

    for key, expected, tolerance in (
        (f"{prefix}_px_moyen", mean_px, 0.000051),
        (f"{prefix}_erreur_relative", mean_rel, 0.00000051),
    ):
        if key not in scores:
            _fail(f"Metric missing: {key}")
        actual = scores[key]
        if expected is None:
            if actual is not None:
                _fail(f"{key} doit être None sans prédiction valide.")
        else:
            if not _nombre_fini(actual):
                _fail(f"{key} doit être numérique et fini.")
            if not _proche(actual, expected, tolerance):
                _fail(f"{key} incohérent.")

    count_px = sum(1 for r in results if r["success_px"])
    count_rel = sum(1 for r in results if r["success_rel"])
    count_combined = sum(1 for r in results if r["success_combined"])

    for key, count in (
        (f"succes_pct_25px_{prefix}", count_px),
        (f"succes_pct_rel_{prefix}", count_rel),
        (f"succes_combine_pct_{prefix}", count_combined),
    ):
        if key not in scores:
            _fail(f"Required metric missing: {key}")
        expected = round(100.0 * count / nb_taches, 2)
        actual = scores[key]
        if not _nombre_fini(actual):
            _fail(f"{key} doit être numérique et fini.")
        if not _proche(actual, expected, 0.0051):
            _fail(f"{key} incohérent.")

    key_invalid = f"nb_invalides_{prefix}"
    if key_invalid not in scores:
        _fail(f"Counter missing: {key_invalid}")
    if not _entier_strict(scores[key_invalid]):
        _fail(f"{key_invalid} doit être un entier strict.")
    if scores[key_invalid] != invalid_count:
        _fail(f"{key_invalid} incohérent.")


def _verifier_distances_moyennes(scores, taches, facteur_ood):
    distances_normal = []
    distances_ood = []
    for tache in taches:
        init = tache["etat_initial"]
        loi = tache["loi_params"]
        actions = tache["actions_test"]
        distances_normal.append(_distance_trajectoire(loi, init, actions))
        loi_ood = {**loi, "masse": loi["masse"] * facteur_ood}
        distances_ood.append(_distance_trajectoire(loi_ood, init, actions))

    expected_normal = round(sum(distances_normal) / len(distances_normal), 3)
    expected_ood = round(sum(distances_ood) / len(distances_ood), 3)

    for key, expected in (
        ("distance_normal_moyenne", expected_normal),
        ("distance_ood_moyenne", expected_ood),
    ):
        if key not in scores:
            _fail(f"Metric missing: {key}")
        if not _nombre_fini(scores[key]):
            _fail(f"{key} invalide.")
        if not _proche(scores[key], expected, 0.00051):
            _fail(f"{key} incohérente.")


def _verifier_semantics(rapport):
    semantics = rapport["mode_semantics"]
    if not isinstance(semantics, dict):
        _fail("mode_semantics doit être un dictionnaire.")
    attendus = {
        "normal": {"env_mass_multiplied": False, "target": "normal"},
        "ood_annonce": {"env_mass_multiplied": False, "target": "ood"},
        "ood_aveugle_sans": {"env_mass_multiplied": True, "target": "ood"},
        "ood_aveugle_avec": {"env_mass_multiplied": True, "target": "ood"},
    }
    for mode, champs in attendus.items():
        if mode not in semantics:
            _fail(f"mode_semantics.{mode} absent.")
        entry = semantics[mode]
        if not isinstance(entry, dict):
            _fail(f"mode_semantics.{mode} invalide.")
        for key, value in champs.items():
            if entry.get(key) != value:
                _fail(f"mode_semantics.{mode}.{key} incohérent.")


def _verifier_signature(rapport, trusted_pub_hex):
    payload = certificat._report_payload(rapport)
    recalculated = certificat.sha256_hex(payload)
    if recalculated != rapport["sha256_resultats"]:
        _fail("SHA-256 of the complete report is invalid.")
    cert = rapport["certificat"]
    if not isinstance(cert, dict):
        _fail("certificat is invalid.")
    if cert.get("algorithm") != "Ed25519":
        _fail("Algorithme de signature inconnu ou invalide.")
    if cert.get("payload_hash") != recalculated:
        _fail("payload_hash incohérent.")
    if cert.get("public_key_hex") != trusted_pub_hex:
        _fail("Clé publique du rapport différente de la clé de confiance.")
    signature = cert.get("signature_ed25519")
    if not isinstance(signature, str) or not signature:
        _fail("Ed25519 signature missing.")
    if not certificat.verify_signature(recalculated, signature, trusted_pub_hex):
        _fail("Ed25519 signature is invalid.")


def _verifier_traces_et_scores(rapport, taches):
    traces = rapport["per_task_trace"]
    scores = rapport["scores"]
    nb_taches = rapport["nb_taches"]
    seuil_rel = rapport["seuil_rel"]
    facteur_ood = rapport["facteur_ood_utilise"]

    modes = _modes_attendus(rapport)
    task_by_id = {t["id"]: t for t in taches}
    ids_attendus = set(task_by_id)
    traces_par_mode = {}

    for trace in traces:
        if not isinstance(trace, dict):
            _fail("A trace is not a dict.")
        mode = trace.get("mode")
        if mode not in modes:
            _fail(f"Unexpected mode: {mode}")
        traces_par_mode.setdefault(mode, []).append(trace)

    if set(traces_par_mode) != set(modes):
        _fail("Present mode set is incorrect.")

    total_invalides = 0
    for mode in modes:
        entries = traces_par_mode[mode]
        if len(entries) != nb_taches:
            _fail(f"{mode}: {len(entries)} traces au lieu de {nb_taches}.")
        ids_vus = []
        for trace in entries:
            task_id = trace.get("tache_id")
            if not isinstance(task_id, str):
                _fail(f"tache_id invalide dans {mode}.")
            if task_id not in ids_attendus:
                _fail(f"Identifiant de tâche inconnu : {task_id}")
            ids_vus.append(task_id)
        if len(ids_vus) != len(set(ids_vus)):
            _fail(f"Identifiants dupliqués dans le mode {mode}.")
        if set(ids_vus) != ids_attendus:
            _fail(f"Identifiants incomplets dans le mode {mode}.")

        results = []
        for trace in entries:
            task = task_by_id[trace["tache_id"]]
            result = _verifier_trace_individuelle(
                trace, mode, task, facteur_ood, seuil_rel
            )
            results.append(result)

        total_invalides += sum(1 for r in results if r["invalid"])
        _verifier_scores_mode(mode, results, scores, nb_taches)

    if total_invalides != rapport["nb_reponses_invalides"]:
        _fail(
            "nb_reponses_invalides global incohérent "
            f"({rapport['nb_reponses_invalides']} au lieu de {total_invalides})."
        )

    _verifier_distances_moyennes(scores, taches, facteur_ood)


def verifier_rapport_obj(
    rapport,
    trusted_pub_hex,
    strict=False,
    require_llm=False,
):
    """Vérifie un rapport déjà chargé et retourne (ok, raison)."""
    try:
        if not isinstance(rapport, dict):
            _fail("Report is not a dict.")

        _verifier_json_fini(rapport)

        for key in REQUIRED:
            if key not in rapport:
                _fail(f"Required field missing: {key}")

        if rapport["protocol_version"] != PROTOCOL_VERSION:
            _fail("Unknown protocol_version.")

        if rapport["agent_type"] not in ("llm", "reference_baseline"):
            _fail("Invalid agent_type.")

        if require_llm and rapport["agent_type"] != "llm":
            _fail("The leaderboard only accepts LLM reports.")

        if not _entier_strict(rapport["nb_taches"]):
            _fail("nb_taches must be a strict integer.")
        if rapport["nb_taches"] <= 0:
            _fail("nb_taches must be positive.")
        if not _entier_strict(rapport["seed"]):
            _fail("seed must be a strict integer.")

        if not _nombre_fini(rapport["seuil_rel"]):
            _fail("Invalid seuil_rel.")
        if rapport["seuil_rel"] != SEUIL_REL:
            _fail("seuil_rel differs from the protocol.")

        if not _nombre_fini(rapport["seuil_px"]):
            _fail("Invalid seuil_px.")
        if not _proche(rapport["seuil_px"], SEUIL_PX, 1e-12):
            _fail("seuil_px differs from the protocol.")

        facteur = rapport["facteur_ood_utilise"]
        if not _nombre_fini(facteur):
            _fail("Invalid facteur_ood_utilise.")
        if facteur != FACTEUR_OOD_DEFAUT:
            _fail("facteur_ood_utilise differs from the protocol.")

        if not _nombre_fini(rapport["restitution_connue"]):
            _fail("Invalid restitution_connue.")
        if not _proche(rapport["restitution_connue"], RESTITUTION_CONNUE, 1e-12):
            _fail("restitution_connue differs from the protocol.")

        if not _nombre_fini(rapport["frottement_connu"]):
            _fail("Invalid frottement_connu.")
        if not _proche(rapport["frottement_connu"], FROTTEMENT_CONNU, 1e-12):
            _fail("frottement_connu differs from the protocol.")

        if not isinstance(rapport["code_version"], str):
            _fail("code_version invalide.")
        if not isinstance(rapport["benchmark_hash"], str):
            _fail("benchmark_hash invalide.")
        if not isinstance(rapport["scores"], dict):
            _fail("scores must be a dict.")
        if not isinstance(rapport["per_task_trace"], list):
            _fail("per_task_trace must be a list.")
        if not _entier_strict(rapport["nb_reponses_invalides"]):
            _fail("nb_reponses_invalides must be an integer.")
        if rapport["nb_reponses_invalides"] < 0:
            _fail("nb_reponses_invalides is negative.")

        model = rapport["model"]
        if not isinstance(model, dict):
            _fail("model must be a dict.")
        if not isinstance(model.get("name"), str) or not model["name"].strip():
            _fail("Invalid model.name.")
        if type(model.get("mock")) is not bool:
            _fail("model.mock must be a boolean.")

        if strict:
            if model["mock"]:
                _fail("A mock report is not publishable.")
            if rapport["nb_taches"] < NB_TACHES_MIN_PUBLIABLES:
                _fail(
                    f"nb_taches={rapport['nb_taches']} "
                    f"< {NB_TACHES_MIN_PUBLIABLES}"
                )

        if require_llm and model["mock"]:
            _fail("A mock report cannot be ranked.")

        taches = generer_benchmark(rapport["nb_taches"], rapport["seed"])
        hash_recalcule = hash_taches(taches)
        if hash_recalcule != rapport["benchmark_hash"]:
            _fail("benchmark_hash does not match the regenerated benchmark.")

        ids = [t["id"] for t in taches]
        if len(ids) != len(set(ids)):
            _fail("Identifiants dupliqués dans le benchmark régénéré.")

        _verifier_semantics(rapport)
        _verifier_signature(rapport, trusted_pub_hex)
        _verifier_traces_et_scores(rapport, taches)

        modes = _modes_attendus(rapport)
        blind_present = any(
            mode in ("ood_aveugle_sans", "ood_aveugle_avec")
            for mode in modes
        )
        if strict and not blind_present:
            _fail("No blind mode present.")
        if require_llm and "ood_aveugle_avec" not in modes:
            _fail("The leaderboard requires the ood_aveugle_avec mode.")

        return True, "ok"

    except VerificationError as exc:
        return False, str(exc)
    except Exception as exc:
        return False, f"Validation error: {type(exc).__name__}: {exc}"


def verify(path, public_key_path, strict=False):
    try:
        with open(path, "r", encoding="utf-8") as f:
            rapport = json.load(f, parse_constant=_parse_constant_interdit)
    except Exception as exc:
        print(f"[FAIL] Invalid JSON: {exc}")
        return 1

    try:
        trusted_pub = certificat.load_public_key_hex_from_file(public_key_path)
    except Exception as exc:
        print(f"[FAIL] Public key unreadable: {exc}")
        return 1

    ok, message = verifier_rapport_obj(rapport, trusted_pub, strict=strict)
    if not ok:
        print(f"[FAIL] {message}")
        return 1

    print("[OK] Fields and types are valid")
    print("[OK] Benchmark regenerated and hash verified")
    print("[OK] Targets and distances recalculated")
    print("[OK] Ed25519 signature is valid")
    print("[OK] Errors and success rates recalculated")
    print("[OK] Couverture des tasks et des modes vérifiée")
    print("VERDICT: CERTIFICATE INTACT")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("rapport")
    parser.add_argument("--public-key", default="yous_public_key.pem")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    sys.exit(verify(args.rapport, args.public_key, strict=args.strict))


if __name__ == "__main__":
    main()