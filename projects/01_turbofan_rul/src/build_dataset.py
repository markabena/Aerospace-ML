"""
C2 entry point: raw C-MAPSS -> engineered feature set on disk.

Run:  python -m src.build_dataset            (FD001)
      python -m src.build_dataset FD002

Everything that is FITTED -- the condition clusters and their statistics,
the sensor selection, the cycle scale -- is fitted on the training engines
only and then reused unchanged for the test engines.
"""
import sys
import time

from . import config, data_loader as dl, features as ft, op_conditions as oc


def main(subset=config.DEFAULT_SUBSET):
    t0 = time.time()

    print(f"Building features for {subset}\n" + "=" * 60)

    train = dl.add_training_rul(dl.load_train(subset))
    dl.summarise(train, f"{subset} train")
    print()

    test_raw, true_rul = dl.load_test(subset)
    test = dl.add_test_rul(test_raw, true_rul)

    # Six-condition subsets: z-score every sensor within its operating
    # condition BEFORE selection and feature building (see op_conditions.py).
    if oc.needs_condition_normalisation(subset):
        norm = oc.ConditionNormaliser(n_conditions=config.SUBSETS[subset]["conditions"]).fit(train)
        print("Operating conditions found on train (KMeans, k=%d):" % norm.n_conditions)
        print(oc.cluster_report(norm, train).to_string())
        print()
        train = norm.transform(train)
        test = norm.transform(test)

    # Sensor selection is fitted on TRAINING data only, then reused for
    # test. Selecting on the combined set would let test data influence
    # which features exist -- a subtle form of leakage.
    sensors, report = ft.select_sensors(train)
    settings = ft.select_operational_settings(train)
    print()

    # Longest training life, used to scale the cycle-count feature.
    cycle_scale = float(train["time_in_cycles"].max())

    train_f, feature_names = ft.build_features(train, sensors, settings, cycle_scale=cycle_scale)
    print(f"Feature count: {len(feature_names)}")
    print(f"Train matrix:  {train_f[feature_names].shape}")

    test_f, _ = ft.build_features(test, sensors, settings, cycle_scale=cycle_scale)
    print(f"Test matrix:   {test_f[feature_names].shape}")

    config.PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
    keep = ["unit_number", "time_in_cycles", "rul"] + [
        c for c in feature_names if c not in ("time_in_cycles",)
    ]
    train_f[keep].to_csv(config.PROCESSED_DATA_DIR / f"train_{subset}_features.csv", index=False)
    test_f[keep].to_csv(config.PROCESSED_DATA_DIR / f"test_{subset}_features.csv", index=False)
    report.to_csv(config.PROCESSED_DATA_DIR / f"sensor_selection_{subset}.csv")

    print(f"\nWritten to {config.PROCESSED_DATA_DIR}/")
    print(f"Done in {time.time()-t0:.1f}s")
    return train_f, test_f, feature_names


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else config.DEFAULT_SUBSET)
