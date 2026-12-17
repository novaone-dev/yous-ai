"""Génération des tâches, AgentAPI bruitée et AgentEnqueteur."""
import hashlib
import json
import random
from environnement import Environnement, tirer_loi_aleatoire
from protocole import (
    ACTIONS, PAS_PAR_ACTION, FRAMES_FINAUX, BUDGET_ACTIONS_DEFAUT,
    IMPULSION_DROITE, DT, RESTITUTION_CONNUE, FROTTEMENT_CONNU,
    NB_ACTIONS_TEST,
)


def generer_tache(rng=None):
    rng = rng or random.Random()
    loi = tirer_loi_aleatoire(rng)

    init = {
        "x": rng.uniform(200.0, 600.0),
        "y": rng.uniform(150.0, 450.0),
        "vx": 0.0,
        "vy": 0.0,
    }
    env = Environnement(
        gravite=loi["gravite"], masse=loi["masse"],
        restitution=loi["restitution"], frottement=loi["frottement"],
        **init,
    )
    etat_initial = env.etat()
    actions = [rng.choice(ACTIONS) for _ in range(NB_ACTIONS_TEST)]
    etat_final = env.avancer(actions)

    return {
        "id": f"task-{rng.getrandbits(64):016x}",
        "loi_params": loi,
        "budget": BUDGET_ACTIONS_DEFAUT,
        "etat_initial": etat_initial,
        "actions_test": actions,
        "etat_final": etat_final,
    }


def generer_benchmark(nb, graine):
    if nb <= 0:
        raise ValueError("nb doit être positif.")
    rng = random.Random(graine)
    return [generer_tache(rng) for _ in range(nb)]


def hash_taches(taches):
    s = json.dumps(taches, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


class AgentAPI:
    """Interface publique bruitée (capteur réaliste σ = 0.5)."""
    BRUIT = 0.5

    def __init__(self, env, budget=BUDGET_ACTIONS_DEFAUT, seed=0):  
        self._env = env  
        self.budget = budget  
        self.budget_restant = budget  
        self.rng_capteur = random.Random(seed + 10000)  

    def _bruiter(self, v):  
        return float(v) + self.rng_capteur.gauss(0.0, self.BRUIT)  

    def observer(self):
        e = self._env.etat()
        return {
            "x": self._bruiter(e["x"]),
            "y": self._bruiter(e["y"]),
            "vx": self._bruiter(e["vx"]),
            "vy": self._bruiter(e["vy"]),
        }

    def intervenir(self, action, duree=PAS_PAR_ACTION):
        if self.budget <= 0 or self.budget_restant <= 0:
            raise RuntimeError("Budget épuisé.")
        self._env.action(action)
        self._env.avancer(int(duree))
        self.budget -= 1
        self.budget_restant -= 1
        return self.observer()


class AgentEnqueteur:
    """
    Agent de référence : 3 actions pour estimer gravité et masse.
    - "rien" pendant 20 frames : mesure Δvy -> gravité
    - "droite" pendant 1 frame : mesure Δvx -> masse via J / Δvx
    - "saut" pendant 10 frames : complète le contrat de 3 actions
    """

    DUREE_RIEN = 20
    DUREE_DROITE = 1
    DUREE_SAUT = 10

    def enqueter(self, api):
        obs0 = api.observer()
        api.intervenir("rien", duree=self.DUREE_RIEN)
        obs1 = api.observer()
        g_deduit = (obs1["vy"] - obs0["vy"]) / (self.DUREE_RIEN * DT)

        obs2 = api.observer()
        api.intervenir("droite", duree=self.DUREE_DROITE)
        obs3 = api.observer()
        dvx = obs3["vx"] - obs2["vx"]
        masse_deduite = (
            IMPULSION_DROITE / dvx if abs(dvx) > 1e-6 else 1.0
        )

        api.intervenir("saut", duree=self.DUREE_SAUT)
        return {"g": g_deduit, "masse": masse_deduite}

    def predire(self, params, x0, y0, actions, facteur_masse=1.0):
        env = Environnement(
            gravite=params["g"],
            masse=params["masse"] * facteur_masse,
            restitution=RESTITUTION_CONNUE,
            frottement=FROTTEMENT_CONNU,
            x=x0, y=y0,
        )
        return env.avancer(actions)