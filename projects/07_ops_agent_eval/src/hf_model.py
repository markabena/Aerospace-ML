"""An open-weight model from Hugging Face, answering many conversations at once.

Needs torch and transformers, so it is only imported on the GPU machine.
"""
import gc

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, StoppingCriteria, StoppingCriteriaList
from transformers.integrations import sdpa_attention

from .agent import cut_after_call

TEMPERATURE = 0.7
TOP_P = 0.95
# A cap for replies that never reach a call. 400 was too low: it cut Granite off mid-reasoning.
MAX_NEW_TOKENS = 1200


def avoid_slow_attention():
    """Keep old GPUs such as the T4 on the memory-saving attention code.

    A conversation run on its own has no padding mask, and transformers then asks
    PyTorch for grouped-query attention. Before PyTorch 2.14 a T4 can only do that with the
    plain "math" code, whose memory grows with the square of the length. Saying no here makes
    a single conversation take the same route as a padded batch. The answer is the same.
    """
    if torch.cuda.is_available() and torch.cuda.get_device_capability(0) < (8, 0):
        sdpa_attention.use_gqa_in_sdpa = lambda attention_mask, key, value: False


def memory_note():
    """Free and total memory of each GPU, for error messages."""
    parts = []
    for i in range(torch.cuda.device_count()):
        free, total = torch.cuda.mem_get_info(i)
        parts.append(f"GPU {i}: {free / 1e9:.1f} of {total / 1e9:.1f} GB free")
    return ", ".join(parts)


class CallComplete(StoppingCriteria):
    """Stops each conversation as soon as its reply holds one complete tool call."""

    def __init__(self, tokenizer, prompt_length):
        self.tokenizer, self.start, self.done = tokenizer, prompt_length, None

    def __call__(self, input_ids, scores, **kwargs):
        if self.done is None:
            self.done = [False] * len(input_ids)
        for i, last in enumerate(input_ids[:, -1:].tolist()):
            # A call can only become complete on a token with a closing bracket.
            if not self.done[i] and "}" in self.tokenizer.decode(last):
                self.done[i] = cut_after_call(self.tokenizer.decode(input_ids[i, self.start:])) is not None
        return torch.tensor(self.done, device=input_ids.device)


class HFModel:
    def __init__(self, spec, max_batch_tokens=24000):
        """spec: {'name': ..., 'revision': ...}. The revision pins the exact weights."""
        avoid_slow_attention()
        self.spec = spec
        self.max_batch_tokens = max_batch_tokens
        self.tokenizer = AutoTokenizer.from_pretrained(spec["name"], revision=spec["revision"])
        self.tokenizer.padding_side = "left"        # so every reply starts right after its prompt
        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        self.model, self.dtype = self._load()
        # Some models list a stop token that is not the one ending a chat message.
        # Without both, they would run on and invent the simulator's next answer.
        stop = self.model.generation_config.eos_token_id
        stop = stop if isinstance(stop, list) else [stop]
        self.stop_tokens = sorted({s for s in stop + [self.tokenizer.eos_token_id] if s is not None})
        self.info = {"revision": spec["revision"], "dtype": str(self.dtype), "temperature": TEMPERATURE,
                     "top_p": TOP_P, "max_new_tokens": MAX_NEW_TOKENS, "thinking": False}
        print("Loaded", spec["name"], self.dtype, flush=True)

    def _load(self):
        """Half precision. float16 is the fast choice on a T4, but it can overflow
        in models trained in bfloat16, so it is tested and bfloat16 is the fallback."""
        cuda = torch.cuda.is_available()
        for dtype in ([torch.float16, torch.bfloat16] if cuda else [torch.float32]):
            model = AutoModelForCausalLM.from_pretrained(
                self.spec["name"], revision=self.spec["revision"], dtype=dtype,
                device_map="auto" if cuda else None).eval()
            ids = self._encode([[{"role": "user", "content": "Say hello. " * 200}]]).to(model.device)
            with torch.no_grad():
                healthy = torch.isfinite(model(**ids).logits).all().item()
            if healthy:
                return model, dtype
            print(f"{dtype} overflows in this model, trying the next format", flush=True)
            del model
            self._free()
        raise RuntimeError(f"{self.spec['name']} gives broken numbers in every format tried.")

    def _encode(self, conversations):
        texts = [self.tokenizer.apply_chat_template(c, tokenize=False, add_generation_prompt=True,
                                                    enable_thinking=False) for c in conversations]
        return self.tokenizer(texts, return_tensors="pt", padding=True, add_special_tokens=False)

    def set_seed(self, seed):
        torch.manual_seed(seed)

    def reply_batch(self, conversations):
        """Replies in the same order. Long conversations are put into smaller batches."""
        sizes = [len(self._encode([c])["input_ids"][0]) for c in conversations]
        order = sorted(range(len(conversations)), key=lambda i: -sizes[i])
        replies = [None] * len(conversations)
        print(f"  {len(conversations)} conversations, longest {max(sizes)} tokens", flush=True)
        while order:
            fits = max(1, self.max_batch_tokens // (sizes[order[0]] + MAX_NEW_TOKENS))
            batch, order = order[:fits], order[fits:]
            for i, text in zip(batch, self._generate([conversations[i] for i in batch])):
                replies[i] = text
        return replies

    def _generate(self, conversations, **options):
        options = options or {"do_sample": True, "temperature": TEMPERATURE, "top_p": TOP_P, "top_k": 0}
        ids = self._encode(conversations).to(self.model.device)
        length = ids["input_ids"].shape[1]
        stop = StoppingCriteriaList([CallComplete(self.tokenizer, length)])
        try:
            with torch.no_grad():
                out = self.model.generate(**ids, max_new_tokens=MAX_NEW_TOKENS,
                                          pad_token_id=self.tokenizer.pad_token_id,
                                          eos_token_id=self.stop_tokens, stopping_criteria=stop, **options)
        except torch.OutOfMemoryError as error:
            out, reason = None, str(error)
        if out is None:     # handled outside the except block so the memory is really released
            del ids
            self._free()
            if len(conversations) == 1:
                raise RuntimeError(f"Out of GPU memory on a single conversation of {length} tokens. "
                                   f"After clean-up: {memory_note()}. {reason}")
            half = len(conversations) // 2
            print(f"GPU memory full, splitting a batch of {len(conversations)} x {length} tokens", flush=True)
            return self._generate(conversations[:half], **options) + self._generate(conversations[half:], **options)
        texts = self.tokenizer.batch_decode(out[:, length:], skip_special_tokens=True)
        return [cut_after_call(text) or text for text in texts]

    def close(self):
        self.model = None
        self._free()

    @staticmethod
    def _free():
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
