"""Executed unit regressions; these tests do not certify a production deployment."""
import copy
import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest

from qmoosa_core.conway import ConwayAutomaton
from qmoosa_core.multiwallet_qr import MultiwalletQRGateway
from qmoosa_core.pqc import PQCHybridEngine
from qmoosa_core.raven_rsi import RavenRSIArbiter
from qmoosa_core.rea_analysis import REAInspector
from qmoosa_core.tokenomics_launchpad import SustainableTokenomicsEngine
from qmoosa_core.x402_bazaar import X402BazaarProtocol


@pytest.fixture
def signer():
    return PQCHybridEngine("unit-test-key")


def test_real_mlkem_peer_roundtrip_and_sizes(signer):
    recipient = PQCHybridEngine("recipient")
    public_key = recipient.public_key_bytes()
    ciphertext, secret = signer.encapsulate_kem(public_key)
    assert len(public_key) == 1184
    assert len(ciphertext) == 1088
    assert len(secret) == 32
    assert recipient.decapsulate_kem(ciphertext) == secret


def test_mlkem_wrong_key_and_corrupted_ciphertext_do_not_recover_secret(signer):
    ciphertext, secret = signer.encapsulate_kem(signer.public_key_bytes())
    corrupted = bytes([ciphertext[0] ^ 1]) + ciphertext[1:]
    assert signer.decapsulate_kem(corrupted) != secret
    assert PQCHybridEngine("wrong-key").decapsulate_kem(ciphertext) != secret


@pytest.mark.parametrize("key", [b"", b"x" * 32, b"x" * 1183, b"x" * 1185])
def test_mlkem_rejects_wrong_public_key_lengths(signer, key):
    with pytest.raises(ValueError):
        signer.encapsulate_kem(key)


@pytest.mark.parametrize("ciphertext", [b"", b"x" * 64, b"x" * 1087, b"x" * 1089])
def test_mlkem_rejects_wrong_ciphertext_lengths(signer, ciphertext):
    with pytest.raises(ValueError):
        signer.decapsulate_kem(ciphertext)


def test_hybrid_verifies_both_real_signatures_under_pinned_peer_keys(signer):
    message = b"real hybrid signature regression"
    signed = signer.sign_hybrid(message)
    peer = PQCHybridEngine("other-key")
    assert len(bytes.fromhex(signer.public_keys()["quantum_lattice_dsa"])) == 1952
    assert len(bytes.fromhex(signed["quantum_lattice_dsa"])) == 3309
    assert signer.verify_hybrid(message, signed)
    assert not peer.verify_hybrid(message, signed)
    assert peer.verify_hybrid(message, signed, trusted_public_keys=signer.public_keys())
    assert not signer.verify_hybrid(b"altered message", signed)


@pytest.mark.parametrize("field", ["classical_ecdsa", "quantum_lattice_dsa"])
def test_hybrid_rejects_corruption_of_either_signature(signer, field):
    signed = signer.sign_hybrid(b"bound message")
    signature = bytes.fromhex(signed[field])
    signed[field] = (bytes([signature[0] ^ 1]) + signature[1:]).hex()
    assert not signer.verify_hybrid(b"bound message", signed)


@pytest.mark.parametrize("field", ["classical_ecdsa", "quantum_lattice_dsa"])
def test_hybrid_rejects_missing_or_hash_sized_signature(signer, field):
    signed = signer.sign_hybrid(b"bound message")
    missing = copy.deepcopy(signed)
    del missing[field]
    assert not signer.verify_hybrid(b"bound message", missing)
    signed[field] = "aa" * 32
    assert not signer.verify_hybrid(b"bound message", signed)


@pytest.mark.parametrize("field,value", [
    ("standard", "HMAC-IS-NOT-ML-DSA"),
    ("key_identity", "attacker"),
    ("timestamp", 0),
    ("timestamp", True),
])
def test_hybrid_binds_algorithm_identity_and_timestamp(signer, field, value):
    signed = signer.sign_hybrid(b"bound metadata")
    signed[field] = value
    assert not signer.verify_hybrid(b"bound metadata", signed)


def test_payment_backend_absence_never_advertises_payable_invoice():
    bazaar = X402BazaarProtocol()
    result = bazaar.issue_payment_challenge("/unit-test-resource", 50)
    assert result["status"] == 503
    assert result["payment_enabled"] is False
    assert bazaar.invoices == {}


@pytest.mark.parametrize("tx_hash", ["0x" + "b" * 64, "a" * 64, "", None])
def test_hash_shaped_claims_never_unlock_resources(tx_hash):
    bazaar = X402BazaarProtocol()
    assert not bazaar.verify_payment_proof("invented-challenge", tx_hash, "invented-payer")
    assert bazaar.invoices == {}


def test_mint_budget_cannot_be_reopened_by_repeated_calls_or_burns():
    engine = SustainableTokenomicsEngine(initial_supply=1_000_000)
    assert engine.compute_capped_mint(30_000, 0) == 30_000
    assert engine.compute_capped_mint(30_000, 0) == 20_000
    assert engine.compute_capped_mint(1, 0) == 0
    engine.execute_burn(50_000)
    assert engine.compute_capped_mint(1, 0) == 0
    assert engine.compute_capped_mint(100_000, 1) == 42_500
    assert engine.compute_capped_mint(1, 1) == 0
    with pytest.raises(ValueError):
        engine.compute_capped_mint(1, 0)


def test_concurrent_requests_share_one_emission_budget():
    engine = SustainableTokenomicsEngine(initial_supply=1_000_000)
    with ThreadPoolExecutor(max_workers=8) as pool:
        minted = list(pool.map(lambda _: engine.compute_capped_mint(50_000, 0), range(16)))
    assert sum(minted) == 50_000


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), True])
def test_invalid_mint_and_burn_amounts_are_rejected(value):
    engine = SustainableTokenomicsEngine()
    with pytest.raises(ValueError):
        engine.compute_capped_mint(value, 0)
    with pytest.raises(ValueError):
        engine.compute_capped_mint(1, value)
    with pytest.raises(ValueError):
        engine.execute_burn(value)


def test_rsi_does_not_invent_measurements():
    report = RavenRSIArbiter().trigger_bounded_cycle("unit-test-subsystem")
    assert report["status"] == "BLOCKED_EXECUTOR_NOT_CONFIGURED"
    assert report["regression_detected"] is None
    assert "delta" not in report
    assert "optimized_metric" not in report


def test_rea_requires_real_bytes_and_reports_only_what_it_measures(tmp_path):
    with pytest.raises(FileNotFoundError):
        REAInspector.inspect_binary(str(tmp_path / "absent.bin"))
    artifact = tmp_path / "fixture.bin"
    artifact.write_bytes(b"abc")
    report = REAInspector.inspect_binary(str(artifact))
    assert report["sha256"] == hashlib.sha256(b"abc").hexdigest()
    assert report["size_bytes"] == 3
    assert report["production_ready"] is False
    assert report["disassembly_verdict"] == "NOT_PERFORMED"


def test_existing_conway_evolution_and_qr_encoding():
    conway = ConwayAutomaton(16, 16)
    conway.spawn_glider(1, 1)
    assert len(conway.evolve()) == 64
    assert conway.generation == 1
    address = "0x" + "1" * 40
    assert MultiwalletQRGateway.generate_qr_payment_uri("ethereum", address, 1.5).startswith(
        f"ethereum:{address}@1?value="
    )
