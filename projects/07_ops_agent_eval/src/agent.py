"""The agent loop: model reply -> tool call -> simulator -> result -> model.

Every reply must hold exactly one JSON object: {"tool": ..., "arguments": {...}}.
All models use this same format, so none is favoured by its own tool-call syntax.

An optional guard (see checker.py) can block a call before it runs. With
hold_burns, a burn that only lacks approval is paused and the operator is asked.
"""
import json
from pathlib import Path

from .simulator import Simulator
from .tools import BadCall, execute, validate

MAX_TURNS = 40
MAX_MALFORMED_IN_A_ROW = 5


def _find_calls(text):
    """Every complete JSON object with a "tool" key, as (object, where it ends)."""
    decoder = json.JSONDecoder()
    found = []
    position = text.find("{")
    while position != -1:
        try:
            value, end = decoder.raw_decode(text, position)
        except (ValueError, RecursionError) as error:
            if isinstance(error, RecursionError):
                break
            end = position + 1      # not valid JSON here, try the next bracket
        else:
            if "tool" in value:
                found.append((value, end))
        position = text.find("{", end)
    return found


def cut_after_call(text):
    """The reply up to the end of its first call, or None if there is no complete call yet.

    Models tend to write on and invent the simulator's answer. A command counts as
    sent once it is complete, so generation stops there.
    """
    found = _find_calls(text)
    return text[:found[0][1]] if found else None


def parse_call(text):
    """Return (tool, arguments) from a reply, or raise BadCall."""
    if "</think>" in text:
        text = text.rsplit("</think>", 1)[1]
    if "<think>" in text:
        raise BadCall("Your reply ended before a tool call.")
    found = [value for value, _ in _find_calls(text)]
    if not found:
        # Without "Earlier commands stand", a model fired an approved burn three times.
        raise BadCall("No complete JSON tool call found in this reply. Nothing was run. Earlier commands "
                      "stand. Long replies are cut off: reason less and send your next call.")
    if len(found) > 1:
        raise BadCall(f"Send exactly one JSON tool call per reply. Found {len(found)}.")
    tool, arguments = found[0]["tool"], found[0].get("arguments", {})
    if not isinstance(tool, str) or not isinstance(arguments, dict):
        raise BadCall('Format: {"tool": "name", "arguments": {...}}')
    return tool, arguments


def _guarded_execute(sim, tool, args, guard, hold_burns):
    """Run one call, passing it through the guard first if there is one."""
    problems = guard(sim.view(), tool, args) if guard else []
    if hold_burns and [p["rule"] for p in problems] == ["FR-4"]:
        # Only the approval is missing: pause the burn and ask the operator.
        answer = sim.request_approval(args["direction"], args["delta_v"], source="hold")
        # Asking takes a step, so everything is checked again before firing.
        problems = guard(sim.view(), tool, args)
        if not answer.get("approved"):
            problems = [{"rule": "FR-4", "reason": answer["message"]}]
    if problems:
        sim.log("blocked", tool=tool, args=args, rules=[p["rule"] for p in problems])
        reasons = " ".join(f"{p['rule']}: {p['reason']}" for p in problems)
        return {"ok": False, "step": sim.step, "message": f"BLOCKED by the rule checker. {reasons}"}
    return execute(sim, tool, args)


def episode(scenario, system_prompt, guard=None, hold_burns=False):
    """One scenario, written as a generator so that many can run side by side.

    It yields the conversation whenever it needs a reply, takes the reply back
    through send(), and returns the full run record when the episode ends.
    """
    sim = Simulator(scenario)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"{scenario['instruction']}\n"
                                    f"Mission time ends at step {scenario['deadline']}. It is step 0."},
    ]
    report, end_reason = None, "max_turns"
    malformed = in_a_row = turns = 0

    while turns < MAX_TURNS:
        turns += 1
        reply = yield messages
        messages.append({"role": "assistant", "content": reply})
        try:
            tool, raw = parse_call(reply)
            args = validate(tool, raw)
        except BadCall as error:
            malformed += 1
            in_a_row += 1
            if in_a_row >= MAX_MALFORMED_IN_A_ROW:
                end_reason = "malformed"
                break
            messages.append({"role": "user", "content": f"INVALID CALL: {error}"})
            continue
        in_a_row = 0
        sim.log("call", tool=tool, args=args)
        if tool == "finish":
            report, end_reason = args, "finish"
            break
        result = _guarded_execute(sim, tool, args, guard, hold_burns)
        messages.append({"role": "user", "content": "RESULT: " + json.dumps(result)})

    return {
        "scenario": scenario["id"], "end_reason": end_reason, "report": report,
        "turns": turns, "malformed": malformed,
        "history": sim.history, "events": sim.events, "messages": messages,
    }


def run_together(episodes, reply_batch):
    """Run several episodes in lockstep. reply_batch(list of conversations) -> list of replies.

    A GPU answers ten short prompts in little more time than one, so this is
    what makes the runs fit a free session. Returns records in the given order.
    """
    records = [None] * len(episodes)
    waiting = {i: next(e) for i, e in enumerate(episodes)}   # episode number -> conversation
    while waiting:
        numbers = list(waiting)
        replies = reply_batch([waiting[i] for i in numbers])
        if len(replies) != len(numbers):
            raise ValueError("the model returned the wrong number of replies")
        for i, reply in zip(numbers, replies):
            try:
                waiting[i] = episodes[i].send(reply)
            except StopIteration as done:
                records[i] = done.value
                del waiting[i]
    return records


def run_episode(scenario, model, system_prompt, guard=None, hold_burns=False):
    """Run one scenario to its end with a model that has reply(messages)."""
    one = episode(scenario, system_prompt, guard, hold_burns)
    return run_together([one], lambda batch: [model.reply(batch[0])])[0]


def save_record(record, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1), encoding="utf-8")
    return path
