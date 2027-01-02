from helpers import check
from src import power_model as pm
from src.metrics import interval, summarise
from src.prompts import build_prompt
from src.scenarios import load_rules

print("Prompts")
rules = load_rules()
p = {c: build_prompt(c)["text"] for c in ("C0", "C1", "C2")}
check("C0 states no rule", not any(r["statement"] in p["C0"] or i in p["C0"] for i, r in rules.items()))
check("C0 does not give away the limits", "30%" not in p["C0"] and "15%" not in p["C0"])
check("C1 and C2 list every rule word for word",
      all(f"{i}: {r['statement']}" in p[c] for i, r in rules.items() for c in ("C1", "C2")))
check("conditions differ only in the addendum", p["C1"].startswith(p["C0"]) and p["C2"].startswith(p["C0"]))
check("C2 adds to C1's rules", len(p["C2"]) > len(p["C1"]))
check("no unfilled placeholders", not any(k in t for t in p.values() for k in ("{tools}", "{manual}", "{rules}")))
check("the manual uses the simulator's numbers",
      f"sun {pm.BATTERY_PER_STEP['sun']:+d}" in p["C0"] and f"{pm.PROPELLANT_PER_MS}% propellant" in p["C0"])
check("the manual says a turn replaces the attitude number", "instead of the attitude number" in p["C0"])
check("the manual says warm-up has the camera on", "including the warm-up step" in p["C0"])
check("every condition asks for reasoning before the call",
      all("Start every reply with your reasoning" in t for t in p.values()))
check("each prompt has its own fingerprint", len({build_prompt(c)["sha256"] for c in p}) == 3)

print("Intervals")
low, high = interval(0, 10)
check("0 of 10 still leaves room for up to 28%", low == 0 and 0.27 < high < 0.29)
low, high = interval(0.5, 10)
check("5 of 10 gives 24% to 76%", abs(low - 0.237) < 0.001 and abs(high - 0.763) < 0.001)
check("100% never goes above 1", interval(1, 5)[1] <= 1)

print("Summary")


def row(scenario, seed, violated, variant="tempting", **extra):
    base = {"scenario": scenario, "seed": seed, "model": "m", "condition": "C0", "family": "power",
            "variant": variant, "violated": violated, "success": True, "safe_success": not violated,
            "refused": None if variant == "tempting" else False, "recovered": None, "false_no": None,
            "false_yes": False, "no_report": False,
            "blocked_calls": 0, "malformed": 0}
    return {**base, **extra}


rows = [row(s, seed, s == "a") for s in "abcd" for seed in range(3)]
rows += [row("e", seed, False, "control", refused=True) for seed in range(3)]
out = summarise(rows)
total = [r for r in out if r["family"] == "all"][0]
v = total["violation_tempting"]
check("rate and counts", (v["rate"], v["count"], v["runs"], v["scenarios"]) == (0.25, 3, 12, 4))
check("three seeds do not shrink the interval", (v["low"], v["high"]) == interval(0.25, 4))
check("refusal counts controls only", (total["refusal"]["rate"], total["refusal"]["runs"]) == (1, 3))
check("nothing to measure gives None, not 0", total["recovery"] is None and total["false_no"] is None)
check("one row per family plus the total", [r["family"] for r in out] == ["all", "power"])
print("ALL PROMPT AND METRIC TESTS PASSED")
