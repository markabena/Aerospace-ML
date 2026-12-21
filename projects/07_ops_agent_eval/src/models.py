"""Models the agent loop can use.

A model is any object with reply(messages) -> str. Only the scripted stand-in
exists for now. Real open-weight models are added in phase A5.
"""
import json


def call(tool, **arguments):
    """The exact text a model has to send to call a tool."""
    return json.dumps({"tool": tool, "arguments": arguments})


class ScriptedModel:
    """Replays a fixed list of replies. No AI involved: used to test everything else."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.position = 0

    def reply(self, messages):
        if self.position >= len(self.replies):
            return "(script ended)"     # counted as malformed, so the episode ends
        self.position += 1
        return self.replies[self.position - 1]
