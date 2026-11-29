"""
Operating-condition normalisation for the multi-condition subsets (FD002, FD004).

The problem: in FD002 and FD004 every engine flies through six different
operating conditions (combinations of altitude, Mach number and throttle
setting). A sensor such as a temperature jumps by hundreds of units just
because the aircraft changed altitude. That swing is far larger than the
slow drift caused by wear, so a raw sensor value mostly tells you WHERE the
engine is flying, not HOW WORN it is. Rolling means and slopes built on raw
values would mostly track the flight profile.

The fix, in two steps:

1. Find the conditions. The three op_setting columns cluster tightly around
   six points. KMeans with k=6 recovers them. The settings are standardised
   first so altitude (0-42) does not drown out Mach number (0-0.84).

2. Remove the condition from each sensor. Within each condition, express
   every sensor as a z-score: (value - condition mean) / condition std.
   A reading of 0 then means "normal for this flight condition", whatever
   the condition is, and what is left is mostly the wear signal.

Leakage rule: the cluster centres and the per-condition means and stds are
FITTED ON TRAINING DATA ONLY. Test engines are assigned to the nearest
training cluster and scaled with training statistics. Fitting on train+test
would let the test set shape its own inputs -- the same subtle leak as
selecting features on the combined data.
"""

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from . import config

SEED = 42


class ConditionNormaliser:
    """
    Fit on training data with .fit(train), then call .transform(df) on train
    and on test. Follows the scikit-learn fit/transform pattern so it is
    obvious which data each statistic came from.
    """

    def __init__(self, n_conditions=6, sensors=None, seed=SEED):
        self.n_conditions = n_conditions
        self.sensors = list(sensors or config.SENSOR_COLUMNS)
        self.seed = seed

    def fit(self, train_df):
        settings = train_df[config.SETTING_COLUMNS].to_numpy()
        self.scaler_ = StandardScaler().fit(settings)
        # n_init=10: run KMeans from 10 random starts and keep the best,
        # so the clusters do not depend on one unlucky initialisation.
        self.kmeans_ = KMeans(n_clusters=self.n_conditions, n_init=10,
                              random_state=self.seed).fit(self.scaler_.transform(settings))

        labelled = train_df[self.sensors].assign(condition=self.kmeans_.labels_)
        self.means_ = labelled.groupby("condition")[self.sensors].mean()
        self.stds_ = labelled.groupby("condition")[self.sensors].std()
        # A sensor that never moves inside a condition has std 0. Dividing by
        # 0 would give inf/NaN; replacing it with 1 maps the sensor to a flat
        # 0, which the zero-variance filter in features.select_sensors drops.
        self.stds_ = self.stds_.where(self.stds_ > 1e-9, 1.0)
        return self

    def assign(self, df):
        """Nearest training cluster for every row."""
        return self.kmeans_.predict(self.scaler_.transform(df[config.SETTING_COLUMNS].to_numpy()))

    def transform(self, df):
        """Return a copy of df with sensors z-scored within their condition,
        plus an integer `condition` column."""
        df = df.copy()
        cond = self.assign(df)
        df["condition"] = cond
        mu = self.means_.loc[cond].to_numpy()
        sd = self.stds_.loc[cond].to_numpy()
        df[self.sensors] = (df[self.sensors].to_numpy() - mu) / sd
        return df


def needs_condition_normalisation(subset):
    """Only the six-condition subsets need it. On FD001/FD003 there is one
    condition, so the z-score would be a plain rescale that tree models ignore."""
    return config.SUBSETS[subset]["conditions"] > 1


def cluster_report(normaliser, df):
    """Rows per condition and the mean op settings at each cluster centre."""
    cond = normaliser.assign(df)
    centres = pd.DataFrame(
        normaliser.scaler_.inverse_transform(normaliser.kmeans_.cluster_centers_),
        columns=config.SETTING_COLUMNS,
    ).round(3)
    centres["rows"] = np.bincount(cond, minlength=normaliser.n_conditions)
    return centres
