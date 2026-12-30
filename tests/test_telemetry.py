"""Runs the telemetry anomaly project's own test scripts against mock data."""
import subprocess
import sys
from pathlib import Path

import pytest

PROJECTS = Path(__file__).resolve().parents[1] / "projects"
TELEMETRY = PROJECTS / "02_telemetry_anomaly"


@pytest.mark.parametrize("script", ["test_data_loader.py", "test_evaluate.py", "test_summarise.py",
                                    "test_baselines.py", "test_run_baselines.py",
                                    "test_dynamic_threshold.py", "test_causal_threshold.py",
                                    "test_run_causal_ablation.py",
                                    "test_run_t3.py", "test_run_t4.py", "test_run_t5.py",
                                    "test_compare_methods.py", "test_published_benchmarks.py",
                                    "test_download_esa_adb.py", "test_one_liners.py",
                                    "test_intervals.py", "test_report_mc_dropout.py",
                                    "test_conformal.py", "test_run_conformal.py",
                                    "test_event_confidence.py", "test_run_event_confidence.py",
                                    "test_posthoc_event_confidence.py",
                                    "test_esa_adb.py", "test_run_esa_fit.py",
                                    "test_esa_threshold.py", "test_esa_windows.py",
                                    "test_esa_confidence.py", "test_run_esa_summary.py"])
def test_telemetry_suite(script):
    subprocess.run([sys.executable, "tests/make_mock_data.py"], cwd=TELEMETRY,
                   check=True, capture_output=True)
    result = subprocess.run([sys.executable, f"tests/{script}"], cwd=TELEMETRY,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "PASSED" in result.stdout


def test_lstm_forecaster_suite():
    # Needs torch, which is not in the root requirements: skip rather than fail.
    pytest.importorskip("torch")
    result = subprocess.run([sys.executable, "tests/test_lstm_forecaster.py"], cwd=TELEMETRY,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "ALL LSTM FORECASTER TESTS PASSED" in result.stdout


def test_lstm_autoencoder_suite():
    pytest.importorskip("torch")
    result = subprocess.run([sys.executable, "tests/test_lstm_autoencoder.py"], cwd=TELEMETRY,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "ALL LSTM AUTOENCODER TESTS PASSED" in result.stdout


def test_training_suite():
    pytest.importorskip("torch")
    result = subprocess.run([sys.executable, "tests/test_training.py"], cwd=TELEMETRY,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "ALL TRAINING TESTS PASSED" in result.stdout


def test_mc_dropout_suite():
    pytest.importorskip("torch")
    result = subprocess.run([sys.executable, "tests/test_mc_dropout.py"], cwd=TELEMETRY,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "ALL MC DROPOUT TESTS PASSED" in result.stdout


def test_run_mc_dropout_suite():
    pytest.importorskip("torch")
    result = subprocess.run([sys.executable, "tests/test_run_mc_dropout.py"], cwd=TELEMETRY,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "ALL RUN MC DROPOUT TESTS PASSED" in result.stdout


def test_run_esa_forecast_suite():
    pytest.importorskip("torch")
    result = subprocess.run([sys.executable, "tests/test_run_esa_forecast.py"], cwd=TELEMETRY,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "ALL ESA FORECAST TESTS PASSED" in result.stdout
