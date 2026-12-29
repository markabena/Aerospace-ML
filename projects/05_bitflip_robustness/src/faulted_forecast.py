"""
Forecast a whole test series with corrupted weights, fast enough for thousands
of faults on a CPU.

Same network and same windows as P1's ``lstm_forecaster`` and ``mc_dropout``
(tests compare the two). Two things are added:

* Dropout masks are drawn once and reused for every fault. Clean and faulty
  sigma then differ only because of the fault, not because of new masks.
* A fault in the second LSTM or the output layer leaves the layers before it
  untouched, so their clean outputs are computed once and reused.
"""

import numpy as np
import torch
from torch import nn

from src import p1

_P1 = p1.load("config", "lstm_forecaster")
L_S = _P1["config"].L_S
DROPOUT = _P1["config"].DROPOUT
BATCH = 512


def to_numpy(state):
    """Torch state dict -> {name: float32 numpy array}."""
    return {k: v.detach().cpu().numpy().copy() for k, v in state.items()}


def _batches(n):
    return [slice(s, min(s + BATCH, n)) for s in range(0, n, BATCH)]


class FaultRunner:
    """Holds one clean model, one test series and one fixed set of dropout masks.

    ``probe`` lists the window starts used for MC dropout. Calling the object
    with a (possibly faulty) state returns (forecasts for every test window,
    sigma for every probe window).
    """

    def __init__(self, clean_state, test, probe, n_samples=50, seed=0):
        test = torch.as_tensor(np.asarray(test), dtype=torch.float32)
        self.probe = np.asarray(probe)
        self.n_samples = n_samples
        self.model = _P1["lstm_forecaster"].Forecaster(test.shape[1]).eval()
        n = len(test) - L_S
        self.x = test.unfold(0, L_S, 1)[:n].permute(0, 2, 1)          # views, no copy
        h1, h2 = self.model.lstm1.hidden_size, self.model.lstm2.hidden_size
        g = torch.Generator().manual_seed(seed)
        w, keep = len(self.probe), 1 - DROPOUT
        self.mask1 = torch.rand(n_samples, w, L_S, h1, generator=g) < keep
        self.mask2 = torch.rand(n_samples, w, h2, generator=g) < keep
        self._load(clean_state)
        with torch.no_grad():
            self.clean1 = self._layer1()
            self.clean2 = self._layer2(self.clean1)
            self.clean_mc = self._mc_layer2(self.clean1)

    def _load(self, state):
        self.model.load_state_dict({k: torch.from_numpy(np.array(v)) for k, v in state.items()})

    def _layer1(self):
        return torch.cat([self.model.lstm1(self.x[s].contiguous())[0]
                          for s in _batches(len(self.x))])

    def _layer2(self, h1):
        return torch.cat([self.model.lstm2(h1[s])[0][:, -1] for s in _batches(len(h1))])

    def _mc_layer2(self, h1):
        h = h1[torch.as_tensor(self.probe)]
        return torch.stack([self.model.lstm2(h * m / (1 - DROPOUT))[0][:, -1]
                            for m in self.mask1])

    @torch.no_grad()
    def __call__(self, state, changed=None):
        """``changed``: names of the tensors that differ from the clean state (None = all)."""
        changed = list(state) if changed is None else changed
        self._load(state)
        in1 = any(k.startswith("lstm1") for k in changed)
        in2 = in1 or any(k.startswith("lstm2") for k in changed)
        h1 = self._layer1() if in1 else self.clean1
        h2 = self._layer2(h1) if in2 else self.clean2
        mc = self._mc_layer2(h1) if in2 else self.clean_mc
        out: nn.Linear = self.model.out
        pred = out(h2)[:, 0].double().numpy()
        sigma = out(mc * self.mask2 / (1 - DROPOUT))[..., 0].double().std(0).numpy()
        return pred, sigma
