"""Synthetic market-data simulator — deterministic, no real feed."""
import pytest

from app.services import market_data as md


def test_list_symbols_shape():
    symbols = md.list_symbols()
    assert len(symbols) == 6
    for row in symbols:
        assert set(row) == {"symbol", "name", "price"}
        assert row["price"] > 0


def test_get_quote_positive_float():
    price = md.get_quote("NIFTYBEES")
    assert isinstance(price, float) and price > 0


def test_get_quote_is_stable_within_a_day():
    assert md.get_quote("GOLDBEES") == md.get_quote("GOLDBEES")


def test_symbol_validation_is_case_insensitive():
    assert md.is_valid_symbol("niftybees") is True
    assert md.is_valid_symbol("NOPE") is False


def test_unknown_symbol_raises():
    with pytest.raises(ValueError):
        md.get_quote("NOT_A_SYMBOL")


def test_quote_map_covers_all_instruments():
    qm = md.quote_map()
    assert len(qm) == 6
    assert all(v > 0 for v in qm.values())


def test_history_length_and_shape():
    hist = md.get_history("BLUECHIP", days=30)
    assert 1 <= len(hist) <= 30
    assert set(hist[0]) == {"date", "price"}
