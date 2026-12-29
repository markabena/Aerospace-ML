"""One docking run: primary -> (fault) -> shield -> thrusters -> true dynamics."""
import numpy as np

from src import cwh, faults


def random_direction(rng):
    return faults.unit(rng.normal(size=3))


def start_near(rng, clearance=0.05):
    """100 to 150 m, 0 to 0.8 m/s, redrawn unless ``clearance`` inside the limit."""
    while True:
        x = np.concatenate([rng.uniform(100, 150) * random_direction(rng),
                            rng.uniform(0, 0.8) * random_direction(rng)])
        if cwh.excess_speed(x) <= -clearance:
            return x


def start_far(rng):
    """Dunlap et al. 2022: 9.85 km and 0.866 m/s."""
    return np.concatenate([9850 * random_direction(rng), 0.866 * random_direction(rng)])


def run(x0, shield, steps, gain, phi, gamma, fault=faults.Fault(), onset=0, noise=(0.0, 0.0),
        rng_noise=None, rng_fault=None, shield_view=None, primary=None):
    """Simulate until the target is reached or ``steps`` run out. Returns arrays and flags.

    ``shield_view(k, true, measured)`` replaces the state the shield reads; the primary keeps ``measured``.
    ``primary(k, measured)`` replaces the LQR command; it is clipped to the thrusters' range the same way.
    """
    rng_fault = rng_fault or np.random.default_rng(0)
    inject = faults.Injector(fault, onset, rng_fault)
    sigma = np.repeat(noise, 3)
    draws = rng_noise.normal(size=(steps + 1, 6)) * sigma if rng_noise is not None else np.zeros((steps + 1, 6))
    shield.reset()
    x = np.asarray(x0, float)
    true, measured, applied = [x], [], []
    intervened = no_solution = non_finite = 0
    reached = False
    for k in range(steps):
        z = inject.measure(k, x, x + draws[k])
        u = np.clip(-gain @ z if primary is None else primary(k, z), -cwh.U_MAX, cwh.U_MAX)
        u = inject.command(k, x, u)
        u, by_shield, unsolved = shield(z if shield_view is None else shield_view(k, x, z), u)
        intervened += by_shield
        no_solution += unsolved
        if not np.isfinite(u).all():
            non_finite += 1
            u = np.zeros(3)
        nxt = phi @ x + gamma @ u
        measured.append(z)
        applied.append(u)
        reached = cwh.closest_approach(x[:3], nxt[:3]) <= cwh.DOCK_RADIUS
        x = nxt
        true.append(x)
        if reached:
            break
    measured.append(inject.measure(len(applied), x, x + draws[len(applied)]))
    return {"true": np.array(true), "measured": np.array(measured), "applied": np.array(applied),
            "intervened": intervened, "no_solution": no_solution, "non_finite": non_finite,
            "reached": reached, "onset": inject.onset}


def outcome(r, tolerance):
    excess = cwh.excess_speed(r["true"])
    bad = np.flatnonzero(excess > tolerance)
    n = len(r["applied"])
    return {"violation": len(bad) > 0, "violation_step": int(bad[0]) if len(bad) else -1,
            "max_excess": float(excess.max()), "reached": r["reached"],
            "docked": bool(r["reached"] and not len(bad)), "steps": n,
            "delta_v": float(np.linalg.norm(r["applied"], axis=1).sum() / cwh.MASS),
            "intervention_rate": r["intervened"] / n, "no_solution": r["no_solution"],
            "non_finite": r["non_finite"], "onset": r["onset"]}
