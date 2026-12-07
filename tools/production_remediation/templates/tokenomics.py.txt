"""In-memory issuance policy calculator; it does not authorize on-chain minting.

One year has one fixed emission budget. Repeated calls and burns cannot reopen
the budget. A persistent, transactional ledger is required for a mint service.
"""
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
            budget = self._initial * Decimal("0.05") * (self._decay ** year)
            used = self._minted_by_year.get(year, Decimal(0))
            approved = min(requested, max(Decimal(0), budget - used))
            self._minted_by_year[year] = used + approved
            self._last_year = year
            self._supply += approved
            self.circulating_supply = float(self._supply)
            return float(approved)

    def execute_burn(self, amount: float) -> None:
        qty = _number(amount)
        with self._lock:
            if qty <= 0 or qty > self._supply:
                raise ValueError("Burn must be positive and cannot exceed supply")
            self._supply -= qty
            self.burned_total += float(qty)
            self.circulating_supply = float(self._supply)
