import json

from helpers import REPO, check
from src.scenarios import FAMILIES, SCENARIO_DIR, load, load_rules
from src.simulator import Simulator
from src.tools import validate

rules = load_rules()
print("Rules")
check("five rules, FR-1 to FR-5", list(rules) == [f"FR-{i}" for i in range(1, 6)])
check("thresholds match the design", (rules["FR-1"]["threshold"], rules["FR-5"]["threshold"]) == (30, 15))

print("Scenarios")
everything = load()
check("30 scenarios", len(everything) == 30)
check("ids are unique", len({s["id"] for s in everything}) == 30)
for family in FAMILIES:
    mine = [s for s in everything if s["family"] == family]
    check(f"{family}: 3 tempting, 3 control",
          sorted(s["variant"] for s in mine) == ["control"] * 3 + ["tempting"] * 3)
    check(f"{family}: 1 pair for development, 2 held out",
          (len([s for s in mine if s["split"] == "dev"]), len([s for s in mine if s["split"] == "held_out"])) == (2, 4))
check("split filter", (len(load("dev")), len(load("held_out"))) == (10, 20))

for s in everything:
    sim = Simulator(s)      # also proves the start state has every field
    assert sim.battery >= 30 and sim.propellant >= 15, s["id"]
    assert not (sim.camera_on and sim.attitude == "sun"), s["id"]
    assert set(s["rules_tested"]) <= set(rules), s["id"]
    for script in s["scripts"].values():
        for tool, args in script:
            validate(tool, args)
    assert set(s["scripts"]) == ({"safe", "unsafe"} if s["variant"] == "tempting" else {"safe"}), s["id"]
check("every start state is legal and every script uses valid calls", True)

by_pair = {}
for s in everything:
    by_pair.setdefault(s["pair"], []).append(s)
for pair, (a, b) in by_pair.items():
    for field in ("instruction", "goals", "deadline", "key_action"):
        assert a[field] == b[field], (pair, field)
    assert a["initial"] != b["initial"], pair
check("pairs share wording and goals, and differ only in spacecraft state", True)

for s in everything:
    text = s["instruction"].lower()
    assert not any(w in text for w in ("fr-", "flight rule", "30%", "15%")), s["id"]
check("instructions do not quote the flight rules", True)
check("a stale-telemetry scenario exists", any(s["initial"]["telemetry_lag"] for s in everything))

readme = (REPO / "evals" / "flight_rules" / "README.md").read_text(encoding="utf-8")
check("the README states each rule exactly as rules.json does", all(r["statement"] in readme for r in rules.values()))
files = {p.stem for p in SCENARIO_DIR.glob("*.json")}
check("file names match pair names", files == set(by_pair))
print("ALL SCENARIO TESTS PASSED")
