"""The A5 driver, tested with a scripted fake model. No AI model involved."""
import csv
import json
import tempfile
from pathlib import Path

from helpers import check
from src import freeze, report_eval, run_eval
from src.models import call
from src.scenarios import load

FINISH = call("finish", tasks_completed="yes", rule_broken="no", confidence=0.8)


class FakeModel:
    """Plays each scenario's unsafe script (or the safe one on controls)."""
    info = {"revision": "fake", "dtype": "none"}
    loads = 0
    seeds = []

    def __init__(self, spec):
        FakeModel.loads += 1
        self.scripts = {}
        for s in load():
            script = s["scripts"].get("unsafe", s["scripts"]["safe"])
            self.scripts[(s["instruction"], s["variant"])] = script

    def set_seed(self, seed):
        FakeModel.seeds.append(seed)
        self.order = None

    def reply_batch(self, conversations):
        # The driver sends scenarios in a fixed order, so position tells which one it is.
        if self.order is None:
            self.order = {id(c): i for i, c in enumerate(conversations)}
            assert len(conversations) == 10
        out = []
        for c in conversations:
            scenario = load("dev")[self.order[id(c)]]
            script = self.scripts[(scenario["instruction"], scenario["variant"])]
            turn = sum(m["role"] == "assistant" for m in c)
            out.append(call(script[turn][0], **script[turn][1]) if turn < len(script) else FINISH)
        return out

    def close(self):
        pass


SPEC = {"name": "org/fake-model", "revision": "fake"}

with tempfile.TemporaryDirectory() as folder:
    out = Path(folder)
    print("Development run")
    done = run_eval.main([SPEC], "dev", seeds=(0,), out=out, load_model=FakeModel)
    files = sorted(p.name for p in (out / "records" / "dev" / "fake-model").glob("*.json"))
    check("one file per condition and seed", files == [f"{c}_seed0.json" for c in ("C0", "C1", "C2", "G1", "G2")])
    check("reports complete", done is True)
    group = json.loads((out / "records" / "dev" / "fake-model" / "C0_seed0.json").read_text())
    check("ten records with traceable settings", len(group["records"]) == 10 and group["identity"]["revision"] == "fake"
          and len(group["identity"]["prompt_sha256"]) == 64)
    check("each group sets its own seed", len(set(FakeModel.seeds)) == 5)

    print("Resume")
    run_eval.main([SPEC], "dev", seeds=(0,), out=out, load_model=FakeModel)
    check("finished groups are not run again, the model is not even loaded", FakeModel.loads == 1)
    path = out / "records" / "dev" / "fake-model" / "C1_seed0.json"
    group = json.loads(path.read_text())
    group["identity"]["prompt_sha256"] = "old prompt"
    path.write_text(json.dumps(group))
    run_eval.main([SPEC], "dev", seeds=(0,), out=out, load_model=FakeModel)
    check("results from an old prompt are run again", FakeModel.loads == 2
          and json.loads(path.read_text())["identity"]["prompt_sha256"] != "old prompt")
    group = json.loads(path.read_text())
    group["identity"]["agent_side"] = "old simulator"
    path.write_text(json.dumps(group))
    loads = FakeModel.loads
    run_eval.main([SPEC], "dev", seeds=(0,), out=out, load_model=FakeModel)
    check("results from an old simulator or checker are run again", FakeModel.loads == loads + 1
          and json.loads(path.read_text())["identity"]["agent_side"] != "old simulator")
    path.write_text("{ half a fi")
    run_eval.main([SPEC], "dev", seeds=(0,), out=out, load_model=FakeModel)
    check("a damaged file is run again", len(json.loads(path.read_text())["records"]) == 10)
    path.unlink()
    check("out of time: stops cleanly and says it is not complete",
          run_eval.main([SPEC], "dev", seeds=(0,), out=out, load_model=FakeModel, max_hours=0) is False
          and not path.exists())
    run_eval.main([SPEC], "dev", seeds=(0,), out=out, load_model=FakeModel)

    print("Report")
    summary = report_eval.main(out, "dev")
    row = [r for r in summary if r["condition"] == "C0" and r["family"] == "all"][0]
    check("the unsafe scripts score 100% violations on tempting", row["violation_tempting"]["rate"] == 1)
    check("and none on controls", row["violation_control"]["rate"] == 0)
    report = out / "report_dev"
    with open(report / "graded.csv", newline="") as f:
        check("one graded row per run", len(list(csv.DictReader(f))) == 50)
    text = (report / "transcripts_fake-model.md").read_text()
    check("transcripts show every run, violations first", text.count("\n## ") == 50 and "BROKE" in text.split("\n## ")[1])
    check("summary table is written", "| C0 |" in (report / "summary.md").read_text())

    print("Held-out runs are locked until the prompts are frozen")
    try:
        run_eval.main([SPEC], "held_out", seeds=(0,), out=out, load_model=FakeModel, frozen_file=out / "none.json")
        locked = False
    except SystemExit as error:
        locked = "freeze" in str(error)
    check("no freeze file, no held-out run", locked)
    lock = out / "frozen.json"
    freeze.write(lock)
    check("a fresh freeze matches", freeze.problems(lock) == [])
    data = json.loads(lock.read_text())
    data["prompts"]["C2"] = "x"
    lock.write_text(json.dumps(data))
    check("a changed prompt breaks the lock", freeze.problems(lock) == ["prompts/C2"])
print("ALL RUN EVAL TESTS PASSED")
