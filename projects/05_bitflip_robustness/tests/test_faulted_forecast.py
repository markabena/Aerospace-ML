"""Checks for src/p1.py and src/faulted_forecast.py (needs torch).
Run from the project folder: python tests/test_faulted_forecast.py"""
import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import bitflip as bf, p1  # noqa: E402
from src.faulted_forecast import FaultRunner, to_numpy  # noqa: E402

N_COLS, L_S = 4, 250
P1 = p1.load("lstm_forecaster", "mc_dropout")


def setup(seed=0, n=420):
    torch.manual_seed(seed)
    model = P1["lstm_forecaster"].Forecaster(N_COLS)
    test = np.random.default_rng(seed).uniform(-1, 1, (n, N_COLS))
    state = to_numpy(model.state_dict())
    probe = np.arange(0, n - L_S, 20)
    return model, state, test, FaultRunner(state, test, probe, n_samples=50, seed=0)


def test_bridge_loads_p1_without_replacing_our_src():
    import src
    assert Path(src.__file__).parent == Path(p1.__file__).parent
    assert "02_telemetry_anomaly" in P1["mc_dropout"].__file__
    from src import checks
    assert "05_bitflip_robustness" in checks.__file__


def test_clean_forecast_equals_p1():
    model, state, test, run = setup()
    errors, values = P1["lstm_forecaster"].test_errors(model, test, device="cpu")
    pred, _ = run(state)
    assert np.allclose(np.abs(pred - values), errors, atol=1e-6)


def test_clean_sigma_matches_p1_mc_dropout():
    # Same estimator, different random masks: close on average, not equal.
    model, state, test, run = setup()
    mc = P1["mc_dropout"].mc_forecast(model, test, run.probe, 400, seed=1)
    _, sigma = run(state)
    assert abs(sigma.mean() / mc["sigma"].mean() - 1) < 0.1


def test_every_tensor_shortcut_equals_a_full_forward_pass():
    """Faults in later layers reuse saved clean activations. The answer must not change."""
    model, state, test, run = setup()
    for name in state:
        fault = bf.Fault(30, {name: np.array([1])})
        hit = bf.apply_fault(state, fault)
        pred, sigma = run(hit, changed=[name])
        full_pred, full_sigma = run(hit, changed=list(state))
        assert np.allclose(pred, full_pred, atol=1e-6, equal_nan=True), name
        assert np.allclose(sigma, full_sigma, atol=1e-6, equal_nan=True), name
        m = P1["lstm_forecaster"].Forecaster(N_COLS)
        m.load_state_dict({k: torch.tensor(v) for k, v in hit.items()})
        errors, values = P1["lstm_forecaster"].test_errors(m, test, device="cpu")
        assert np.allclose(np.abs(pred - values), errors, atol=1e-5, equal_nan=True), name


def test_same_masks_every_call_and_fault_does_not_stick():
    _, state, _, run = setup()
    a = run(state)
    hit = bf.apply_fault(state, bf.sample_dense(state, 0.1, 29, np.random.default_rng(0)))
    b = run(hit)
    c = run(state)
    assert np.array_equal(a[0], c[0]) and np.array_equal(a[1], c[1])
    assert not np.array_equal(a[0], b[0])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL FAULTED FORECAST TESTS PASSED")
