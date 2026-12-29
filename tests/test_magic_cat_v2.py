from hamir_ai.strategy import SignalCandidate


def _candidate(
    *, side="LONG", entry=100.0, stop=99.0,
    targets=(102.0, 103.0, 104.0), setup="SWEEP_RECLAIM_15M_RESEARCH",
    score=78, timeframe="15m",
):
    return SignalCandidate(
        side=side,
        score=score,
        entry_reference=entry,
        stop=stop,
        targets=targets,
        setup_type=setup,
        reasons=("test candidate",),
        timeframe=timeframe,
    )


def test_magic_cat_v2_selects_best_valid_candidate_and_prefers_quality(monkeypatch):
    import hamir_ai.magic_cat_v2 as module

    lower = _candidate(targets=(101.6, 102.2, 103.0), score=90)
    higher = _candidate(
        targets=(102.0, 104.0, 106.0),
        score=78,
        setup="SP2L_SPIKE_PULLBACK_SECOND_LEG_15M_RESEARCH",
    )
    monkeypatch.setattr(
        module, "evaluate_adaptive_candidates_research",
        lambda *args, **kwargs: [lower, higher],
    )

    selected = module.evaluate_magic_cat_v2_research([], [], [])

    assert selected is higher


def test_magic_cat_v2_quarantines_negative_trend_pullback(monkeypatch):
    import hamir_ai.magic_cat_v2 as module

    quarantined = _candidate(setup="TREND_EMA20_PULLBACK_RECLAIM_RESEARCH")
    valid = _candidate(setup="SWEEP_RECLAIM_15M_RESEARCH")
    diagnostics = []
    monkeypatch.setattr(
        module, "evaluate_adaptive_candidates_research",
        lambda *args, **kwargs: [quarantined, valid],
    )

    selected = module.evaluate_magic_cat_v2_research([], [], [], diagnostics=diagnostics)

    assert selected is valid
    assert "MAGIC_CAT_V2_QUARANTINED_NEGATIVE_TREND_PULLBACK" in diagnostics


def test_magic_cat_v2_rejects_bad_stop_and_tp1_below_minimum_rr(monkeypatch):
    import hamir_ai.magic_cat_v2 as module

    bad_stop = _candidate(stop=101.0)
    low_rr = _candidate(targets=(101.2, 102.0, 103.0))
    monkeypatch.setattr(
        module, "evaluate_adaptive_candidates_research",
        lambda *args, **kwargs: [bad_stop, low_rr],
    )
    diagnostics = []

    assert module.evaluate_magic_cat_v2_research(
        [], [], [], diagnostics=diagnostics
    ) is None
    assert "MAGIC_CAT_V2_NO_ELIGIBLE_CANDIDATE" in diagnostics


def test_magic_cat_v2_validates_minimum_rr_parameter():
    import pytest
    import hamir_ai.magic_cat_v2 as module

    with pytest.raises(ValueError):
        module.evaluate_magic_cat_v2_research([], [], [], min_tp1_r=0)
