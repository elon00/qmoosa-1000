"""Encode validated EVM and Solana payment instructions; never submit payments.

Token decimals must come from trusted chain-specific metadata. Wallet connection,
authorization and settlement are separate capabilities.
"""
import re
from decimal import Decimal, InvalidOperation, localcontext
from urllib.parse import quote, urlencode

from eth_utils import is_checksum_address

CHAIN_IDS = {"ethereum": 1, "base": 8453, "polygon": 137, "arbitrum": 42161, "optimism": 10}
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _amount(value) -> Decimal:
    if isinstance(value, bool):
        raise TypeError("Boolean values are not payment amounts")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Amount must be positive and finite") from exc
    if not number.is_finite() or number <= 0:
        raise ValueError("Amount must be positive and finite")
    if not -255 <= number.adjusted() <= 77:
        raise ValueError("Amount exceeds supported numeric bounds")
    return number


def _units(amount: Decimal, decimals: int, maximum: int) -> int:
    if type(decimals) is not int or not 0 <= decimals <= 255:
        raise ValueError("Token decimals must be an integer between zero and 255")
    with localcontext() as context:
        context.prec = 400
        scaled = amount * (Decimal(10) ** decimals)
        if scaled <= 0 or scaled != scaled.to_integral_value() or scaled > maximum:
            raise ValueError("Amount exceeds the supported range or atomic precision")
        return int(scaled)


def _evm_address(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        raise ValueError("Expected an EVM hexadecimal address")
    body = value[2:]
    if not (body == body.lower() or body == body.upper()) and not is_checksum_address(value):
        raise ValueError("Invalid mixed-case EVM address checksum")
    return value


def _solana_address(value: str) -> str:
    if not isinstance(value, str) or not 32 <= len(value) <= 44 or any(c not in BASE58 for c in value):
        raise ValueError("Expected a base58 Solana public key")
    integer = 0
    for character in value:
        integer = integer * 58 + BASE58.index(character)
    data = integer.to_bytes((integer.bit_length() + 7) // 8, "big")
    data = b"\0" * (len(value) - len(value.lstrip("1"))) + data
    if len(data) != 32:
        raise ValueError("Solana public keys must decode to exactly 32 bytes")
    return value


class MultiwalletQRGateway:
    @staticmethod
    def generate_qr_payment_uri(network: str, recipient: str, amount,
                                token_address: str | None = None, *,
                                token_decimals: int | None = None, chain_id: int | None = None) -> str:
        net = network.lower()
        quantity = _amount(amount)
        if net in CHAIN_IDS or net == "evm":
            selected_chain = CHAIN_IDS.get(net) if chain_id is None else chain_id
            if type(selected_chain) is not int or not 0 < selected_chain < 2**256:
                raise ValueError("A positive EVM chain ID is required")
            if net in CHAIN_IDS and selected_chain != CHAIN_IDS[net]:
                raise ValueError("Network and chain ID disagree; use network='evm' for explicitly configured networks")
            destination = _evm_address(recipient)
            if token_address is not None:
                if token_decimals is None:
                    raise ValueError("Verified token decimals are required")
                contract = _evm_address(token_address)
                units = _units(quantity, token_decimals, 2**256 - 1)
                return f"ethereum:{contract}@{selected_chain}/transfer?address={destination}&uint256={units}"
            units = _units(quantity, 18, 2**256 - 1)
            return f"ethereum:{destination}@{selected_chain}?value={units}"
        if net == "solana":
            if chain_id is not None:
                raise ValueError("An EVM chain ID cannot describe Solana")
            destination = _solana_address(recipient)
            decimals = 9 if token_address is None else token_decimals
            if decimals is None:
                raise ValueError("Verified SPL token decimals are required")
            _units(quantity, decimals, 2**64 - 1)
            params = {"amount": format(quantity, "f")}
            if token_address is not None:
                params["spl-token"] = _solana_address(token_address)
            params["label"] = "QMOOSA Protocol"
            return "solana:" + destination + "?" + urlencode(params, quote_via=quote)
        raise ValueError("This network has no implemented payment-URI validator")
