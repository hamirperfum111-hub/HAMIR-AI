from hamir_ai import strategy_research


def test_sweep_lookback_ablation_changes_only_lookback(monkeypatch):
    captured = {}
    def fake(*args, **kwargs):
        captured.update(kwargs)
        return None
    monkeypatch.setattr(strategy_research, "evaluate_hsltc", fake)
    strategy_research.evaluate_sweep_lookback_12([], [], [], diagnostics=[])
    assert captured["sweep_lookback"] == 12
    assert captured["sweep_max_age"] == 10
    assert "min_displacement_atr" not in captured
    assert "fvg_reclaim_fraction" not in captured


def test_sweep_max_age_ablation_changes_only_age(monkeypatch):
    captured = {}
    def fake(*args, **kwargs):
        captured.update(kwargs)
        return None
    monkeypatch.setattr(strategy_research, "evaluate_hsltc", fake)
    strategy_research.evaluate_sweep_max_age_14([], [], [])
    assert captured["sweep_lookback"] == 20
    assert captured["sweep_max_age"] == 14
    assert "min_displacement_atr" not in captured
    assert "fvg_reclaim_fraction" not in captured


def test_displacement_ablation_changes_only_displacement(monkeypatch):
    captured = {}
    def fake(*args, **kwargs):
        captured.update(kwargs)
        return None
    monkeypatch.setattr(strategy_research, "evaluate_hsltc", fake)
    strategy_research.evaluate_displacement_065([], [], [])
    assert captured["min_displacement_atr"] == 0.65
    assert captured["fvg_reclaim_fraction"] == 0.50
    assert "sweep_lookback" not in captured
    assert "sweep_max_age" not in captured


def test_fvg_reclaim_ablation_changes_only_reclaim(monkeypatch):
    captured = {}
    def fake(*args, **kwargs):
        captured.update(kwargs)
        return None
    monkeypatch.setattr(strategy_research, "evaluate_hsltc", fake)
    strategy_research.evaluate_fvg_reclaim_040([], [], [])
    assert captured["min_displacement_atr"] == 0.80
    assert captured["fvg_reclaim_fraction"] == 0.40
    assert "sweep_lookback" not in captured
    assert "sweep_max_age" not in captured
