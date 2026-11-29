"""Standard prices and maximum request bounds, without wx (#685)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from thechatplace import openai_prices as prices


def test_every_exact_price_has_its_own_limits_and_source():
    assert prices.PRICES.keys() == prices.TOKEN_LIMITS.keys() == prices.SOURCES.keys()
    # Each price checked while it's valid: a promotional price expires
    # (EXPIRES), and after that it's unknown by design, which
    # test_promotional_expiry_uses_clock_and_labels_unknown covers. Checking
    # against today's date failed every run once gpt-5.6-sol's ran out.
    for model in prices.PRICES:
        before = prices.EXPIRES.get(model, datetime.max.replace(tzinfo=timezone.utc))
        as_of = min(prices.pricing_time(), before - timedelta(microseconds=1))
        assert prices.request_ceiling(model, as_of=as_of) > 0
        assert (prices.request_ceiling(model, 1_050_000, as_of=as_of)
                == prices.request_ceiling(model, as_of=as_of))
    assert prices.TOKEN_LIMITS['gpt-6-luna'] == (922_000, 128_000)
    assert prices.TOKEN_LIMITS['gpt-5-nano'] == (272_000, 128_000)
    assert prices.request_ceiling('gpt-5-nano') == pytest.approx(.0648)


def test_luna_cache_writes_and_long_context_are_conservative():
    counters = dict(inputTokens=300000, cachedInputTokens=10000,
                    cacheWriteInputTokens=20000, outputTokens=1000, reasoningOutputTokens=400)
    # All input/cache rates doubled, output times 1.5. Reasoning not added again.
    expected = (270000 * .2 + 10000 * .02 + 20000 * .25 + 1000 * .75) / 1e6
    assert prices.estimate('gpt-6-luna', counters) == pytest.approx(expected)
    assert prices.request_ceiling('gpt-6-luna') == pytest.approx((922000*.25 + 128000*.75)/1e6)
    with pytest.raises(ValueError):
        prices.estimate('gpt-6-luna', dict(counters, cacheWriteInputTokens=300000))


def test_promotional_expiry_uses_clock_and_labels_unknown(monkeypatch):
    cutoff = prices.EXPIRES['gpt-5.6-sol']
    monkeypatch.setattr(prices, 'pricing_time', lambda: cutoff - timedelta(microseconds=1))
    assert prices.require_price('gpt-5.6-sol') == (Decimal('4'), Decimal('.4'), Decimal('20'))
    monkeypatch.setattr(prices, 'pricing_time', lambda: cutoff)
    assert not prices.is_priced('gpt-5.6-sol')
    assert 'price unknown' in next(m.label for m in prices.model_choices() if m.model == 'gpt-5.6-sol')
    with pytest.raises(prices.Unpriced):
        prices.request_ceiling('gpt-5.6-sol')
    assert cutoff == datetime(2026, 11, 29, 10, tzinfo=timezone.utc)
    # One instant has the same outcome in any timezone.
    monkeypatch.setattr(prices, 'pricing_time', lambda: cutoff.astimezone(timezone(timedelta(hours=-6))))
    assert not prices.is_priced('gpt-5.6-sol')


def test_unknown_catalog_label_is_decorated_once():
    from thechatplace.providers.codex_models import CodexModel
    raw = (CodexModel('future', 'Future', ('low', 'ultra'), 'low', False),)
    api_catalog = prices.model_choices(raw)
    dialog_catalog = prices.model_choices(api_catalog)
    model = next(m for m in dialog_catalog if m.model == 'future')
    assert model.label == 'Future (price unknown)'
    assert model.efforts == ('low',)


def test_catalog_models_without_efforts_remain_available():
    from thechatplace.providers.codex_models import CodexModel
    catalog = (CodexModel('no-effort', 'No efforts', (), '', False),
               CodexModel('only-ultra', 'Only ultra', ('ultra',), 'ultra', False))
    ids = {m.model for m in prices.model_choices(catalog)}
    assert 'no-effort' in ids and 'only-ultra' not in ids
