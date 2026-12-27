"""Everything Recourse knows about comment moderation: the inputs, the model, the decision rule and what to watch.

Set RECOURSE_DECISIONS=comments to use it, and install its packages with `uv sync --group comments`.
"""
import hashlib
import io
import json
import zipfile
from pathlib import Path

import torch
from pydantic import BaseModel, ConfigDict, Field
from safetensors.torch import load
from tokenizers import Tokenizer
from transformers import BertConfig, BertForSequenceClassification

FILES = ("config.json", "model.safetensors", "tokenizer.json")
NUMBER_FIELDS = set()
TEXT_FIELDS = {"reply", "quote"}

torch.set_num_threads(1)  # so that the order of additions, and so the score, is the same each time


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    reply: str = Field(max_length=10_000)
    quote: str | None = Field(max_length=10_000)  # the comment it answers. The model must not see it.


def features(inputs: dict) -> list[str]:
    return [inputs["reply"]]


def pack(files: dict[str, bytes]) -> bytes:
    """One file for the whole model. The same parts always give the same fingerprint."""
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        for name in FILES:
            archive.writestr(zipfile.ZipInfo(name), files[name])
    return body.getvalue()


def open_model(body: bytes) -> tuple[Tokenizer, BertForSequenceClassification]:
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        config, weights, tokenizer = (archive.read(name) for name in FILES)
    network = BertForSequenceClassification(BertConfig(**json.loads(config)))
    network.load_state_dict(load(weights))
    return Tokenizer.from_str(tokenizer.decode()), network.eval()


def score(opened: tuple, features: list[str]) -> float:
    """How likely the reply is toxic. One at a time: scoring in groups changes the last digits."""
    tokenizer, network = opened
    words = tokenizer.encode(features[0])
    with torch.inference_mode():
        found = network(input_ids=torch.tensor([words.ids]), attention_mask=torch.tensor([words.attention_mask])).logits
    return float(torch.sigmoid(found[0, 0]))


def answer(score: float, cutoff: float) -> str:
    return "removed" if score >= cutoff else "kept"


def harmed(original: str, corrected: str) -> bool:
    """Whether the comment was removed but should have stayed."""
    return original == "removed" and corrected == "kept"


def measures(row: dict) -> dict[str, float]:
    """What the monitor watches in one decision."""
    reply = row["inputs"]["reply"]
    odd = sum(not (each.isascii() and each.isprintable() or each.isspace()) for each in reply)
    return {
        "reply length": len(reply),
        "share of odd symbols": odd / max(len(reply), 1),
        "share removed": float(row["answer"] == "removed"),
    }


CODE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
