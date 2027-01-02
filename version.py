"""
Yous AI — Versioning et intégrité du protocole.

Ce module NE MODIFIE PAS protocole.py (gelé en 1.6).
Il expose :
  - PROTOCOL_VERSION_SEMVER : version semver ("1.6.0")
  - PROTOCOL_STATUS : "frozen"
  - check_protocol_integrity() : vérifie que les constantes de protocole.py
    n'ont pas bougé depuis le gel (hash SHA-256 des valeurs).
"""

import hashlib
import json
from typing import Any, Dict

import protocole


# ============================================================
# MÉTADONNÉES DE VERSION
# ============================================================

PROTOCOL_NAME = "Yous AI Physical Adaptation Benchmark"
PROTOCOL_VERSION_SHORT = protocole.PROTOCOL_VERSION  # "1.6" (depuis protocole.py)
PROTOCOL_VERSION_SEMVER = "1.6.0"                    # semver complet
PROTOCOL_STATUS = "frozen"                            # protocole 1.6 gelé


# ============================================================
# EMPREINTE ATTENDUE DES CONSTANTES (calculée au gel)
# ============================================================
# Toute modification de protocole.py fera échouer check_protocol_integrity().
# Pour mettre à jour cette empreinte, il faut créer une nouvelle version
# (ex. 1.7.0) et documenter le changement dans CHANGELOG.md.

_FROZEN_CONSTANTS_SHA256 = "0db12f36f2e1ab1916b3680fc7d825a2bd00aae2b9b5b0c6aefa6aae868c6f79"
# ↑ À REMPLACER par l'empreinte réelle à la première exécution :


# ============================================================
# FONCTIONS D'INTÉGRITÉ
# ============================================================

def _canonical_constants() -> Dict[str, Any]:
    """Retourne un dict canonique des constantes du protocole (pour hash)."""
    meta = protocole.get_protocol_metadata()
    # On trie les clés pour un hash déterministe
    return {k: meta[k] for k in sorted(meta)}


def compute_protocol_hash() -> str:
    """Calcule le SHA-256 des constantes de protocole.py."""
    canonical = _canonical_constants()
    payload = json.dumps(canonical, sort_keys=True, ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def check_protocol_integrity(strict: bool = False) -> bool:
    """
    Vérifie que les constantes de protocole.py n'ont pas changé depuis le gel.

    Args:
        strict: si True, lève une RuntimeError en cas de mismatch.
                si False, retourne juste False.

    Returns:
        True si l'empreinte correspond, False sinon.
    """
    current = compute_protocol_hash()
    if current == _FROZEN_CONSTANTS_SHA256:
        return True
    msg = (
        f"⚠️  PROTOCOLE MODIFIÉ DÉTECTÉ\n"
        f"  Attendu : {_FROZEN_CONSTANTS_SHA256}\n"
        f"  Actuel  : {current}\n"
        f"  Le protocole 1.6 est gelé. Toute modification doit créer une nouvelle\n"
        f"  version (ex. 1.7.0) et être documentée dans CHANGELOG.md.\n"
        f"  Pour régénérer l'empreinte après un changement intentionnel :\n"
        f"    python version.py --refresh"
    )
    if strict:
        raise RuntimeError(msg)
    print(msg)
    return False


# ============================================================
# CLI : vérifier / rafraîchir
# ============================================================

if __name__ == "__main__":
    import sys

    if "--refresh" in sys.argv:
        new_hash = compute_protocol_hash()
        print(f"Nouvelle empreinte : {new_hash}")
        print("Remplacez _FROZEN_CONSTANTS_SHA256 dans version.py par cette valeur.")
        print("ET créez une nouvelle version (PROTOCOL_VERSION_SEMVER += 1) dans CHANGELOG.md.")
    else:
        print(f"{PROTOCOL_NAME} — v{PROTOCOL_VERSION_SEMVER} ({PROTOCOL_STATUS})")
        print(f"Protocole importé : {PROTOCOL_VERSION_SHORT}")
        ok = check_protocol_integrity()
        if ok:
            print(" Intégrité du protocole : OK")
        else:
            print(" Intégrité du protocole : ÉCHEC")
            sys.exit(1)