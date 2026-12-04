"""Prompt templates.

``instruction`` is the exact format used during SFT/DPO training
(``### Input:\\n{q}\\n### Response:\\n``). ``raw`` sends the text unchanged, which is
how the 500-question evaluation was generated.
"""
from __future__ import annotations

from typing import Literal

Template = Literal["instruction", "raw"]


def build_prompt(text: str, template: Template = "instruction") -> str:
    text = text.strip()
    if template == "raw":
        return text
    return f"### Input:\n{text}\n### Response:\n"
