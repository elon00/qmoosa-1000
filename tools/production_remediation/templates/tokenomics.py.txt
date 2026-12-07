"""In-memory issuance policy calculator; it does not authorize on-chain minting.

One year has one fixed emission budget. Repeated calls and burns cannot reopen
the budget. A persistent, transactional ledger is required for a mint service.
"""
import math
from decimal import Decimal, InvalidOperation
from threading import Lock


def _number(value: float) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Expected a finite nonnegative number") from exc
    if not parsed.is_finite() or parsed < 0:
        raise ValueError("Expected a finite nonnegative number")
    return parsed


class SustainableTokenomicsEngine:
    def __init__(self, initial_supply: float = 1_000_000_000.0, annual_decay: float = 0.85):
        self._initial = _number(initial_supply)
        self._decay = _number(annual_decay)
        if self._decay > 1:
            raise ValueError("Annual decay must be between zero and one")
        if not math.isfinite(float(self._initial)):
            raise ValueError("Initial supply exceeds the supported reporting range")
        self._supply = self._initial
        self._minted_by_year: dict[int, Decimal] = {}
        self._last_year = 0
        self._lock = Lock()
        self.burned_total = 0.0
        self.annual_decay = float(self._decay)
        self.circulating_supply = float(self._supply)

    def compute_capped_mint(self, requested_mint: float, elapsed_years: float) -> float:
        requested = _number(requested_mint)
        elapsed = _number(elapsed_years)
        if elapsed > 10000:
            raise ValueError("Elapsed year exceeds the supported policy horizon")
        year = int(elapsed)
        with self._lock:
            if year < self._last_year:
                raise ValueError("Elapsed years cannot move backwards")
            multiplier = Decimal(1) if year == 0 else self._decay ** year
            budget = self._initial * Decimal("0.05") * multiplier
            used = self._minted_by_year.get(year, Decimal(0))
            approved = min(requested, max(Decimal(0), budget - used))
            next_supply = self._supply + approved
            if not math.isfinite(float(next_supply)):
                raise ValueError("Mint exceeds the supported reporting range")
            self._minted_by_year[year] = used + approved
            self._last_year = year
            self._supply = next_supply
            self.circulating_supply = float(self._supply)
            return float(approved)

    @property
    def circulating_supply_exact(self) -> Decimal:
        """Immutable exact view for callers that cannot use a rounded float."""
        with self._lock:
            return self._supply

    def execute_burn(self, amount: float) -> None:
        qty = _number(amount)
        with self._lock:
            # A request for the currently reported full balance consumes the exact
            # balance, including sub-float dust. Larger requests remain invalid.
            reported = Decimal(str(float(self._supply)))
            if qty > 0 and qty == reported:
                qty = self._supply
            if qty <= 0 or qty > self._supply:
                raise ValueError("Burn must be positive and cannot exceed supply")
            self._supply -= qty
            self.burned_total += float(qty)
            self.circulating_supply = float(self._supply)
