"""P-256 ECDSA signing for AitherSpaces `space.json` v1 envelopes.

Produces envelopes verified verbatim by `lib.social.space_doc.verify_space_doc`
and `anon_identity.verify_pop`:
- Key: ECDSA P-256 (SECP256R1), 65-byte uncompressed X9.62 public point
- Pubkey encoding: standard padded base64
- Signed message: ``b"aitherspace.v1." + payload_b64.encode("ascii")``
- Signature encoding: raw 64-byte ``r || s`` (NOT DER), standard padded base64
- Derived anonymous handle: ``"s-" + sha256(raw_pubkey_bytes).hexdigest()[:16]``

Uses ``cryptography`` when installed; falls back to the ``openssl`` CLI so
``awspace`` remains usable with zero Python dependencies.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

SIGN_PREFIX = b"aitherspace.v1."
DEFAULT_KEY_PATH = Path.home() / ".aither" / "space.key"


def derive_anon_handle(pubkey_b64: str) -> str:
    """Derive the canonical ``s-<16hex>`` anonymous handle from a padded-b64 P-256 pubkey."""
    raw = base64.b64decode(pubkey_b64, validate=True)
    return "s-" + hashlib.sha256(raw).hexdigest()[:16]


def _der_sig_to_raw_rs(der: bytes) -> bytes:
    """Parse an ASN.1 DER ECDSA signature into raw 64-byte ``r || s``."""
    if len(der) < 8 or der[0] != 0x30:
        raise ValueError("invalid DER signature sequence")
    idx = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)
    if der[idx] != 0x02:
        raise ValueError("invalid DER r integer")
    r_len = der[idx + 1]
    r_bytes = der[idx + 2 : idx + 2 + r_len]
    idx = idx + 2 + r_len
    if der[idx] != 0x02:
        raise ValueError("invalid DER s integer")
    s_len = der[idx + 1]
    s_bytes = der[idx + 2 : idx + 2 + s_len]
    r = int.from_bytes(r_bytes, "big")
    s = int.from_bytes(s_bytes, "big")
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def _extract_uncompressed_pub_from_der_spki(spki_der: bytes) -> bytes:
    """Extract the 65-byte uncompressed P-256 point from a DER SubjectPublicKeyInfo."""
    # For P-256 SPKI, the trailing 65 bytes start with 0x04.
    if len(spki_der) >= 65 and spki_der[-65] == 0x04:
        return spki_der[-65:]
    raise ValueError("could not locate 65-byte uncompressed P-256 point in SPKI")


def generate_keypair(key_path: Path = DEFAULT_KEY_PATH, *, force: bool = False) -> Tuple[Path, str]:
    """Generate a P-256 PEM private key at ``key_path`` (mode 0600) and return ``(path, pubkey_b64)``."""
    key_path = Path(key_path)
    if key_path.exists() and not force:
        return key_path, load_pubkey_b64(key_path)

    key_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        priv = ec.generate_private_key(ec.SECP256R1())
        pem = priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        raw_pub = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        )
        key_path.write_bytes(pem)
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
        return key_path, base64.b64encode(raw_pub).decode("ascii")
    except ImportError:
        openssl = shutil.which("openssl")
        if not openssl:
            raise RuntimeError("Neither `cryptography` nor `openssl` is available for P-256 signing")
        subprocess.run(
            [openssl, "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(key_path)],
            check=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
        )
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
        return key_path, load_pubkey_b64(key_path)


def load_pubkey_b64(key_path: Path = DEFAULT_KEY_PATH) -> str:
    """Read the 65-byte uncompressed P-256 public key as standard padded base64."""
    key_path = Path(key_path)
    try:
        from cryptography.hazmat.primitives import serialization

        priv = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        raw_pub = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        )
        return base64.b64encode(raw_pub).decode("ascii")
    except ImportError:
        openssl = shutil.which("openssl")
        if not openssl:
            raise RuntimeError("Neither `cryptography` nor `openssl` is available")
        proc = subprocess.run(
            [openssl, "pkey", "-in", str(key_path), "-pubout", "-outform", "DER"],
            check=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
        )
        raw_pub = _extract_uncompressed_pub_from_der_spki(proc.stdout)
        return base64.b64encode(raw_pub).decode("ascii")


def sign_bytes(key_path: Path, message: bytes) -> str:
    """Sign ``message`` with P-256 SHA-256 and return raw 64-byte ``r||s`` as standard padded base64."""
    key_path = Path(key_path)
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric import utils as asym_utils

        priv = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        der_sig = priv.sign(message, ec.ECDSA(hashes.SHA256()))
        r, s = asym_utils.decode_dss_signature(der_sig)
        raw_sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        return base64.b64encode(raw_sig).decode("ascii")
    except ImportError:
        openssl = shutil.which("openssl")
        if not openssl:
            raise RuntimeError("Neither `cryptography` nor `openssl` is available")
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(message)
            msg_path = Path(tf.name)
        try:
            proc = subprocess.run(
                [openssl, "dgst", "-sha256", "-sign", str(key_path), str(msg_path)],
                check=True,
                capture_output=True,
                stdin=subprocess.DEVNULL,
            )
            raw_sig = _der_sig_to_raw_rs(proc.stdout)
            return base64.b64encode(raw_sig).decode("ascii")
        finally:
            msg_path.unlink(missing_ok=True)


def sign_space_doc(
    *,
    handle: str,
    config: Dict[str, Any],
    key_path: Path = DEFAULT_KEY_PATH,
    issued_at: Optional[int] = None,
) -> Dict[str, Any]:
    """Build and sign a ``space.json`` v1 envelope verified by ``space_doc.verify_space_doc``."""
    pubkey_b64 = load_pubkey_b64(key_path)
    inner_doc = {
        "v": 1,
        "handle": handle,
        "pubkey": pubkey_b64,
        "issued_at": int(issued_at if issued_at is not None else time.time()),
        "config": config,
    }
    raw_bytes = json.dumps(inner_doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    payload_b64 = base64.b64encode(raw_bytes).decode("ascii")
    sig_b64 = sign_bytes(key_path, SIGN_PREFIX + payload_b64.encode("ascii"))
    return {
        "v": 1,
        "payload": payload_b64,
        "sig": sig_b64,
        "pubkey": pubkey_b64,
    }
