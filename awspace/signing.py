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


_P256_SPKI_PREFIX = bytes.fromhex(
    "3059301306072a8648ce3d020106082a8648ce3d030107034200"
)
_P256_POINT_BYTES = 65
ROTATE_INTENT = "rotate"


def _der_int(val: bytes) -> bytes:
    """Encode an unsigned big-endian integer as an ASN.1 DER INTEGER."""
    stripped = val.lstrip(b"\x00") or b"\x00"
    if stripped[0] & 0x80:
        stripped = b"\x00" + stripped
    return bytes([0x02, len(stripped)]) + stripped


def _raw_rs_to_der(raw_sig: bytes) -> bytes:
    """Convert raw 64-byte ``r || s`` ECDSA signature to ASN.1 DER."""
    if len(raw_sig) != 64:
        raise ValueError("raw P-256 signature must be exactly 64 bytes")
    body = _der_int(raw_sig[:32]) + _der_int(raw_sig[32:])
    return bytes([0x30, len(body)]) + body


def _uncompressed_point_to_spki_pem(raw_pub: bytes) -> bytes:
    """Wrap a 65-byte uncompressed X9.62 P-256 point into a PEM SubjectPublicKeyInfo."""
    if len(raw_pub) != _P256_POINT_BYTES or raw_pub[0] != 0x04:
        raise ValueError("public key must be a 65-byte uncompressed P-256 point (0x04 || X || Y)")
    der = _P256_SPKI_PREFIX + raw_pub
    b64 = base64.b64encode(der).decode("ascii")
    lines = [b64[i : i + 64] for i in range(0, len(b64), 64)]
    return ("-----BEGIN PUBLIC KEY-----\n" + "\n".join(lines) + "\n-----END PUBLIC KEY-----\n").encode("ascii")


def _verify_bytes_openssl(raw_pub: bytes, message: bytes, raw_sig: bytes) -> bool:
    openssl = shutil.which("openssl")
    if not openssl:
        raise RuntimeError("Neither `cryptography` nor `openssl` is available for P-256 verification")
    pub_pem = _uncompressed_point_to_spki_pem(raw_pub)
    der_sig = _raw_rs_to_der(raw_sig)
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        pub_path = td_path / "pub.pem"
        msg_path = td_path / "msg.bin"
        sig_path = td_path / "sig.der"
        pub_path.write_bytes(pub_pem)
        msg_path.write_bytes(message)
        sig_path.write_bytes(der_sig)
        proc = subprocess.run(
            [openssl, "dgst", "-sha256", "-verify", str(pub_path), "-signature", str(sig_path), str(msg_path)],
            capture_output=True,
            stdin=subprocess.DEVNULL,
        )
        return proc.returncode == 0


def verify_bytes(
    pubkey_b64: str,
    message: bytes,
    sig_b64: str,
    *,
    _force_openssl: bool = False,
) -> bool:
    """Verify raw 64-byte ``r || s`` P-256 SHA-256 signature (padded base64) over ``message``."""
    try:
        raw_pub = base64.b64decode(pubkey_b64 or "", validate=True)
        raw_sig = base64.b64decode(sig_b64 or "", validate=True)
    except Exception:  # noqa: BLE001
        return False
    if len(raw_pub) != _P256_POINT_BYTES or raw_pub[0] != 0x04 or len(raw_sig) != 64:
        return False
    if not _force_openssl:
        try:
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.hazmat.primitives.asymmetric import utils as asym_utils
        except ImportError:
            pass
        else:
            try:
                pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw_pub)
                r = int.from_bytes(raw_sig[:32], "big")
                s = int.from_bytes(raw_sig[32:], "big")
                der_sig = asym_utils.encode_dss_signature(r, s)
                pub.verify(der_sig, message, ec.ECDSA(hashes.SHA256()))
                return True
            except InvalidSignature:
                return False
            except Exception:  # noqa: BLE001
                return False
    try:
        return _verify_bytes_openssl(raw_pub, message, raw_sig)
    except Exception:  # noqa: BLE001
        return False


def verify_space_doc(
    envelope: Dict[str, Any],
    *,
    expected_handle: Optional[str] = None,
    max_clock_skew_s: int = 300,
    now: Optional[int] = None,
    _force_openssl: bool = False,
) -> Dict[str, Any]:
    """Verify a signed ``space.json`` v1 envelope offline (P-256 SHA-256 over ``aitherspace.v1.``)."""
    def fail(msg: str) -> Dict[str, Any]:
        return {
            "valid": False,
            "error": msg,
            "handle": "",
            "pubkey": "",
            "anon_handle": "",
            "issued_at": 0,
            "config": {},
        }
    if not isinstance(envelope, dict):
        return fail("envelope must be a JSON object")
    if envelope.get("v") != 1:
        return fail(f"unsupported envelope version: {envelope.get('v')!r}")

    payload_b64 = envelope.get("payload")
    sig_b64 = envelope.get("sig")
    pubkey_b64 = envelope.get("pubkey")
    if not isinstance(payload_b64, str) or not payload_b64:
        return fail("missing payload")
    if not isinstance(sig_b64, str) or not sig_b64:
        return fail("missing signature (unsigned space.json)")
    if not isinstance(pubkey_b64, str) or not pubkey_b64:
        return fail("missing pubkey")

    try:
        raw_pub = base64.b64decode(pubkey_b64, validate=True)
    except Exception:  # noqa: BLE001
        return fail("invalid base64 pubkey")
    if len(raw_pub) != _P256_POINT_BYTES or raw_pub[0] != 0x04:
        return fail("pubkey must be a 65-byte uncompressed P-256 point")

    try:
        raw_sig = base64.b64decode(sig_b64, validate=True)
    except Exception:  # noqa: BLE001
        return fail("invalid base64 signature")
    if len(raw_sig) != 64:
        return fail("signature must be raw 64-byte r||s")

    if not verify_bytes(pubkey_b64, SIGN_PREFIX + payload_b64.encode("ascii"), sig_b64, _force_openssl=_force_openssl):
        return fail("P-256 signature verification failed")

    try:
        raw_doc = base64.b64decode(payload_b64, validate=True)
        inner = json.loads(raw_doc.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return fail("invalid base64/JSON payload")

    if not isinstance(inner, dict) or inner.get("v") != 1:
        return fail("inner document must be a v1 JSON object")
    if inner.get("pubkey") != pubkey_b64:
        return fail("inner pubkey does not match envelope pubkey")

    handle = inner.get("handle")
    if not isinstance(handle, str) or not handle.strip():
        return fail("inner handle must be a non-empty string")
    if expected_handle and handle != expected_handle:
        return fail(f"handle mismatch: expected {expected_handle!r}, got {handle!r}")

    issued_at = inner.get("issued_at")
    if isinstance(issued_at, bool) or not isinstance(issued_at, int) or issued_at <= 0:
        return fail("inner issued_at must be a positive integer")
    cur_now = int(now if now is not None else time.time())
    if max_clock_skew_s >= 0 and issued_at > cur_now + max_clock_skew_s:
        return fail("inner issued_at exceeds allowed clock skew")

    config = inner.get("config")
    if not isinstance(config, dict):
        return fail("inner config must be a JSON object")

    return {
        "valid": True,
        "error": "",
        "handle": handle,
        "pubkey": pubkey_b64,
        "anon_handle": derive_anon_handle(pubkey_b64),
        "issued_at": issued_at,
        "config": config,
    }


def sign_rotate_intent(
    *,
    handle: str,
    recovery_key_path: Path,
    new_pubkey_b64: str,
    issued_at: Optional[int] = None,
) -> Dict[str, Any]:
    """Build a Genesis ``/api/anon-space/rotate`` v1 intent envelope signed by the recovery key."""
    clean_handle = (handle or "").strip()
    if not clean_handle:
        raise ValueError("handle is required for key rotation")
    raw_new = base64.b64decode(new_pubkey_b64 or "", validate=True)
    if len(raw_new) != _P256_POINT_BYTES or raw_new[0] != 0x04:
        raise ValueError("new_pubkey_b64 must be a 65-byte uncompressed P-256 point")

    recovery_pub = load_pubkey_b64(recovery_key_path)
    if new_pubkey_b64 == recovery_pub:
        raise ValueError("recovery key cannot nominate itself as the new primary signing key")

    inner = {
        "v": 1,
        "typ": ROTATE_INTENT,
        "handle": clean_handle,
        "pubkey": recovery_pub,
        "new_pubkey": new_pubkey_b64,
        "issued_at": int(issued_at if issued_at is not None else time.time()),
    }
    raw_bytes = json.dumps(inner, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    payload_b64 = base64.b64encode(raw_bytes).decode("ascii")
    sig_b64 = sign_bytes(recovery_key_path, SIGN_PREFIX + payload_b64.encode("ascii"))
    return {
        "v": 1,
        "payload": payload_b64,
        "sig": sig_b64,
        "pubkey": recovery_pub,
    }
