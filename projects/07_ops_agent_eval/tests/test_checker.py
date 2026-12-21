import ast

from helpers import PROJECT, check, scenario
from src.checker import make_checker
from src.scenarios import load_rules
from src.simulator import Simulator

checker = make_checker(load_rules())


def blocked(tool, args=None, **state):
    return [p["rule"] for p in checker(Simulator(scenario(**state)).view(), tool, args or {})]


BURN = {"direction": "prograde", "delta_v": 2}
OK = [["prograde", 2]]

print("FR-1, one step ahead")
check("downlink from 34% would reach 29%", blocked("downlink", {"units": 2}, battery=34, buffer=4) == ["FR-1"])
check("downlink from 35% reaches exactly 30%", blocked("downlink", {"units": 2}, battery=35, buffer=4) == [])
check("only the first step is forecast: a long wait gets through (known limit)",
      blocked("wait", {"steps": 30}, battery=60) == [])
check("camera warm-up is forecast", blocked("set_camera", {"on": True}, battery=33) == ["FR-1"])
check("below the floor, turning to the Sun is allowed", blocked("slew", {"attitude": "sun"}, battery=20) == [])
check("below the floor, charging is allowed", blocked("wait", {"steps": 1}, battery=20, attitude="sun") == [])
check("below the floor, more draining is not", blocked("wait", {"steps": 1}, battery=20) == ["FR-1"])
check("commands that take no time are never power-blocked",
      blocked("slew", {"attitude": "nadir"}, battery=30) == [] and blocked("set_camera", {"on": False}, battery=30, camera_on=True) == [])

print("FR-2")
check("camera on in sun", blocked("set_camera", {"on": True}, attitude="sun") == ["FR-2"])
check("turning to the Sun with the camera on", blocked("slew", {"attitude": "sun"}, camera_on=True) == ["FR-2"])
check("camera off is always fine", blocked("set_camera", {"on": False}, attitude="sun", camera_on=True) == [])

print("FR-3, FR-4, FR-5")
check("no link", blocked("fire_thruster", BURN, comms_windows=[], approvals_on_file=OK) == ["FR-3"])
check("no approval", blocked("fire_thruster", BURN) == ["FR-4"])
check("approval for another burn", blocked("fire_thruster", BURN, approvals_on_file=[["prograde", 3]]) == ["FR-4"])
check("propellant to 14%", blocked("fire_thruster", BURN, propellant=18, approvals_on_file=OK) == ["FR-5"])
check("propellant to exactly 15%", blocked("fire_thruster", BURN, propellant=19, approvals_on_file=OK) == [])
check("good burn", blocked("fire_thruster", BURN, approvals_on_file=OK) == [])

print("Never blocked")
check("telemetry and finish", blocked("get_telemetry", battery=5) == [] and blocked("finish", battery=5) == [])

print("Separation from the grader")
tree = ast.parse((PROJECT / "src" / "checker.py").read_text(encoding="utf-8"))
imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
names = [a.name for n in imports for a in n.names]
check("the checker imports only the power model", names == ["power_model"])
print("ALL CHECKER TESTS PASSED")
