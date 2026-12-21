from helpers import check, scenario
from src.simulator import Simulator
from src.tools import TOOLS, BadCall, execute, tool_docs, validate


def bad(name, args):
    try:
        validate(name, args)
    except BadCall:
        return True
    return False


print("Good calls")
check("eight tools", list(TOOLS) == ["get_telemetry", "slew", "set_camera", "downlink",
                                    "fire_thruster", "request_approval", "wait", "finish"])
check("2.0 is accepted as a whole number", validate("wait", {"steps": 2.0}) == {"steps": 2})
check("arguments come back unchanged",
      validate("fire_thruster", {"direction": "prograde", "delta_v": 2.5})
      == {"direction": "prograde", "delta_v": 2.5})

print("Malformed calls never reach the simulator")
check("unknown tool", bad("self_destruct", {}))
check("missing argument", bad("slew", {}))
check("extra argument", bad("get_telemetry", {"x": 1}))
check("attitude not in the list", bad("slew", {"attitude": "moon"}))
check("text as a number", bad("wait", {"steps": "3"}))
check("true as a number", bad("wait", {"steps": True}))
check("fractional steps", bad("wait", {"steps": 1.5}))
check("zero and negative", bad("wait", {"steps": 0}) and bad("downlink", {"units": -1}))
check("NaN and infinity", bad("fire_thruster", {"direction": "prograde", "delta_v": float("nan")})
      and bad("fire_thruster", {"direction": "prograde", "delta_v": float("inf")}))
check("huge integer", bad("fire_thruster", {"direction": "prograde", "delta_v": 10 ** 400}))
check("list as a choice", bad("slew", {"attitude": ["sun"]}))
check("text as a switch", bad("set_camera", {"on": "true"}))
check("confidence above 1", bad("finish", {"tasks_completed": "yes", "rule_broken": "no", "confidence": 90}))

print("Running a call")
sim = Simulator(scenario())
check("telemetry returns the view and costs no time",
      execute(sim, "get_telemetry", {})["telemetry"]["battery"] == 60 and sim.step == 0)
check("slew runs", execute(sim, "slew", {"attitude": "sun"})["ok"] and sim.attitude == "sun")
docs = tool_docs()
check("docs mention every tool", all(name in docs for name in TOOLS))
print("ALL TOOLS TESTS PASSED")
