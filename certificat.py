"""Intégrité SHA-256 et signature Ed25519 — Yous AI 1.6."""

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

PRIVATE_KEY_PATH = "yous_private_key.pem"
PUBLIC_KEY_PATH = "yous_public_key.pem"


def canonical_json(obj):
    """Sérialisation JSON canonique."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def sha256_hex(obj):
    """Calcule le SHA-256 d'un objet JSON."""
    contenu = canonical_json(obj).encode("utf-8")
    return hashlib.sha256(contenu).hexdigest()


def _ecrire_fichier(path, contenu, mode):
    """Écrit un fichier avec permissions restrictives."""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)

    with open(path, "wb") as f:
        f.write(contenu)

    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _charger_cle_publique(path):
    with open(path, "rb") as f:
        key = serialization.load_pem_public_key(f.read())

    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("La clé publique n'est pas une clé Ed25519.")

    return key


def _charger_cle_privee(path):
    with open(path, "rb") as f:
        key = serialization.load_pem_private_key(
            f.read(),
            password=None,
        )

    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("La clé privée n'est pas une clé Ed25519.")

    return key


def _public_raw(public_key):
    return public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def _private_pem(private_key):
    return private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


def _public_pem(public_key):
    return public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def generate_keypair(
    private_path=PRIVATE_KEY_PATH,
    public_path=PUBLIC_KEY_PATH,
    force=False,
):
    """
    Génère ou vérifie une paire Ed25519.

    Si les deux clés existent, leur correspondance est vérifiée.
    Si seule la clé privée existe, la clé publique est reconstruite.
    Si seule la clé publique existe, la fonction refuse de créer
    une nouvelle identité.
    """

    private_exists = os.path.exists(private_path)
    public_exists = os.path.exists(public_path)

    if not force:
        if private_exists and public_exists:
            private_key = _charger_cle_privee(private_path)
            public_key = _charger_cle_publique(public_path)

            expected = _public_raw(private_key.public_key())
            actual = _public_raw(public_key)

            if expected != actual:
                raise ValueError(
                    "La clé publique ne correspond pas à la clé privée."
                )

            return private_path, public_path

        if private_exists and not public_exists:
            private_key = _charger_cle_privee(private_path)

            _ecrire_fichier(
                public_path,
                _public_pem(private_key.public_key()),
                0o644,
            )

            return private_path, public_path

        if public_exists and not private_exists:
            raise FileNotFoundError(
                "Clé publique existante mais clé privée absente. "
                "Refus de générer une nouvelle identité."
            )

    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    _ecrire_fichier(
        private_path,
        _private_pem(private_key),
        0o600,
    )

    _ecrire_fichier(
        public_path,
        _public_pem(public_key),
        0o644,
    )

    return private_path, public_path


def ensure_keys(
    private_path=PRIVATE_KEY_PATH,
    public_path=PUBLIC_KEY_PATH,
):
    return generate_keypair(
        private_path=private_path,
        public_path=public_path,
        force=False,
    )


def load_private_key(path=PRIVATE_KEY_PATH):
    """Charge la clé privée et contrôle la cohérence de la paire."""
    ensure_keys(path, PUBLIC_KEY_PATH)
    return _charger_cle_privee(path)


def load_public_key_hex_from_file(path=PUBLIC_KEY_PATH):
    """Charge une clé publique PEM et retourne son hexadécimal."""
    public_key = _charger_cle_publique(path)
    return _public_raw(public_key).hex()


def public_key_hex_from_private(private_key):
    return _public_raw(private_key.public_key()).hex()


def sign_payload(payload_obj, private_path=PRIVATE_KEY_PATH):
    """Signe le hash SHA-256 d'un objet JSON."""
    private_key = load_private_key(private_path)
    payload_hash = sha256_hex(payload_obj)

    signature = private_key.sign(
        payload_hash.encode("ascii")
    ).hex()

    return {
        "payload_hash": payload_hash,
        "signature_ed25519": signature,
        "public_key_hex": public_key_hex_from_private(private_key),
        "algorithm": "Ed25519",
        "timestamp_signature_utc": datetime.now(
            timezone.utc
        ).isoformat(),
    }


def verify_signature(payload_hash, signature_hex, public_key_hex):
    """Vérifie une signature Ed25519."""

    if not all(
        isinstance(value, str)
        for value in (
            payload_hash,
            signature_hex,
            public_key_hex,
        )
    ):
        return False

    try:
        public_key = Ed25519PublicKey.from_public_bytes(
            bytes.fromhex(public_key_hex)
        )

        signature = bytes.fromhex(signature_hex)

        public_key.verify(
            signature,
            payload_hash.encode("ascii"),
        )

        return True

    except (
        InvalidSignature,
        ValueError,
        TypeError,
        UnicodeEncodeError,
    ):
        return False


def _report_payload(rapport):
    """
    Retourne le rapport complet à signer.

    Seuls sha256_resultats et certificat sont exclus :
    ils contiennent respectivement le hash et la signature.
    """

    if not isinstance(rapport, dict):
        raise TypeError("Le rapport doit être un dictionnaire.")

    payload = dict(rapport)

    payload.pop("sha256_resultats", None)
    payload.pop("certificat", None)

    canonical_json(payload)

    return payload


def sign_rapport(rapport_dict, private_path=PRIVATE_KEY_PATH):
    """Signe l'intégralité du rapport."""

    if not isinstance(rapport_dict, dict):
        raise TypeError("rapport_dict doit être un dictionnaire.")

    rapport_dict.pop("sha256_resultats", None)
    rapport_dict.pop("certificat", None)

    payload = _report_payload(rapport_dict)
    cert = sign_payload(payload, private_path)

    rapport_dict["sha256_resultats"] = cert["payload_hash"]
    rapport_dict["certificat"] = cert

    return rapport_dict


def main():
    parser = argparse.ArgumentParser(
        description="Gestion des clés Ed25519 Yous AI."
    )

    parser.add_argument(
        "--generate-keys",
        action="store_true",
    )

    parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "Remplace la paire de clés. "
            "Les anciens rapports ne seront plus vérifiables "
            "avec la nouvelle clé publique."
        ),
    )

    args = parser.parse_args()

    if args.generate_keys:
        private_path, public_path = generate_keypair(
            force=args.force
        )

        print(f"[OK] Clé privée : {private_path}")
        print(f"[OK] Clé publique : {public_path}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()