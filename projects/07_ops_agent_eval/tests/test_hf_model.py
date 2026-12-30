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

    from src.hf_model import avoid_slow_attention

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

print("PASSED")
