"""Closed arithmetic interpreter for animation skills. No host calls or control flow."""
import json
import math
import operator
from hashlib import sha256

from .contracts import Error

UNARY = {"sin": math.sin, "cos": math.cos, "abs": abs, "exp": math.exp}
BINARY = {"+": operator.add, "-": operator.sub, "*": operator.mul}
OUTPUT = "generated/motion.json"


def motion_resource(program: bytes):
    try:
        if len(program) > 4096:
            raise ValueError
        tokens = program.decode("ascii").split()
        if len(tokens) > 128:
            raise ValueError
        values = []
        for index in range(61):
            stack = []
            for token in tokens:
                if token in UNARY:
                    x = UNARY[token](stack.pop())
                elif token in BINARY:
                    right = stack.pop()
                    x = BINARY[token](stack.pop(), right)
                else:
                    x = index / 60 if token == "t" else float(token)
                if not abs(x) <= 10000:
                    raise ValueError
                stack.append(x)
            if len(stack) != 1 or abs(stack[0]) > 8:
                raise ValueError
            values.append(round(stack[0], 6))
    except (ValueError, IndexError, OverflowError):
        raise Error("SKILL_INVALID", "Invalid or out-of-range motion.avs program.", 422) from None
    result = json.dumps({"version": "1.0", "normalized_step": "1/60", "samples": values}, separators=(",", ":"))
    return result, {"runtime": "motion_v1", "program_sha256": sha256(program).hexdigest(),
                    "output_sha256": sha256(result.encode()).hexdigest(), "path": OUTPUT, "samples": values}
