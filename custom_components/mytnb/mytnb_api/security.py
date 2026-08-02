"""myTNB request encryption helpers."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

class MyTNBSecurityError(RuntimeError):
    """Raised when the current-app request wrapper cannot be built."""


def get_encrypted_request(payload: Any, *, public_key_xml: str | None = None) -> dict[str, dict[str, str]]:
    """Return the current myTNB encrypted request wrapper.

    This ports `myTNB.Core.Security.APISecurityManager.GetEncryptedRequest`:
    serialize the payload as JSON, AES-CBC encrypt it with a fresh key/IV, RSA
    encrypt the AES key, then wrap the base64 values under `dt`.
    """

    key = os.urandom(32)
    iv = os.urandom(16)
    json_payload = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return {
        "dt": {
            "ae": base64.b64encode(_aes_cbc_pkcs7_encrypt(json_payload, key, iv)).decode("ascii"),
            "ak": base64.b64encode(_rsa_oaep_sha1_encrypt(key, public_key_xml)).decode("ascii"),
            "av": base64.b64encode(iv).decode("ascii"),
        }
    }


def load_default_public_key_xml() -> str:
    override = os.getenv("MYTNB_PUBLIC_KEY_PATH")
    if override:
        key_path = Path(override)
        try:
            return key_path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise MyTNBSecurityError(
                "myTNB public key resource not found; set MYTNB_PUBLIC_KEY_PATH or pass public_key_xml"
            ) from exc
    raise MyTNBSecurityError("myTNB public key XML is required; set MYTNB_PUBLIC_KEY_PATH or pass public_key_xml")


def _aes_cbc_pkcs7_encrypt(data: bytes, key: bytes, iv: bytes) -> bytes:
    pad_len = 16 - (len(data) % 16)
    padded = data + bytes([pad_len]) * pad_len
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return encryptor.update(padded) + encryptor.finalize()


def _rsa_oaep_sha1_encrypt(data: bytes, public_key_xml: str | None) -> bytes:
    return _load_public_key(public_key_xml).encrypt(
        data,
        padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA1()), algorithm=hashes.SHA1(), label=None),
    )


def _load_public_key(public_key_xml: str | None) -> rsa.RSAPublicKey:
    xml = public_key_xml or load_default_public_key_xml()
    try:
        root = ElementTree.fromstring(xml)
        modulus = int.from_bytes(base64.b64decode(root.findtext("Modulus") or ""), "big")
        exponent = int.from_bytes(base64.b64decode(root.findtext("Exponent") or ""), "big")
    except Exception as exc:
        raise MyTNBSecurityError("invalid myTNB RSA public key XML") from exc
    return rsa.RSAPublicNumbers(exponent, modulus).public_key()
