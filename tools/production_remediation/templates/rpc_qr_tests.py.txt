"""Actual local HTTP transport and payment-URI adversarial unit tests.

The loopback server is a test fixture. These tests do not claim a live QuickNode
connection, public-chain settlement, wallet authorization or model-provider use.
"""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from qmoosa_core.agentic_chatbots import AgenticChatbotOrchestrator
from qmoosa_core.multiwallet_qr import MultiwalletQRGateway
from qmoosa_core.quicknode_rpc import QuickNodeProvider, RPCUnavailable


@pytest.fixture
def rpc_server():
    servers = []

    def start(mode="valid"):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                method = request["method"]
                result = {"eth_chainId": "0x1", "eth_blockNumber": "0x2a",
                          "getGenesisHash": "unit-test-genesis", "getSlot": 42}.get(method)
                if mode == "wrong-chain" and method == "eth_chainId":
                    result = "0x2"
                response = {"jsonrpc": "2.0", "id": request["id"], "result": result}
                if mode == "wrong-id":
                    response["id"] += 1
                if mode == "rpc-error":
                    response = {"jsonrpc": "2.0", "id": request["id"], "error": {"code": -32000}}
                body = json.dumps(response).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        servers.append((server, thread))
        return f"http://127.0.0.1:{server.server_port}"

    yield start
    for server, thread in servers:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_real_http_transport_returns_received_rpc_result(rpc_server):
    client = QuickNodeProvider(rpc_server(), expected_chain_id=1)
    response = asyncio.run(client.execute_request("eth_blockNumber", []))
    assert response["result"] == "0x2a"
    assert client.is_healthy is True


@pytest.mark.parametrize("mode", ["wrong-chain", "wrong-id", "rpc-error"])
def test_rpc_rejects_wrong_chain_mismatched_id_and_remote_errors(rpc_server, mode):
    client = QuickNodeProvider(rpc_server(mode), expected_chain_id=1)
    with pytest.raises(RPCUnavailable):
        asyncio.run(client.execute_request("eth_blockNumber", []))
    assert client.is_healthy is False


def test_fallback_is_explicit_and_must_match_the_same_chain(rpc_server):
    client = QuickNodeProvider(rpc_server("wrong-chain"), rpc_server(), expected_chain_id=1)
    assert asyncio.run(client.execute_request("eth_blockNumber", []))["result"] == "0x2a"


def test_rpc_requires_configuration_and_refuses_transaction_submission(monkeypatch, rpc_server):
    monkeypatch.delenv("QUICKNODE_RPC_URL", raising=False)
    with pytest.raises(RPCUnavailable):
        asyncio.run(QuickNodeProvider().execute_request("eth_blockNumber", []))
    client = QuickNodeProvider(rpc_server(), expected_chain_id=1)
    with pytest.raises(ValueError):
        asyncio.run(client.execute_request("eth_sendRawTransaction", ["forged"]))
    with pytest.raises(RPCUnavailable):
        asyncio.run(QuickNodeProvider(rpc_server()).execute_request("eth_blockNumber", []))
    with pytest.raises(ValueError):
        QuickNodeProvider("http://example.invalid")


def test_solana_rpc_pins_genesis_identity(rpc_server):
    client = QuickNodeProvider(rpc_server(), expected_genesis_hash="unit-test-genesis")
    assert asyncio.run(client.execute_request("getSlot", [], chain="solana"))["result"] == 42
    wrong = QuickNodeProvider(rpc_server(), expected_genesis_hash="different-genesis")
    with pytest.raises(RPCUnavailable):
        asyncio.run(wrong.execute_request("getSlot", [], chain="solana"))


def test_model_backend_absence_never_fabricates_an_audit():
    client = AgenticChatbotOrchestrator()
    with pytest.raises(RuntimeError):
        client.dispatch_prompt("Audit this")
    assert client.session_history == []
    configured = AgenticChatbotOrchestrator(model_client=SimpleNamespace(generate=lambda prompt, role: "model text"))
    result = configured.dispatch_prompt("Inspect unit-test input")
    assert result["status"] == "UNVERIFIED_MODEL_OUTPUT"
    assert "audit_passed" not in result
    assert "tokens_consumed" not in result


@pytest.mark.parametrize("network,chain_id", [("ethereum", 1), ("base", 8453), ("polygon", 137), ("arbitrum", 42161), ("optimism", 10)])
def test_native_evm_uri_binds_network_and_exact_atomic_amount(network, chain_id):
    recipient = "0x" + "1" * 40
    uri = MultiwalletQRGateway.generate_qr_payment_uri(network, recipient, "1.5")
    assert uri == f"ethereum:{recipient}@{chain_id}?value=1500000000000000000"


def test_erc20_uri_uses_verified_token_precision_instead_of_assuming_18():
    recipient, contract = "0x" + "1" * 40, "0x" + "2" * 40
    uri = MultiwalletQRGateway.generate_qr_payment_uri("arbitrum", recipient, "1.5", contract, token_decimals=6)
    assert uri == f"ethereum:{contract}@42161/transfer?address={recipient}&uint256=1500000"
    with pytest.raises(ValueError):
        MultiwalletQRGateway.generate_qr_payment_uri("ethereum", recipient, "1", contract)
    with pytest.raises(ValueError):
        MultiwalletQRGateway.generate_qr_payment_uri("arbitrum", recipient, "1", chain_id=1)


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "-1", "0", "0.0000000000000000001", "1e100000", "1e-100000"])
def test_evm_uri_rejects_nonfinite_out_of_range_and_sub_wei_amounts(amount):
    with pytest.raises(ValueError):
        MultiwalletQRGateway.generate_qr_payment_uri("ethereum", "0x" + "1" * 40, amount)


def test_solana_uri_checks_public_key_and_native_or_spl_precision():
    recipient = "11111111111111111111111111111111"
    uri = MultiwalletQRGateway.generate_qr_payment_uri("solana", recipient, "0.000000001")
    assert uri.startswith(f"solana:{recipient}?")
    assert parse_qs(urlsplit(uri).query)["amount"] == ["0.000000001"]
    with pytest.raises(ValueError):
        MultiwalletQRGateway.generate_qr_payment_uri("solana", "SolAddr", "1")
    with pytest.raises(ValueError):
        MultiwalletQRGateway.generate_qr_payment_uri("solana", recipient, "0.0000000001")
    with pytest.raises(ValueError):
        MultiwalletQRGateway.generate_qr_payment_uri("solana", recipient, "1", recipient)


def test_unsupported_networks_do_not_emit_invented_payment_schemes():
    with pytest.raises(ValueError):
        MultiwalletQRGateway.generate_qr_payment_uri("unconfigured-chain", "recipient", "1")
