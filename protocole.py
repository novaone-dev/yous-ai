"""Constantes officielles du protocole Yous AI 1.6."""
PROTOCOL_VERSION = "1.6"
FACTEUR_OOD_DEFAUT = 2.0
ACTIONS = ["rien", "gauche", "droite", "saut"]
IMPULSION_DROITE = 300.0
IMPULSION_SAUT = 500.0
IMPULSION_GAUCHE = 300.0
DT = 1 / 60
PAS_PAR_ACTION = 30
FRAMES_FINAUX = 60
RESTITUTION_CONNUE = 0.5
FROTTEMENT_CONNU = 0.95
SEUIL_PX = 25.0
SEUIL_REL = 0.05
NB_TACHES_DEFAUT = 500
NB_TACHES_MIN_PUBLIABLES = 100
BUDGET_ACTIONS_DEFAUT = 5
LARGEUR = 800
HAUTEUR = 600
NB_ACTIONS_TEST = 5


def get_protocol_metadata():
    return {k: v for k, v in globals().copy().items() if k.isupper()}