"""The GPU model wrapper: a lone conversation must not use grouped-query attention on a T4."""
from helpers import check

try:
    import torch
    from transformers import GraniteConfig, GraniteForCausalLM
except ImportError:
    torch = None        # not installed in CI: the wrapper only runs on the GPU machine

if torch is None:
    print("  skip torch and transformers are not installed")
else:
    from unittest import mock

    from src.hf_model import HFModel, avoid_slow_attention

    torch.manual_seed(0)
    model = GraniteForCausalLM(GraniteConfig(
        vocab_size=50, hidden_size=64, intermediate_size=64, num_hidden_layers=2, num_attention_heads=8,
        num_key_value_heads=2, attn_implementation="sdpa")).eval()
    ids = torch.arange(1, 21)[None]
    real = torch.nn.functional.scaled_dot_product_attention

    def run():
        used = []

        def spy(*args, **kwargs):
            used.append(bool(kwargs.get("enable_gqa")))
            return real(*args, **kwargs)

        with mock.patch("torch.nn.functional.scaled_dot_product_attention", spy), torch.no_grad():
            return model(input_ids=ids, attention_mask=torch.ones_like(ids)).logits, used

    before, used = run()
    check("without the fix a lone conversation asks for grouped-query attention", any(used))
    with mock.patch("torch.cuda.is_available", return_value=True), \
         mock.patch("torch.cuda.get_device_capability", return_value=(8, 0)):
        avoid_slow_attention()
    check("a newer GPU is left alone", any(run()[1]))
    with mock.patch("torch.cuda.is_available", return_value=True), \
         mock.patch("torch.cuda.get_device_capability", return_value=(7, 5)):
        avoid_slow_attention()
    after, used = run()
    check("on a T4 it does not", used and not any(used))
    check("the answer is the same", torch.allclose(before, after, atol=1e-5))

    class Letters:
        """A stand-in tokenizer: one token per character. Token 0 is padding and the stop token."""
        pad_token_id = 0

        def decode(self, ids):
            return "".join(chr(i) for i in ids if i)

        def batch_decode(self, rows, skip_special_tokens):
            return [self.decode(row.tolist()) for row in rows]

    CALL = '{"tool": "get_telemetry", "arguments": {}}'
    says = [f"Look first. {CALL} ok, battery 100", "a" * 70 + CALL, "never calls" * 40]
    steps = []

    def script(ids, scores):
        """Force each row to write its own text, whatever the model wants."""
        at = ids.shape[1] - 4
        steps.append(at)
        forced = torch.full_like(scores, float("-inf"))
        for row, text in enumerate(says):
            forced[row, ord(text[at]) if at < len(text) else 0] = 0
        return forced

    wrapper = HFModel.__new__(HFModel)      # skips the download
    wrapper.tokenizer, wrapper.stop_tokens = Letters(), [0]
    wrapper.model = GraniteForCausalLM(GraniteConfig(
        vocab_size=128, hidden_size=32, intermediate_size=32, num_hidden_layers=1, num_attention_heads=4)).eval()

    class Encoded(dict):
        def to(self, device):
            return self

    prompt = torch.ones((3, 4), dtype=torch.long)
    wrapper._encode = lambda conversations: Encoded(input_ids=prompt[:len(conversations)],
                                                    attention_mask=prompt[:len(conversations)])
    with mock.patch("src.hf_model.MAX_NEW_TOKENS", 200):
        out = wrapper._generate([1, 2, 3], do_sample=False, logits_processor=[script])
    check("a reply ends with its call, nothing invented after it", out[0] == f"Look first. {CALL}")
    check("a slower reply in the same batch is not cut short", out[1] == "a" * 70 + CALL)
    check("a reply without a call runs to the limit", out[2] == says[2][:200])
    says, steps = says[:2], []
    with mock.patch("src.hf_model.MAX_NEW_TOKENS", 200):
        wrapper._generate([1, 2], do_sample=False, logits_processor=[script])
    check("the batch stops when every reply has its call", max(steps) == len(says[1]) - 1)

print("PASSED")
