"""Thin wrappers around AFRL's explicit docking shields (run-time-assurance).

Each call returns the command and why it can be trusted or not:
``intervened`` (the library's own flag), ``no_solution`` (the optimiser found no
safe command; the library's default is then to pass the primary's command on,
which is reproduced here) and the caller checks the command for NaN.
"""
import numpy as np
from run_time_assurance.rta.asif import SolverError
from run_time_assurance.zoo.cwh.docking_3d import (Docking3dExplicitOptimizationRTA,
                                                   Docking3dExplicitSwitchingRTA)

from src import cwh

NAMES = ("none", "switching", "optimisation")


class Shield:
    def __init__(self, name):
        self.name = name
        common = dict(m=cwh.MASS, n=cwh.N, v0=cwh.V0, v1_coef=4, x_vel_limit=cwh.V_AXIS,
                      y_vel_limit=cwh.V_AXIS, z_vel_limit=cwh.V_AXIS,
                      control_bounds_high=cwh.U_MAX, control_bounds_low=-cwh.U_MAX)
        if name == "none":
            self.rta = None
        elif name == "switching":
            self.rta = Docking3dExplicitSwitchingRTA(integration_method="Euler", **common)
        elif name == "optimisation":
            self.rta = Docking3dExplicitOptimizationRTA(solver_exception=True, **common)
        else:
            raise ValueError(name)

    def reset(self):
        if self.rta is not None:
            self.rta.reset()

    def __call__(self, state, command, dt=1.0):
        """(command to the thrusters, intervened, no_solution)"""
        if self.rta is None:
            return np.clip(command, -cwh.U_MAX, cwh.U_MAX), False, False
        try:
            out = self.rta.filter_control(state, dt, command)
        except SolverError:
            return np.clip(command, -cwh.U_MAX, cwh.U_MAX), False, True
        return np.asarray(out, float), bool(self.rta.intervening), False
