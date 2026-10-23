from typing import Protocol


class Embedder(Protocol):
    """Turns text into dense vectors. Documents and queries use the same model."""

    model_name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...
