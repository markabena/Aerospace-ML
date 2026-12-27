"""Clohessy-Wiltshire docking: constants, dynamics, safety limits and the LQR primary.

State x = [x, y, z, vx, vy, vz] in Hill's frame, target at the origin.
Constants from Dunlap et al. 2022 (arXiv 2110.00447), Assumption III.4.
"""
import numpy as np
from scipy.linalg import expm, solve_continuous_are

MASS = 12.0            # kg
N = 0.001027           # rad/s
U_MAX = 1.0            # N per axis
V0 = 0.2               # m/s, speed limit at the target
V1 = 4 * N             # 1/s, growth of the limit with distance
V_AXIS = 10.0          # m/s per axis
DOCK_RADIUS = 0.5      # m

A = np.zeros((6, 6))
A[:3, 3:] = np.eye(3)
A[3, 0], A[3, 4], A[4, 3], A[5, 2] = 3 * N**2, 2 * N, -2 * N, -N**2
B = np.vstack([np.zeros((3, 3)), np.eye(3) / MASS])


def discretise(dt=1.0, method="exact"):
    """(Phi, Gamma) with x[k+1] = Phi x[k] + Gamma u[k], command held over dt."""
    if method == "euler":
        return np.eye(6) + dt * A, dt * B
    if method != "exact":
        raise ValueError(method)
    block = np.zeros((9, 9))
    block[:6, :6], block[:6, 6:] = A, B
    full = expm(block * dt)
    return full[:6, :6], full[:6, 6:]


def excess_speed(x):
    """Largest amount (m/s) by which a true state breaks a limit; negative when safe."""
    x = np.asarray(x, float)
    speed = np.linalg.norm(x[..., 3:], axis=-1) - (V0 + V1 * np.linalg.norm(x[..., :3], axis=-1))
    axis = np.abs(x[..., 3:]).max(axis=-1) - V_AXIS
    return np.maximum(speed, axis)


def lqr_gain(q=0.05, r=1000.0):
    """Gain of the aggressive primary. The paper gives no gains, so these are ours."""
    p = solve_continuous_are(A, B, q * np.eye(6), r * np.eye(3))
    return B.T @ p / r


def closest_approach(p0, p1):
    """Smallest distance to the target on the straight line between two positions."""
    d = p1 - p0
    t = np.clip(-(p0 @ d) / max(d @ d, 1e-300), 0.0, 1.0)
    return float(np.linalg.norm(p0 + t * d))
