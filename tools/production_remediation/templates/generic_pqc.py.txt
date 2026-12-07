"""Real ML-KEM-768 and ECDSA P-256 + ML-DSA-65 primitives.

The caller must pin peer public keys. Signatures alone do not provide freshness,
payment settlement, certificate validation, or FIPS module certification.
"""
import json
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, mldsa, mlkem

STANDARD = "QMOOSA-ECDSA-P256-ML-DSA-65-v1"
FIELDS = {"standard", "key_identity", "timestamp", "classical_ecdsa", "quantum_lattice_dsa"}


class PQCHybridEngine:
    def __init__(self, key_identity: str = "qmoosa-pqc-root"):
        if not isinstance(key_identity, str) or not key_identity or len(key_identity) > 256:
            raise ValueError("A nonempty key identity of at most 256 characters is required")
        self.key_identity = key_identity
        self._kem = mlkem.MLKEM768PrivateKey.generate()
        self._dsa = mldsa.MLDSA65PrivateKey.generate()
        self._classical = ec.generate_private_key(ec.SECP256R1())

    def public_keys(self) -> dict:
        return {
            "key_identity": self.key_identity,
            "kem": self._kem.public_key().public_bytes_raw().hex(),
            "quantum_lattice_dsa": self._dsa.public_key().public_bytes_raw().hex(),
            "classical_ecdsa": self._classical.public_key().public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
            ).hex(),
        }

    def public_key_bytes(self) -> bytes:
        return self._kem.public_key().public_bytes_raw()

    def encapsulate_kem(self, remote_pubkey: bytes) -> tuple[bytes, bytes]:
        public_key = mlkem.MLKEM768PublicKey.from_public_bytes(remote_pubkey)
        shared_secret, ciphertext = public_key.encapsulate()
        return ciphertext, shared_secret

    def decapsulate_kem(self, encapsulated_ciphertext: bytes) -> bytes:
        return self._kem.decapsulate(encapsulated_ciphertext)

    @staticmethod
    def _transcript(message: bytes, identity: str, timestamp: int) -> bytes:
        if not isinstance(message, bytes):
            raise TypeError("Message must be bytes")
        header = json.dumps(
            {"standard": STANDARD, "key_identity": identity, "timestamp": timestamp},
            sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        ).encode("ascii")
        return b"QMOOSA/hybrid-signature/v1\0" + len(header).to_bytes(4, "big") + header + message

    def sign_hybrid(self, message: bytes) -> dict:
        timestamp = int(time.time())
        transcript = self._transcript(message, self.key_identity, timestamp)
        return {
            "standard": STANDARD,
            "key_identity": self.key_identity,
            "timestamp": timestamp,
            "classical_ecdsa": self._classical.sign(
                transcript, ec.ECDSA(hashes.SHA256())
            ).hex(),
            "quantum_lattice_dsa": self._dsa.sign(transcript).hex(),
        }

    def verify_hybrid(self, message: bytes, signature_payload: dict, *, trusted_public_keys: dict | None = None) -> bool:
        """Require both signatures under locally held or explicitly pinned keys."""
        if not isinstance(signature_payload, dict) or set(signature_payload) != FIELDS:
            return False
        keys = self.public_keys() if trusted_public_keys is None else trusted_public_keys
        try:
            identity = signature_payload["key_identity"]
            timestamp = signature_payload["timestamp"]
            if (
                signature_payload["standard"] != STANDARD
                or not isinstance(identity, str)
                or identity != keys["key_identity"]
                or type(timestamp) is not int
                or timestamp < 0
            ):
                return False
            transcript = self._transcript(message, identity, timestamp)
            classical_key = serialization.load_der_public_key(bytes.fromhex(keys["classical_ecdsa"]))
            if not isinstance(classical_key, ec.EllipticCurvePublicKey) or classical_key.curve.name != "secp256r1":
                return False
            classical_key.verify(
                bytes.fromhex(signature_payload["classical_ecdsa"]),
                transcript, ec.ECDSA(hashes.SHA256()),
            )
            lattice_key = mldsa.MLDSA65PublicKey.from_public_bytes(
                bytes.fromhex(keys["quantum_lattice_dsa"])
            )
            lattice_key.verify(bytes.fromhex(signature_payload["quantum_lattice_dsa"]), transcript)
        except (InvalidSignature, ValueError, TypeError, KeyError, AttributeError):
            return False
        return True
