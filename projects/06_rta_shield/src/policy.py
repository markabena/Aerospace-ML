"""Neural docking controller (R3): a small network trained to copy the LQR command.

The stored controller is a plain dict of float32 arrays, so P2's bit-flip injector
works on it directly. Running it needs only numpy; training needs torch.
"""
import numpy as np

from src import cwh

SCALE = np.array([100.0] * 3 + [1.0] * 3, np.float32)
WIDTH, ACTIVATIONS = 64, ("tanh", "relu")


def command(state, x, activation):
    """Raw command (N) before clipping, in float32 as it would run on board."""
    with np.errstate(all="ignore"):
        h = np.asarray(x, np.float32) / SCALE
        for i in (0, 1):
            h = h @ state[f"{i}.weight"].T + state[f"{i}.bias"]
            h = np.tanh(h) if activation == "tanh" else np.maximum(h, 0)
        return h @ state["2.weight"].T + state["2.bias"]


def lqr_state(gain=None):
    """The LQR gain stored the same way: 18 numbers."""
    return {"gain.weight": np.asarray(cwh.lqr_gain() if gain is None else gain, np.float32)}


def lqr_command(state, x):
    with np.errstate(all="ignore"):
        return -(np.asarray(x, np.float32) @ state["gain.weight"].T)


def sample_states(rng, n):
    """Distances 0.1 to 200 m and speeds 0.001 to 2 m/s, log-uniform, in random directions."""
    def ball(low, high):
        d = rng.normal(size=(n, 3))
        return d / np.linalg.norm(d, axis=1, keepdims=True) * np.exp(rng.uniform(np.log(low), np.log(high), (n, 1)))
    return np.hstack([ball(0.1, 200), ball(1e-3, 2)]).astype(np.float32)


def train(activation, seed, steps=20000, batch=1024):
    """(state dict of float32 arrays, final loss). Copies the clipped LQR command."""
    import torch
    torch.manual_seed(seed)
    rng = np.random.default_rng([seed, 77])
    act = torch.nn.Tanh if activation == "tanh" else torch.nn.ReLU
    layers = [torch.nn.Linear(6, WIDTH), torch.nn.Linear(WIDTH, WIDTH), torch.nn.Linear(WIDTH, 3)]
    net = torch.nn.Sequential(layers[0], act(), layers[1], act(), layers[2])
    opt = torch.optim.Adam(net.parameters(), 3e-3)
    plan = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps, 1e-6)
    gain, scale = cwh.lqr_gain().astype(np.float32), torch.from_numpy(SCALE)
    loss = None
    for _ in range(steps):
        x = sample_states(rng, batch)
        u = np.clip(-x @ gain.T, -cwh.U_MAX, cwh.U_MAX)
        opt.zero_grad()
        err = net(torch.from_numpy(x) / scale) - torch.from_numpy(u)
        loss = (err ** 2).mean() + 0.1 * err.abs().mean()
        loss.backward()
        opt.step()
        plan.step()
    out = {}
    for i, layer in enumerate(layers):
        out[f"{i}.weight"] = layer.weight.detach().numpy().astype(np.float32).copy()
        out[f"{i}.bias"] = layer.bias.detach().numpy().astype(np.float32).copy()
    return out, float(loss.detach())
