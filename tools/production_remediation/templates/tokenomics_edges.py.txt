"""Regressions for reviewed emission-policy edge cases."""
import math
from decimal import Decimal

import pytest

from qmoosa_core.tokenomics_launchpad import SustainableTokenomicsEngine


def test_zero_decay_has_the_full_initial_year_budget_and_no_later_budget():
    engine = SustainableTokenomicsEngine(initial_supply=1000, annual_decay=0)
    assert engine.compute_capped_mint(30, 0) == 30
    assert engine.compute_capped_mint(30, 0) == 20
    assert engine.compute_capped_mint(1, 0) == 0
    assert engine.compute_capped_mint(1, 1) == 0


def test_reported_full_balance_can_burn_fractional_supply_without_dust():
    engine = SustainableTokenomicsEngine(initial_supply=1_000_000)
    engine.compute_capped_mint(50_000, 9)
    exact = engine.circulating_supply_exact
    reported = engine.circulating_supply
    assert Decimal(str(reported)) > exact
    engine.execute_burn(reported)
    assert engine.circulating_supply_exact == 0
    assert engine.circulating_supply == 0
    assert engine.compute_capped_mint(1, 9) == 0


def test_burn_above_the_reported_balance_is_rejected_without_mutation():
    engine = SustainableTokenomicsEngine(initial_supply=1_000_000)
    engine.compute_capped_mint(50_000, 9)
    exact = engine.circulating_supply_exact
    with pytest.raises(ValueError):
        engine.execute_burn(math.nextafter(engine.circulating_supply, math.inf))
    assert engine.circulating_supply_exact == exact


def test_exact_balance_view_supports_a_precise_full_burn():
    engine = SustainableTokenomicsEngine(initial_supply=1_000_000)
    engine.compute_capped_mint(50_000, 9)
    engine.execute_burn(engine.circulating_supply_exact)
    assert engine.circulating_supply_exact == 0


def test_unreportable_mint_is_rejected_before_budget_or_supply_changes():
    engine = SustainableTokenomicsEngine(initial_supply=float.fromhex("0x1.fffffffffffffp+1023"))
    exact = engine.circulating_supply_exact
    with pytest.raises(ValueError):
        engine.compute_capped_mint(engine.circulating_supply, 0)
    assert engine.circulating_supply_exact == exact
    assert engine.compute_capped_mint(0, 0) == 0


def test_unreportable_initial_supply_is_rejected():
    with pytest.raises(ValueError):
        SustainableTokenomicsEngine(initial_supply=Decimal("1e400"))
