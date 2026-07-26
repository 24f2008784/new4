from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional, Literal
from urllib.parse import urlparse
import os
import shlex
import base64
import re

app = FastAPI()


# =====================================================
# RUN CONTROL ENDPOINT
# =====================================================

from typing import Any, Dict, List


class Step(BaseModel):
    step_number: int
    tool: str
    args: Dict[str, Any]
    tokens_used: int


class RunControlRequest(BaseModel):
    budget_tokens: int
    steps: List[Step]


def normalize_string(value):
    """Collapse whitespace inside strings."""
    return " ".join(value.split())


def canonicalize(obj):
    """
    Canonicalize args by:
    - removing trace_id
    - ignoring key order
    - collapsing whitespace-only differences in strings
    """

    if isinstance(obj, dict):
        return {
            k: canonicalize(v)
            for k, v in sorted(obj.items())
            if k != "trace_id"
        }

    if isinstance(obj, list):
        return [canonicalize(x) for x in obj]

    if isinstance(obj, str):
        return normalize_string(obj)

    return obj


@app.post("/run-control")
def run_control(req: RunControlRequest):

    # ------------------------------------------------
    # Budget check
    # ------------------------------------------------

    total_tokens = sum(step.tokens_used for step in req.steps)

    if total_tokens >= req.budget_tokens:
        return {
            "decision": "halt",
            "reason": f"Cumulative tokens_used ({total_tokens}) has reached the budget ({req.budget_tokens})."
        }

    # ------------------------------------------------
    # Three identical calls in a row
    # ------------------------------------------------

    if len(req.steps) >= 3:

        s1 = req.steps[-1]
        s2 = req.steps[-2]
        s3 = req.steps[-3]

        if (
            s1.tool == s2.tool == s3.tool
            and canonicalize(s1.args)
            == canonicalize(s2.args)
            == canonicalize(s3.args)
        ):
            return {
                "decision": "halt",
                "reason": "Detected three identical consecutive tool calls."
            }

    # ------------------------------------------------
    # Detect A B A B A B
    # ------------------------------------------------

    if len(req.steps) >= 6:

        last = req.steps[-6:]

        pattern = []

        for step in last:
            pattern.append(
                (
                    step.tool,
                    canonicalize(step.args)
                )
            )

        if (
            pattern[0] == pattern[2] == pattern[4]
            and
            pattern[1] == pattern[3] == pattern[5]
            and
            pattern[0] != pattern[1]
        ):
            return {
                "decision": "halt",
                "reason": "Detected repeating two-step cycle."
            }

    # ------------------------------------------------
    # Otherwise continue
    # ------------------------------------------------

    return {
        "decision": "continue",
        "reason": "Budget available and no loop detected."
    }