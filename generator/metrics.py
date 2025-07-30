from dataclasses import dataclass, asdict
from typing import List

@dataclass
class StepLog:
    step: str
    prompt: str
    response: str
    duration: float
    tokens: int
    status: str


_LOGS: List[StepLog] = []


def log(step: str, prompt: str, response: str, duration: float, status: str) -> None:
    tokens = len(prompt.split()) + len(response.split())
    _LOGS.append(StepLog(step, prompt, response, duration, tokens, status))


def reset() -> None:
    _LOGS.clear()


def get() -> List[dict]:
    return [asdict(log) for log in _LOGS]
