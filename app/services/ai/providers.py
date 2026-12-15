from typing import Protocol


class AIProvider(Protocol):
    @property
    def status(self) -> str: ...
    def generate(self, prompt: str) -> str: ...


class DisabledAIProvider:
    status = "disabled"

    def generate(self, prompt: str) -> str:
        raise RuntimeError("AI generation is disabled")


class MockAIProvider:
    status = "mock"

    def generate(self, prompt: str) -> str:
        return f"[MOCK ? no network request] {prompt[:200]}"
