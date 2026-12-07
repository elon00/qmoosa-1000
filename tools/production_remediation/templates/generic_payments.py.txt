"""Payment operations remain unavailable until a real settlement verifier exists.

A transaction identifier, a hash, or a locally signed assertion is not evidence
of payment. No invoice is advertised as payable and no resource is unlocked.
"""


class X402BazaarProtocol:
    def __init__(self, treasury_address: str | None = None):
        self.treasury_address = treasury_address
        self.invoices: dict = {}

    def issue_payment_challenge(self, resource_uri: str, price_tokens: float, chain_id: int = 1) -> dict:
        return {
            "status": 503,
            "error": "SETTLEMENT_VERIFIER_NOT_CONFIGURED",
            "resource": resource_uri,
            "payment_enabled": False,
        }

    def verify_payment_proof(self, challenge_id: str, tx_hash: str, payer_address: str) -> bool:
        """Reject every claim until chain/asset/amount/recipient/finality are verified."""
        return False
