"""
C3.5 ablation: what is operating-condition normalisation worth?

Run:  python -m src.ablate_conditions FD002

Same as the RUL-cap ablation in train_baselines: hold everything fixed and
change one thing. Here the gradient-boosting model (the CV winner on every
subset) is trained twice on the same subset:

  with    -- sensors z-scored within their operating condition (the C3.5 pipeline)
  without -- the C2 features built straight on the raw sensors

The raw run reuses the SAME sensor list the normalised run selected. Left
to itself, the correlation filter keeps almost nothing on raw FD002/FD004
(the flight condition swamps every sensor's link to RUL), which would mix
up two effects. Fixing the sensor list isolates the normalisation itself.

Both are fitted on all training engines and scored once on the test set,
one prediction per engine at its last cycle. No model choice is made here,
so the test set is not being used for tuning, only to measure the gap.
"""
import sys
import time

import numpy as np
import pandas as pd

from . import config, data_loader as dl, evaluate as ev, features as ft, op_conditions as oc
from .train_baselines import make_models


def build(subset, normalise, sensors=None):
    train = dl.add_training_rul(dl.load_train(subset))
    test_raw, true_rul = dl.load_test(subset)
    test = dl.add_test_rul(test_raw, true_rul)
    if normalise:
        norm = oc.ConditionNormaliser(config.SUBSETS[subset]["conditions"]).fit(train)
        train, test = norm.transform(train), norm.transform(test)
    if sensors is None:
        sensors, _ = ft.select_sensors(train, verbose=False)
    settings = ft.select_operational_settings(train, verbose=False)
    scale = float(train["time_in_cycles"].max())
    train_f, cols = ft.build_features(train, sensors, settings, cycle_scale=scale)
    test_f, _ = ft.build_features(test, sensors, settings, cycle_scale=scale)
    return train_f, test_f, cols, true_rul, sensors


def main(subset="FD002"):
    t0 = time.time()
    rows, sensors = [], None
    for normalise in (True, False):
        # First pass selects sensors on normalised train; second pass reuses them.
        train_f, test_f, cols, true_rul, sensors = build(subset, normalise, sensors)
        model = make_models()["grad_boosting"].fit(train_f[cols], train_f["rul"])
        last = ev.last_cycle_rows(test_f)
        truth = last["unit_number"].map(true_rul).to_numpy()
        pred = np.clip(model.predict(last[cols]), 0, None)
        res = ev.summarise_errors(truth, pred)
        rows.append({
            "subset": subset,
            "sensors": "condition-normalised" if normalise else "raw",
            "sensors_used": len(sensors),
            "test_rmse": res["rmse"],
            "test_rmse_capped_truth": ev.rmse(np.minimum(truth, config.RUL_CAP), pred),
            "test_nasa_score": res["nasa_score"],
        })
        print(rows[-1])
    table = pd.DataFrame(rows)
    out = config.RESULTS_DIR / f"c35_condition_ablation_{subset}.csv"
    table.round(3).to_csv(out, index=False)
    print(f"\n{table.round(1).to_string(index=False)}\nWritten to {out} ({time.time()-t0:.0f}s)")
    return table


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "FD002")
