from typing import Protocol


class ModelClient(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str:
        """Return response text. Provider HTTP adapters will implement this later."""
        ...
