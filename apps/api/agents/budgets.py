from __future__ import annotations


class StepBudget:
    def __init__(self, max_steps: int = 10):
        self.max_steps = max_steps
        self.steps_used = 0
        self.loop_detected = False

    def increment(self) -> bool:
        self.steps_used += 1
        if self.steps_used >= self.max_steps:
            self.loop_detected = True
            return False
        return True

    def can_continue(self) -> bool:
        return self.steps_used < self.max_steps and not self.loop_detected


class TokenBudget:
    def __init__(self, max_tokens: int = 8000):
        self.max_tokens = max_tokens
        self.tokens_used = 0

    def add(self, tokens: int) -> bool:
        self.tokens_used += tokens
        return self.tokens_used <= self.max_tokens

    def can_continue(self) -> bool:
        return self.tokens_used < self.max_tokens
