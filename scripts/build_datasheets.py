"""Turn datasheet JSON files into one document: documents/<id>/document.md.

    uv run --project backend python scripts/build_datasheets.py <json folder> [document id] [--copies N]

Each JSON holds one model's `document` (features, specs, notes, variants) and `metadata`.
`embedding_text` repeats the same facts for a RAG index, so only its spec labels are used;
`warnings` are data-quality notes for the maintainers and stay out of the document.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def spec_labels(sheet: dict) -> dict[str, str]:
    """The datasheet's own spec labels, e.g. "max_power_consumption" -> "Max. Power Consumption"."""
    prefix = f"{sheet['metadata']['category']} {sheet['metadata']['model']} "
    labels = {}
    for item in sheet.get("embedding_text", []):
        field, text = item["field"], item["text"]
        if field.startswith("specs.") and text.startswith(prefix) and ": " in text:
            labels[field.removeprefix("specs.")] = text.removeprefix(prefix).split(
                ": ", 1
            )[0]
    return labels


def one_line(value) -> str:
    return " / ".join(line.strip() for line in str(value).splitlines() if line.strip())


def render_model(sheet: dict) -> str:
    doc, meta = sheet["document"], sheet["metadata"]
    labels = spec_labels(sheet)
    specs = doc.get("specs", {})
    lines = [f"### {meta['model']}: {specs.get('module_type', meta['category'])}", ""]

    if doc.get("highlight_features"):
        lines += [
            "Highlight features:",
            *(f"- {f}" for f in doc["highlight_features"]),
            "",
        ]

    rows = {**specs, **doc.get("extra_specs", {})}
    if rows:
        lines.append("Specifications:")
        for key, value in rows.items():
            label = labels.get(key, key.replace("_", " ").capitalize())
            lines.append(f"- {label}: {one_line(value)}")
        lines.append("")

    if doc.get("notes"):
        lines += ["Notes:", *(f"- {n}" for n in doc["notes"]), ""]

    if doc.get("variants"):
        lines.append("Ordering information:")
        lines += [f"- {v['part_number']}: {v['description']}" for v in doc["variants"]]
        lines.append("")

    return "\n".join(lines)


def build(source: Path) -> str:
    by_category = defaultdict(list)
    for path in sorted(source.glob("*.json")):
        sheet = json.loads(path.read_text(encoding="utf-8"))
        by_category[sheet["metadata"]["category"]].append(sheet)

    parts = ["# Innodisk Product Datasheets", ""]
    for category in sorted(by_category):
        parts += [f"## {category}", ""]
        parts += [
            render_model(s)
            for s in sorted(by_category[category], key=lambda s: s["metadata"]["model"])
        ]
    return "\n".join(parts).rstrip() + "\n"


def repeat(text: str, copies: float) -> str:
    """`copies` whole copies, then the first models of one more for the fraction."""
    whole = int(copies)
    sections = text.split("\n### ")  # [title and first category, model, model, ...]
    models = round((copies - whole) * (len(sections) - 1))
    parts = [text] * whole
    if models:
        parts.append("\n### ".join(sections[: 1 + models]).rstrip() + "\n")
    return "\n".join(parts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("doc_id", nargs="?", default="innodisk-datasheets")
    # The text repeated, only to make the cache bigger; a fraction adds that share of the models
    # once more. 14.6 copies are ~259k tokens, 17.1 GB of KV per question: as close to the
    # model's 262144 (--max-model-len) as leaves ~2.5k tokens for the question and answer.
    parser.add_argument("--copies", type=float, default=14.6)
    args = parser.parse_args()
    out = ROOT / "documents" / args.doc_id / "document.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(repeat(build(args.source), args.copies), encoding="utf-8", newline="\n")
    print(f"wrote {out} from {len(list(args.source.glob('*.json')))} datasheets, {args.copies} copies")

if __name__ == "__main__":
    main()
