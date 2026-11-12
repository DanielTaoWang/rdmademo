from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Document:
    id: str
    text: str
    title: dict[str, str]
    questions: list[dict[str, str]]
    # How answers should read (e.g. their length); appended to each question.
    answer_style: str | None
    # Shown next to each lane's title; measured on the SSD, not computed.
    cache_size_gb: float | None


def load_documents(root: Path) -> dict[str, Document]:
    """Each document is a folder holding document.md (English text) and meta.yaml."""
    documents = {}
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        meta = yaml.safe_load((folder / "meta.yaml").read_text(encoding="utf-8"))
        documents[folder.name] = Document(
            id=folder.name,
            text=(folder / "document.md").read_text(encoding="utf-8"),
            title=meta["title"],
            questions=meta.get("questions", []),
            answer_style=meta.get("answer_style"),
            cache_size_gb=meta.get("cache_size_gb"),
        )
    return documents
