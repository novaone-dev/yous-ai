"""Simulation physique déterministe Yous AI 1.6."""
import copy
import random
from protocole import (
    ACTIONS, DT, IMPULSION_DROITE, IMPULSION_GAUCHE, IMPULSION_SAUT,
    RESTITUTION_CONNUE, FROTTEMENT_CONNU, LARGEUR, HAUTEUR,
    PAS_PAR_ACTION, FRAMES_FINAUX,
)


class Environnement:
    """Les commandes appliquent une impulsion : Δv = J / m."""

    def __init__(self, gravite=0.0, masse=1.0,
                 restitution=RESTITUTION_CONNUE, frottement=FROTTEMENT_CONNU,
                 x=400.0, y=300.0, vx=0.0, vy=0.0, r=15.0):
        self.gravite = float(gravite)
        self.masse = float(masse)
        if self.masse <= 0:
            raise ValueError("La masse doit être positive.")
        self.restitution = float(restitution)
        self.frottement = float(frottement)
        self.largeur = LARGEUR
        self.hauteur = HAUTEUR
        self.sol = self.hauteur - 50.0
        self.objet = {
            "x": float(x), "y": float(y),
            "vx": float(vx), "vy": float(vy), "r": float(r),
        }

    def reset(self, gravite=0.0, masse=1.0,
              restitution=RESTITUTION_CONNUE, frottement=FROTTEMENT_CONNU,
              x=400.0, y=300.0, vx=0.0, vy=0.0, r=15.0):
        self.__init__(gravite, masse, restitution, frottement, x, y, vx, vy, r)
        return self.etat()

    def etat(self):
        o = self.objet
        return {"x": o["x"], "y": o["y"], "vx": o["vx"], "vy": o["vy"]}

    def action(self, nom):
        if nom not in ACTIONS:
            raise ValueError(f"Action inconnue : {nom}")
        o = self.objet
        if nom == "gauche":
            o["vx"] -= IMPULSION_GAUCHE / self.masse
        elif nom == "droite":
            o["vx"] += IMPULSION_DROITE / self.masse
        elif nom == "saut":
            o["vy"] -= IMPULSION_SAUT / self.masse
        # "rien" : aucune impulsion

    def pas(self):
        o = self.objet
        o["vy"] += self.gravite * DT
        o["x"] += o["vx"] * DT
        o["y"] += o["vy"] * DT

        # Sol
        if o["y"] + o["r"] > self.sol:
            o["y"] = self.sol - o["r"]
            o["vy"] = -o["vy"] * self.restitution
            o["vx"] *= self.frottement
            if abs(o["vy"]) < 20.0:
                o["vy"] = 0.0

        # Plafond
        if o["y"] - o["r"] < 0.0:
            o["y"] = o["r"]
            o["vy"] = -o["vy"] * self.restitution

        # Murs
        if o["x"] - o["r"] < 0.0:
            o["x"] = o["r"]
            o["vx"] = -o["vx"] * self.restitution
        elif o["x"] + o["r"] > self.largeur:
            o["x"] = self.largeur - o["r"]
            o["vx"] = -o["vx"] * self.restitution

        return self.etat()

    def avancer(self, cible, frames=None, **kwargs):
        """
        Deux usages supportés :
        - avancer(actions: list) : applique chaque action pendant
          PAS_PAR_ACTION frames, puis FRAMES_FINAUX frames.
        - avancer(frames: int) : avance de `frames` pas.
        """
        if isinstance(cible, (list, tuple)):
            pas_par_action = int(kwargs.get("pas_par_action", PAS_PAR_ACTION))
            frames_finaux = int(kwargs.get("frames_finaux", FRAMES_FINAUX))
            for a in cible:
                self.action(a)
                for _ in range(pas_par_action):
                    self.pas()
            for _ in range(frames_finaux):
                self.pas()
        else:
            n = int(cible if frames is None else frames)
            for _ in range(n):
                self.pas()
        return self.etat()

    def copie(self):
        return copy.deepcopy(self)


def tirer_loi_aleatoire(rng=None):
    rng = rng or random
    return {
        "gravite": rng.uniform(-150.0, 250.0),
        "masse": rng.uniform(0.4, 4.0),
        "restitution": RESTITUTION_CONNUE,
        "frottement": FROTTEMENT_CONNU,
    }