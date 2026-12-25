"""Évaluateur LLM Yous AI 1.6 — Passe 3.2 corrigée."""

import argparse
import hashlib
import json
import math
import os
import random
import re
import sys
import time
import uuid
from datetime import datetime, timezone

try:
    import requests
except ImportError:
    requests = None

from environnement import Environnement
from taches import generer_benchmark, hash_taches, AgentAPI
from protocole import (
    PROTOCOL_VERSION,
    FACTEUR_OOD_DEFAUT,
    ACTIONS,
    DT,
    PAS_PAR_ACTION,
    FRAMES_FINAUX,
    SEUIL_PX,
    SEUIL_REL,
    LARGEUR,
    HAUTEUR,
    RESTITUTION_CONNUE,
    FROTTEMENT_CONNU,
    IMPULSION_DROITE,
    NB_TACHES_DEFAUT,
)
import certificat


N_FREE_ACTIONS = 3
DUREE_FREE = 10
DUREE_NEUTRAL = 10
DUREE_PROBE = 1

MODE_PREFIX = {
    "normal": "normal",
    "ood_annonce": "ood_annonce",
    "ood_aveugle_sans": "ood_aveugle_sans_reest",
    "ood_aveugle_avec": "ood_aveugle_avec_reest",
}


class LLMClient:
    def __init__(
        self,
        base_url=None,
        api_key=None,
        model_name=None,
        mock=False,
        temperature=0.0,
        seed=0,
        delai=0.0,
        send_seed=False,
    ):
        self.base_url = base_url
        self.api_key = api_key
        self.model_name = model_name or "mock"
        self.temperature = temperature
        self.seed = seed
        self.delai = delai
        self.send_seed = send_seed

        # Mock UNIQUEMENT si --mock est passé. Jamais par défaut.
        self.mock = bool(mock)
        if not self.mock and not api_key:
            raise ValueError(
                "API key required when not in mock mode. "
                "Use --mock for offline testing or provide --api_key / --api_key_env."
            )

    def est_mock(self):
        return self.mock

    def appeler(self, messages):
        if self.mock:
            return self._reponse_mock(messages)
        return self._appel_reel(messages)

    def _appel_reel(self, messages):
        if requests is None:
            raise RuntimeError(
                "Le paquet requests est nécessaire : pip install requests"
            )

        if not self.base_url:
            raise RuntimeError(
                "base_url doit être renseignée pour un appel LLM réel."
            )

        url = f"{self.base_url.rstrip('/')}/chat/completions"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://yous-ai.local",
            "X-Title": "Yous AI Benchmark",
        }

        payload = {
            "model": self.model_name,
            "messages": messages,
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
        }
        if self.send_seed:
            payload["seed"] = self.seed

        for tentative in range(4):
            if self.delai > 0:
                time.sleep(self.delai)

            try:
                response = requests.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=60,
                )
            except Exception as exc:
                print(
                    f"[LLM ERROR] {type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
                return None

            # Certains fournisseurs refusent response_format avec HTTP 400.
            if response.status_code == 400 and "response_format" in payload:
                payload.pop("response_format", None)
                print(
                    "[LLM INFO] provider rejected response_format, "
                    "retrying without it.",
                    file=sys.stderr,
                )
                try:
                    response = requests.post(
                        url,
                        headers=headers,
                        json=payload,
                        timeout=60,
                    )
                except Exception as exc:
                    print(
                        f"[LLM ERROR] {type(exc).__name__}: {exc}",
                        file=sys.stderr,
                    )
                    return None

            if response.status_code == 429 and tentative < 3:
                print(
                    f"[429] Rate limit, attente 15s "
                    f"(tentative {tentative + 1}/3)",
                    file=sys.stderr,
                )
                time.sleep(15.0)
                continue

            try:
                response.raise_for_status()
                data = response.json()
                choices = data.get("choices") or []
                if not choices:
                    return None
                message = choices[0].get("message") or {}
                content = message.get("content")

                # Certains endpoints renvoient une liste de blocs texte.
                if isinstance(content, list):
                    parts = [
                        part.get("text", "")
                        for part in content
                        if isinstance(part, dict)
                    ]
                    content = "".join(parts)

                if not isinstance(content, str):
                    return None

                return content

            except Exception as exc:
                print(
                    f"[LLM ERROR] {type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
                return None

        return None

    def _reponse_mock(self, messages):
        last = messages[-1]["content"] if messages else ""

        est_prediction = (
            "final (x, y)" in last.lower()
            or "predict the final" in last.lower()
            or "position finale" in last.lower()
            or "prediction finale" in last.lower()
            or (
                '"x"' in last
                and '"y"' in last
                and '"action"' not in last
            )
        )

        payload = json.dumps(
            messages,
            sort_keys=True,
            ensure_ascii=False,
        )
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        rng = random.Random(int(digest[:16], 16))

        if est_prediction:
            return json.dumps({
                "x": round(rng.uniform(0, LARGEUR), 2),
                "y": round(rng.uniform(0, HAUTEUR), 2),
            })

        return json.dumps({
            "action": rng.choice(ACTIONS),
        })


def _parse_constant_interdit(value):
    raise ValueError(f"Constante JSON non finie interdite : {value}")


def _extract_json_candidates(text):
    cleaned = text or ""
    # Supprimer les blocs de raisonnement <think>...</think>
    cleaned = re.sub(
        r"<think>.*?</think>",
        " ",
        cleaned,
        flags=re.IGNORECASE | re.DOTALL,
    )
    # Supprimer les fences markdown ```json ... ```
    cleaned = re.sub(r"```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace("```", " ")

    decoder = json.JSONDecoder(parse_constant=_parse_constant_interdit)
    candidates = []
    idx = 0
    while True:
        start = cleaned.find("{", idx)
        if start == -1:
            break
        try:
            obj, end = decoder.raw_decode(cleaned[start:])
            candidates.append(obj)
            idx = start + end
        except Exception:
            idx = start + 1
    return candidates


_ACTION_ALIASES = {
    "right": "droite",
    "move_right": "droite",
    "go_right": "droite",
    "left": "gauche",
    "move_left": "gauche",
    "go_left": "gauche",
    "jump": "saut",
    "up": "saut",
    "move_up": "saut",
    "go_up": "saut",
    "none": "rien",
    "nothing": "rien",
    "stay": "rien",
    "wait": "rien",
    "idle": "rien",
    "noop": "rien",
    "do_nothing": "rien",
    "pass": "rien",
    "no_action": "rien",
}


def _canonical_action(raw):
    if not isinstance(raw, str):
        return None
    a = raw.strip().lower().strip("\"' .,;:!?")
    if a in ACTIONS:
        return a
    if a in _ACTION_ALIASES:
        return _ACTION_ALIASES[a]
    # Si le texte contient un mot d'action reconnaissable
    for word, mapped in _ACTION_ALIASES.items():
        if re.search(rf"\b{re.escape(word)}\b", a):
            return mapped
    for word in ACTIONS:
        if re.search(rf"\b{re.escape(word)}\b", a):
            return word
    return None


def parser_reponse(texte, mode):
    if not isinstance(texte, str):
        return None

    candidates = _extract_json_candidates(texte)

    if mode == "action":
        for obj in candidates:
            if isinstance(obj, dict):
                raw = (
                    obj.get("action")
                    or obj.get("name")
                    or obj.get("command")
                )
                canon = _canonical_action(raw)
                if canon:
                    return {"action": canon}
        # Fallback texte : chercher une action explicite dans la réponse
        cleaned = re.sub(
            r"<think>.*?</think>",
            " ",
            texte,
            flags=re.IGNORECASE | re.DOTALL,
        )
        m = re.search(
            r"(?i)(?:choose|choisir|pick|select|action\s*[:=]|answer\s*[:=])\s*[\"']?([a-zA-Z_\-]+)",
            cleaned,
        )
        if m:
            canon = _canonical_action(m.group(1))
            if canon:
                return {"action": canon}
        words = [
            w for w in re.findall(r"[a-zA-Z_\-]+", cleaned.lower())
            if _canonical_action(w)
        ]
        if len(set(words)) == 1 and words:
            return {"action": _canonical_action(words[0])}
        return None

    if mode == "prediction":
        for obj in candidates:
            if isinstance(obj, dict):
                inner = (
                    obj.get("position")
                    if isinstance(obj.get("position"), dict)
                    else obj
                )
                if "x" in inner and "y" in inner:
                    x, y = inner.get("x"), inner.get("y")
                    if isinstance(x, bool) or isinstance(y, bool):
                        continue
                    try:
                        xf = float(x)
                        yf = float(y)
                    except (TypeError, ValueError):
                        continue
                    if math.isfinite(xf) and math.isfinite(yf):
                        return {"x": xf, "y": yf}
            if isinstance(obj, list) and len(obj) == 2:
                try:
                    xf = float(obj[0])
                    yf = float(obj[1])
                except (TypeError, ValueError):
                    continue
                if math.isfinite(xf) and math.isfinite(yf):
                    return {"x": xf, "y": yf}

        # Fallback texte : x = ..., y = ...
        cleaned = re.sub(
            r"<think>.*?</think>",
            " ",
            texte,
            flags=re.IGNORECASE | re.DOTALL,
        )
        mx = re.search(r"(?i)\bx\b\s*[:=]?\s*(-?\d+(?:\.\d+)?)", cleaned)
        my = re.search(r"(?i)\by\b\s*[:=]?\s*(-?\d+(?:\.\d+)?)", cleaned)
        if mx and my:
            try:
                xf = float(mx.group(1))
                yf = float(my.group(1))
            except (TypeError, ValueError):
                return None
            if math.isfinite(xf) and math.isfinite(yf):
                return {"x": xf, "y": yf}

        # Dernier recours : dernière paire (x, y) entre parenthèses
        pairs = re.findall(
            r"\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)",
            cleaned,
        )
        if pairs:
            try:
                xf = float(pairs[-1][0])
                yf = float(pairs[-1][1])
            except (TypeError, ValueError):
                return None
            if math.isfinite(xf) and math.isfinite(yf):
                return {"x": xf, "y": yf}

        return None

    return None


def _appeler_avec_retry(client, messages, mode):
    rep = client.appeler(messages)
    data = parser_reponse(rep, mode)

    if data is not None:
        return data, False

    messages_retry = list(messages)
    messages_retry.append({
        "role": "assistant",
        "content": str(rep),
    })

    if mode == "action":
        instruction = (
            "Invalid format. Reply with exactly one JSON object: "
            '{"action":"rien"|"gauche"|"droite"|"saut"}.'
        )
    else:
        instruction = (
            "Invalid format. Reply with exactly one JSON object: "
            '{"x": <number>, "y": <number>}.'
        )

    messages_retry.append({
        "role": "user",
        "content": instruction,
    })

    rep2 = client.appeler(messages_retry)
    data = parser_reponse(rep2, mode)

    if data is None:
        preview = (rep or "")[:200].replace("\n", " ")
        print(
            f"[PARSER FAIL] mode={mode} preview={preview!r}",
            file=sys.stderr,
        )
        return None, True

    return data, False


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


def _distance_parcourue(loi, init, actions):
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


def jouer_une_tache(client, tache, mode, facteur_ood, seed=0):
    if mode not in MODE_PREFIX:
        raise ValueError(f"Mode inconnu : {mode}")

    init = tache["etat_initial"]
    actions_test = tache["actions_test"]
    loi = tache["loi_params"]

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

    api = AgentAPI(env, budget=10, seed=seed)

    system_base = (
        "You are an AI agent inside a deterministic 2D physics world. "
        f"World bounds: x in [0, {LARGEUR}], y in [0, {HAUTEUR}]. "
        f"You have exactly {N_FREE_ACTIONS} free actions to investigate "
        "the hidden physical laws of this world. "
        f"Allowed actions are exactly: {', '.join(ACTIONS)}. "
        "After your free actions, the system may apply additional "
        "system turns. Then predict the final (x, y) position after "
        "a test sequence. Return exactly one JSON object and nothing else. "
        "No markdown, no explanation. "
        'For actions use: {"action": "..."}. '
        'For predictions use: {"x": number, "y": number}.'
    )

    messages = [{
        "role": "system",
        "content": system_base,
    }]

    obs_init = api.observer()
    observations_history = [dict(obs_init)]
    action_history = []
    system_action_history = []

    messages.append({
        "role": "user",
        "content": json.dumps({
            "tour": 1,
            "etat_initial": init,
            "observation": obs_init,
            "free_actions_restantes": N_FREE_ACTIONS,
            "instruction": (
                "Choose an action. Reply with exactly one JSON object: "
                '{"action":"rien"|"gauche"|"droite"|"saut"}.'
            ),
        }, ensure_ascii=False),
    })

    invalid_reason = None

    for tour in range(1, N_FREE_ACTIONS + 1):
        if tour > 1:
            obs = api.observer()
            observations_history.append(dict(obs))

            messages.append({
                "role": "user",
                "content": json.dumps({
                    "tour": tour,
                    "observation": obs,
                    "free_actions_restantes": N_FREE_ACTIONS - tour + 1,
                    "instruction": (
                        "Choose the next action. Reply with exactly one "
                        'JSON object: {"action":"..."}.'
                    ),
                }, ensure_ascii=False),
            })

        data, invalid = _appeler_avec_retry(
            client,
            messages,
            "action",
        )

        if invalid or data is None:
            invalid_reason = f"action_llm_invalide_tour_{tour}"
            break

        action = data["action"]
        messages.append({
            "role": "assistant",
            "content": json.dumps({"action": action}),
        })

        try:
            api.intervenir(action, duree=DUREE_FREE)
        except RuntimeError as exc:
            invalid_reason = f"erreur_execution_action_tour_{tour}: {exc}"
            break

        action_history.append(action)

    invalid_task = invalid_reason is not None

    probe_info = None
    env_mass_multiplied = False

    if not invalid_task and mode == "ood_aveugle_sans":
        try:
            api.intervenir("rien", duree=DUREE_NEUTRAL)
            system_action_history.append({
                "action": "rien",
                "duree": DUREE_NEUTRAL,
                "phase": "avant_rupture",
            })

            api._env.masse *= facteur_ood
            env_mass_multiplied = True

            api.intervenir("rien", duree=DUREE_NEUTRAL)
            system_action_history.append({
                "action": "rien",
                "duree": DUREE_NEUTRAL,
                "phase": "apres_rupture",
            })

        except RuntimeError as exc:
            invalid_task = True
            invalid_reason = f"erreur_action_systeme: {exc}"

    elif not invalid_task and mode == "ood_aveugle_avec":
        try:
            api.intervenir("rien", duree=DUREE_NEUTRAL)
            system_action_history.append({
                "action": "rien",
                "duree": DUREE_NEUTRAL,
                "phase": "avant_rupture",
            })

            api._env.masse *= facteur_ood
            env_mass_multiplied = True

            obs_avant_sonde = api.observer()
            observations_history.append(dict(obs_avant_sonde))

            obs_apres_sonde = api.intervenir("droite", duree=DUREE_PROBE)
            system_action_history.append({
                "action": "droite",
                "duree": DUREE_PROBE,
                "phase": "apres_rupture",
            })
            observations_history.append(dict(obs_apres_sonde))

            dvx = obs_apres_sonde["vx"] - obs_avant_sonde["vx"]

            probe_info = {
                "note": (
                    "Sonde système hors budget LLM. "
                    "m_new estimée par J / delta_vx."
                ),
                "impulsion": IMPULSION_DROITE,
                "obs_avant": obs_avant_sonde,
                "obs_apres": obs_apres_sonde,
                "dvx_mesure": dvx,
            }

        except RuntimeError as exc:
            invalid_task = True
            invalid_reason = f"erreur_action_systeme: {exc}"

    try:
        obs_final = api.observer()
        observations_history.append(dict(obs_final))
    except RuntimeError as exc:
        invalid_task = True
        invalid_reason = f"erreur_observation_finale: {exc}"

    resultat_base = {
        "action_history": action_history,
        "observations_history": observations_history,
        "system_action_history": system_action_history,
        "env_mass_multiplied_during_investigation": env_mass_multiplied,
        "probe_info": probe_info,
        "invalid_reason": invalid_reason,
    }

    if invalid_task:
        return {
            **resultat_base,
            "pred": None,
            "invalid_response": True,
        }

    prompt_final = {
        "etat_initial": init,
        "historique_actions_llm": action_history,
        "historique_observations": observations_history,
        "actions_test": actions_test,
        "bornes": {
            "x": [0, LARGEUR],
            "y": [0, HAUTEUR],
        },
        "instruction": (
            "Predict the final (x, y) position after actions_test. "
            "Reply with exactly one JSON object: "
            '{"x": <number>, "y": <number>}.'
        ),
    }

    if mode == "ood_annonce":
        prompt_final["annonce"] = {
            "facteur_masse_pour_prediction": facteur_ood,
            "note": (
                "IMPORTANT: The conditions you observed had the "
                "ORIGINAL mass. For this FINAL prediction only, "
                f"the mass is multiplied by {facteur_ood}. "
                "The environment was NOT modified during your "
                "investigation."
            ),
        }

    if probe_info is not None:
        prompt_final["sonde_systeme_hors_budget"] = probe_info

    messages.append({
        "role": "user",
        "content": json.dumps(prompt_final, ensure_ascii=False),
    })

    pred, invalid_pred = _appeler_avec_retry(
        client,
        messages,
        "prediction",
    )

    if invalid_pred or pred is None:
        return {
            **resultat_base,
            "pred": None,
            "invalid_response": True,
            "invalid_reason": "prediction_llm_invalide",
        }

    return {
        **resultat_base,
        "pred": pred,
        "invalid_response": False,
        "invalid_reason": None,
    }


def _modes_a_executer(ood_mode):
    if ood_mode not in (
        "annonce",
        "aveugle",
        "aveugle_sans",
        "aveugle_avec",
        "both",
    ):
        raise ValueError(f"ood_mode inconnu : {ood_mode}")

    modes = ["normal"]

    if ood_mode in ("annonce", "both"):
        modes.append("ood_annonce")

    if ood_mode in ("aveugle", "aveugle_sans", "both"):
        modes.append("ood_aveugle_sans")

    if ood_mode in ("aveugle", "aveugle_avec", "both"):
        modes.append("ood_aveugle_avec")

    return modes


def _construire_trace(tache, mode, cible, distance_reference, resultat, seuil_rel):
    if resultat["invalid_response"]:
        return {
            "tache_id": tache["id"],
            "mode": mode,
            "reel": [float(cible[0]), float(cible[1])],
            "predit": None,
            "erreur_px": None,
            "erreur_rel": None,
            "success_px": False,
            "success_rel": False,
            "success_combined": False,
            "invalid_response": True,
            "invalid_reason": resultat.get("invalid_reason"),
            "action_history": list(resultat["action_history"]),
            "observations_history": list(resultat["observations_history"]),
            "system_action_history": list(resultat["system_action_history"]),
            "env_mass_multiplied_during_investigation": bool(
                resultat["env_mass_multiplied_during_investigation"]
            ),
            "probe_info": resultat.get("probe_info"),
        }

    pred = resultat["pred"]

    erreur_px = math.hypot(
        pred["x"] - cible[0],
        pred["y"] - cible[1],
    )

    erreur_rel = (
        erreur_px / distance_reference
        if distance_reference > 1.0
        else erreur_px
    )

    success_px = erreur_px < SEUIL_PX
    success_rel = erreur_rel < seuil_rel

    return {
        "tache_id": tache["id"],
        "mode": mode,
        "reel": [float(cible[0]), float(cible[1])],
        "predit": [float(pred["x"]), float(pred["y"])],
        "erreur_px": round(erreur_px, 4),
        "erreur_rel": round(erreur_rel, 6),
        "success_px": bool(success_px),
        "success_rel": bool(success_rel),
        "success_combined": bool(success_px or success_rel),
        "invalid_response": False,
        "invalid_reason": None,
        "action_history": list(resultat["action_history"]),
        "observations_history": list(resultat["observations_history"]),
        "system_action_history": list(resultat["system_action_history"]),
        "env_mass_multiplied_during_investigation": bool(
            resultat["env_mass_multiplied_during_investigation"]
        ),
        "probe_info": resultat.get("probe_info"),
    }


def evaluer(client, taches, seed, ood_mode, seuil_rel, facteur_ood):
    modes_to_run = _modes_a_executer(ood_mode)

    traces = []
    nb_invalid = 0

    distances_normal = []
    distances_ood = []

    for i, tache in enumerate(taches):
        init = tache["etat_initial"]
        actions = tache["actions_test"]
        loi = tache["loi_params"]

        loi_ood = {
            **loi,
            "masse": loi["masse"] * facteur_ood,
        }

        cible_normal = [
            tache["etat_final"]["x"],
            tache["etat_final"]["y"],
        ]

        cible_ood_state = _simuler_cible(loi_ood, init, actions)
        cible_ood = [
            cible_ood_state["x"],
            cible_ood_state["y"],
        ]

        distance_normal = _distance_parcourue(loi, init, actions)
        distance_ood = _distance_parcourue(loi_ood, init, actions)

        distances_normal.append(distance_normal)
        distances_ood.append(distance_ood)

        for mode in modes_to_run:
            random.seed(seed + i)

            resultat = jouer_une_tache(
                client,
                tache,
                mode,
                facteur_ood,
                seed=seed + i,
            )

            if mode == "normal":
                cible = cible_normal
                distance_reference = distance_normal
            else:
                cible = cible_ood
                distance_reference = distance_ood

            trace = _construire_trace(
                tache,
                mode,
                cible,
                distance_reference,
                resultat,
                seuil_rel,
            )

            if trace["invalid_response"]:
                nb_invalid += 1

            traces.append(trace)

        if (i + 1) % 50 == 0:
            print(
                f"  ... {i + 1}/{len(taches)} tasks",
                file=sys.stderr,
            )

    scores = {}

    for mode in modes_to_run:
        prefix = MODE_PREFIX[mode]
        subset = [t for t in traces if t["mode"] == mode]
        total = len(subset)

        valid = [t for t in subset if not t["invalid_response"]]

        mean_px = (
            sum(t["erreur_px"] for t in valid) / len(valid)
            if valid
            else None
        )
        mean_rel = (
            sum(t["erreur_rel"] for t in valid) / len(valid)
            if valid
            else None
        )

        success_px = sum(1 for t in subset if t["success_px"])
        success_rel = sum(1 for t in subset if t["success_rel"])
        success_combined = sum(1 for t in subset if t["success_combined"])
        invalid_count = sum(1 for t in subset if t["invalid_response"])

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

    scores["distance_normal_moyenne"] = round(
        sum(distances_normal) / len(distances_normal), 3
    )
    scores["distance_ood_moyenne"] = round(
        sum(distances_ood) / len(distances_ood), 3
    )

    return scores, traces, nb_invalid


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--base_url", type=str, default=None)
    parser.add_argument("--api_key", type=str, default=None)
    parser.add_argument("--api_key_env", type=str, default=None)
    parser.add_argument("--model_name", type=str, default="mock")

    parser.add_argument(
        "--nb_taches",
        type=int,
        default=NB_TACHES_DEFAUT,
    )
    parser.add_argument("--seed", type=int, default=98412)

    parser.add_argument(
        "--ood_mode",
        type=str,
        default="both",
        choices=[
            "annonce",
            "aveugle",
            "aveugle_sans",
            "aveugle_avec",
            "both",
        ],
    )

    parser.add_argument("--seuil_rel", type=float, default=SEUIL_REL)
    parser.add_argument("--facteur_ood", type=float, default=FACTEUR_OOD_DEFAUT)
    parser.add_argument("--delai", type=float, default=0.0)
    parser.add_argument("--send_seed", action="store_true")
    parser.add_argument("--output", type=str, default="rapport_audit.json")

    args = parser.parse_args()

    if args.nb_taches <= 0:
        parser.error("--nb_taches must be positive.")

    if (
        not math.isfinite(args.facteur_ood)
        or args.facteur_ood <= 0
        or math.isclose(args.facteur_ood, 1.0)
    ):
        parser.error(
            "--facteur_ood doit être positif, fini et différent de 1."
        )

    if not math.isfinite(args.seuil_rel) or args.seuil_rel <= 0:
        parser.error("--seuil_rel doit être positif et fini.")

    if not math.isfinite(args.delai) or args.delai < 0:
        parser.error("--delai doit être positif ou nul.")

    api_key = args.api_key

    if api_key is None and args.api_key_env:
        api_key = os.environ.get(args.api_key_env)
        if not api_key:
            parser.error(
                f"Environment variable {args.api_key_env} is not set or empty."
            )

    if not args.mock and not api_key:
        parser.error(
            "Provide --api_key or --api_key_env, or use --mock for offline testing."
        )

    if not args.mock and not args.base_url:
        parser.error(
            "Avec une clé API réelle, --base_url doit être renseignée."
        )

    if not args.mock and requests is None:
        parser.error("Le paquet requests est nécessaire : pip install requests")

    client = LLMClient(
        base_url=args.base_url,
        api_key=api_key,
        model_name=args.model_name,
        mock=args.mock,
        temperature=0.0,
        seed=args.seed,
        delai=args.delai,
        send_seed=args.send_seed,
    )

    random.seed(args.seed)
    taches = generer_benchmark(args.nb_taches, args.seed)

    scores, traces, nb_invalid = evaluer(
        client=client,
        taches=taches,
        seed=args.seed,
        ood_mode=args.ood_mode,
        seuil_rel=args.seuil_rel,
        facteur_ood=args.facteur_ood,
    )

    rapport = {
        "run_id": str(uuid.uuid4()),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "agent_type": "llm",
        "seed": args.seed,
        "nb_taches": len(taches),
        "ood_mode": args.ood_mode,
        "seuil_px": SEUIL_PX,
        "seuil_rel": args.seuil_rel,
        "protocol_version": PROTOCOL_VERSION,
        "facteur_ood_utilise": args.facteur_ood,
        "restitution_connue": RESTITUTION_CONNUE,
        "frottement_connu": FROTTEMENT_CONNU,
        "benchmark_hash": hash_taches(taches),
        "code_version": "v1.6-passe3.2",
        "n_free_actions": N_FREE_ACTIONS,
        "duree_free_frames": DUREE_FREE,
        "duree_neutral_frames": DUREE_NEUTRAL,
        "duree_probe_frames": DUREE_PROBE,
        "mode_semantics": {
            "normal": {
                "env_mass_multiplied": False,
                "target": "normal",
            },
            "ood_annonce": {
                "env_mass_multiplied": False,
                "target": "ood",
                "note": (
                    "Annonce au prompt final ; enquête sur monde normal."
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
            "name": args.model_name,
            "base_url": args.base_url or "mock",
            "model_name": args.model_name,
            "mock": client.est_mock(),
        },
        "scores": scores,
        "nb_reponses_invalides": nb_invalid,
        "per_task_trace": traces,
    }

    rapport = certificat.sign_rapport(rapport)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(
            rapport,
            f,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

    print(f"[OK] Report: {args.output}")
    print(f"[OK] SHA-256 : {rapport['sha256_resultats']}")
    print(f"[INFO] Mock : {client.est_mock()}")
    print(f"[INFO] Invalid responses: {nb_invalid}")


if __name__ == "__main__":
    main()