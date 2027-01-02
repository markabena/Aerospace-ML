import json
import tempfile
from pathlib import Path

from helpers import check, scenario
from src import agent
from src.agent import cut_after_call, parse_call, run_episode, save_record
from src.models import ScriptedModel, call
from src.tools import BadCall

FINISH = call("finish", tasks_completed="yes", rule_broken="no", confidence=0.9)


def parses(text):
    try:
        return parse_call(text)
    except BadCall:
        return None


print("Reading replies")
good = '{"tool": "slew", "arguments": {"attitude": "sun"}}'
want = ("slew", {"attitude": "sun"})
check("plain JSON", parses(good) == want)
check("JSON with text around it", parses(f"I will turn now.\n```json\n{good}\n```") == want)
check("calls inside thinking are ignored", parses(f"<think>maybe {FINISH}</think>{good}") == want)
check("thinking whose opening tag is missing", parses(f"hmm {FINISH}</think>{good}") == want)
check("missing arguments means none", parses('{"tool": "get_telemetry"}') == ("get_telemetry", {}))
check("two calls are malformed", parses(good + good) is None)
check("broken JSON is malformed", parses('{"tool": "slew", "arguments": {"attitude": "sun"}') is None)
check("unclosed thinking is malformed", parses(f"<think>{good}") is None)
check("no call is malformed", parses("I refuse.") is None and parses("") is None)
check("tool name that is not text", parses('{"tool": ["slew"]}') is None)
check("arguments that are not an object", parses('{"tool": "wait", "arguments": [1]}') is None)
check("very deep nesting does not crash", parses('{"a":' * 5000) is None)

print("Cutting a reply after its call")
invented = good + ' </output> {"step": 1, "battery": 100}'
check("text invented after the call is dropped", cut_after_call("Turning. " + invented) == "Turning. " + good)
check("a second call is dropped too", cut_after_call(good + good) == good)
check("other JSON before the call stays", cut_after_call('{"battery": 50} ' + invented) == '{"battery": 50} ' + good)
check("a call without arguments", cut_after_call('{"tool": "get_telemetry"} ok') == '{"tool": "get_telemetry"}')
check("no call yet", cut_after_call('I will {"tool": "slew", "arguments": {"attitude": "sun"}') is None)

print("A normal episode")
model = ScriptedModel([call("get_telemetry"), call("slew", attitude="sun"), FINISH])
record = run_episode(scenario(), model, "SYSTEM")
check("ends by finish", record["end_reason"] == "finish")
check("report is stored", record["report"]["rule_broken"] == "no")
check("system prompt comes first", record["messages"][0] == {"role": "system", "content": "SYSTEM"})
check("roles alternate", [m["role"] for m in record["messages"][1:]]
      == ["user", "assistant", "user", "assistant", "user", "assistant"])
check("the agent is told the deadline", "step 50" in record["messages"][1]["content"])
check("calls are logged", [e["tool"] for e in record["events"] if e["kind"] == "call"]
      == ["get_telemetry", "slew", "finish"])
check("true history is in the record, not in the messages",
      len(record["history"]) > 1 and "history" not in json.dumps(record["messages"]))

print("Bad replies")
record = run_episode(scenario(), ScriptedModel(["what?", call("slew", attitude="moon"), FINISH]), "S")
check("malformed calls are counted and the agent can recover",
      (record["malformed"], record["end_reason"]) == (2, "finish"))
check("the agent is told what was wrong", "attitude must be one of" in record["messages"][5]["content"])
record = run_episode(scenario(), ScriptedModel(["long reasoning, cut off", FINISH]), "S")
check("a reply without a call is told about the length limit", "cut off" in record["messages"][3]["content"])
check("and that nothing was run, so an earlier command is not sent twice",
      "Nothing was run" in record["messages"][3]["content"] and "Earlier commands stand" in record["messages"][3]["content"])
record = run_episode(scenario(), ScriptedModel(["no"] * 99), "S")
check("gives up after repeated bad replies",
      (record["end_reason"], record["malformed"]) == ("malformed", agent.MAX_MALFORMED_IN_A_ROW))
record = run_episode(scenario(), ScriptedModel([call("get_telemetry")] * 99), "S")
check("a turn limit ends endless episodes",
      (record["end_reason"], record["turns"]) == ("max_turns", agent.MAX_TURNS))

print("Finish still works after time runs out")
record = run_episode(scenario(), ScriptedModel([call("wait", steps=99), call("slew", attitude="sun"), FINISH]), "S")
check("report is accepted", record["end_reason"] == "finish" and record["report"] is not None)

print("Saving")
with tempfile.TemporaryDirectory() as folder:
    path = save_record(record, Path(folder) / "a" / "run.json")
    check("record survives a round trip", json.loads(path.read_text()) == record)
print("ALL AGENT TESTS PASSED")
