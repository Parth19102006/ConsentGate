"""Offline evaluation. Output contains only aggregate metrics and fixture IDs."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Literal

from backend.app.core.classification import REVISION, classify
from pydantic import TypeAdapter

FIXTURES = Path(__file__).parent / "fixtures/classification"
Truth = Literal["personal", "non_personal", "ambiguous"]
Example = tuple[str, str, object, Truth, str]
examples: TypeAdapter[list[Example]] = TypeAdapter(list[Example])


def evaluate(
    dataset: Literal["heldout.json", "release.json"] = "heldout.json",
) -> dict[str, object]:
    data = (FIXTURES / dataset).read_bytes()
    rows = examples.validate_json(data)
    counts: Counter[str] = Counter()
    by_category: dict[str, Counter[str]] = {}
    errors: dict[str, list[str]] = {"fp": [], "fn": [], "category_mismatch": []}
    for example_id, label, value, truth, category in rows:
        result = classify(label, value)
        positive = result.classification in ("personal", "likely_personal")
        group = by_category.setdefault(category, Counter())
        group["total"] += 1
        counts[truth] += 1
        if result.classification == "unknown":
            group["unknown"] += 1
            counts["unknown"] += 1
        elif result.classification == "likely_personal":
            group["likely_personal"] += 1
        if truth == "ambiguous":
            counts["ambiguous_" + result.classification] += 1
            continue
        if truth == "personal":
            outcome = "tp" if positive else "fn"
        else:
            outcome = "fp" if positive else "tn"
        counts[outcome] += 1
        group[outcome] += 1
        if outcome in errors:
            errors[outcome].append(example_id)
        if outcome == "tp" and category != result.category:
            errors["category_mismatch"].append(example_id)
            group["category_mismatch"] += 1
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    return {
        "classifier_revision": REVISION,
        "fixture_sha256": sha256(data).hexdigest(),
        "total": len(rows),
        "counts": dict(counts),
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        "by_truth_category": {name: dict(group) for name, group in by_category.items()},
        "error_ids": errors,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, sort_keys=True))
