"""Read-only JSON-RPC with configured endpoints and pinned chain identity.

No endpoint, block height, health result, fallback provider or gas price is
invented. This client does not implement WebSocket reorgs, Streams or Webhooks.
"""
import asyncio
import ipaddress
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request

EVM_METHODS = {
    "eth_chainId", "eth_blockNumber", "eth_getBalance", "eth_getCode",
    "eth_getTransactionReceipt", "eth_getTransactionByHash", "eth_getLogs", "eth_call",
}
SOLANA_METHODS = {
    "getGenesisHash", "getHealth", "getSlot", "getBlockHeight", "getBalance",
    "getLatestBlockhash", "getTransaction", "getSignatureStatuses",
}
EVM_CHAINS = {"ethereum", "evm", "arbitrum", "base", "optimism", "polygon"}
MAX_RESPONSE_BYTES = 1024 * 1024


class RPCUnavailable(RuntimeError):
    pass


def _endpoint(value: str) -> str:
    parsed = urllib.parse.urlsplit(value)
    local_http = False
    if parsed.scheme == "http" and parsed.hostname:
        try:
            local_http = ipaddress.ip_address(parsed.hostname).is_loopback
        except ValueError:
            pass
    if (parsed.scheme != "https" and not local_http) or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("RPC endpoints require HTTPS; HTTP is allowed only for literal loopback test servers")
    return value


class QuickNodeProvider:
    def __init__(self, endpoint_url: str | None = None, fallback_url: str | None = None,
                 *, expected_chain_id: int | None = None, expected_genesis_hash: str | None = None,
                 timeout: float = 10):
        configured = endpoint_url or os.getenv("QUICKNODE_RPC_URL")
        self.endpoint_url = _endpoint(configured) if configured else None
        self.fallback_url = _endpoint(fallback_url) if fallback_url else None
        if expected_chain_id is not None and (type(expected_chain_id) is not int or expected_chain_id <= 0):
            raise ValueError("Expected chain ID must be a positive integer")
        if not 0 < timeout <= 30:
            raise ValueError("RPC timeout must be between zero and 30 seconds")
        self.expected_chain_id = expected_chain_id
        self.expected_genesis_hash = expected_genesis_hash
        self.timeout = timeout
        self.is_healthy = False

    def _rpc(self, url: str, method: str, params: list) -> dict:
        request_id = secrets.randbelow(2**53 - 1) + 1
        body = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}).encode()
        request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            content = response.read(MAX_RESPONSE_BYTES + 1)
        if len(content) > MAX_RESPONSE_BYTES:
            raise ValueError("RPC response exceeded size limit")
        data = json.loads(content)
        if (not isinstance(data, dict) or data.get("jsonrpc") != "2.0"
                or type(data.get("id")) is not int or data["id"] != request_id
                or "error" in data or "result" not in data):
            raise ValueError("Invalid or unsuccessful JSON-RPC response")
        return data

    def _execute(self, method: str, params: list, chain: str) -> dict:
        if not self.endpoint_url:
            raise RPCUnavailable("No RPC endpoint is configured")
        if not isinstance(params, list):
            raise TypeError("RPC params must be a list")
        if chain in EVM_CHAINS:
            if method not in EVM_METHODS:
                raise ValueError("RPC method is outside the read-only allowlist")
            if self.expected_chain_id is None:
                raise RPCUnavailable("Configure the expected EVM chain ID")
            probe = "eth_chainId"
        elif chain == "solana":
            if method not in SOLANA_METHODS:
                raise ValueError("RPC method is outside the read-only allowlist")
            if not self.expected_genesis_hash:
                raise RPCUnavailable("Configure the expected Solana genesis hash")
            probe = "getGenesisHash"
        else:
            raise ValueError("This chain requires a separate native adapter")
        self.is_healthy = False
        for url in [self.endpoint_url, self.fallback_url]:
            if url is None:
                continue
            try:
                identity = self._rpc(url, probe, [])
                if probe == "eth_chainId":
                    value = identity["result"]
                    if not isinstance(value, str) or not value.startswith("0x") or int(value, 16) != self.expected_chain_id:
                        raise ValueError("RPC chain identity mismatch")
                elif identity["result"] != self.expected_genesis_hash:
                    raise ValueError("RPC genesis identity mismatch")
                result = identity if method == probe else self._rpc(url, method, params)
                self.is_healthy = True
                return result
            except (OSError, ValueError, TypeError, KeyError):
                continue
        raise RPCUnavailable("Configured endpoints failed transport, response or chain-identity validation") from None

    async def execute_request(self, method: str, params: list, chain: str = "ethereum") -> dict:
        return await asyncio.to_thread(self._execute, method, params, chain.lower())
