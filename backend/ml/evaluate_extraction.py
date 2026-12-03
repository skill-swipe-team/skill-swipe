"""CLI for the NFR-07 offline evaluation of ML-1.

Examples:
    python -m backend.ml.evaluate_extraction --check-dataset
    python -m backend.ml.evaluate_extraction
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

# Running this file directly puts backend/ml on sys.path, not the project root.
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.ml.evaluation import (
    DEFAULT_DATASET,
    evaluate,
    load_examples,
    validate_examples,
)
from backend.ml.normalization import default_dictionary
from backend.ml.openrouter import (
    DEFAULT_MODEL,
    DEFAULT_PROMPT,
    OpenRouterError,
    extract_skills,
    load_prompt,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "ml" / "nfr07_report.json"


def display_path(path: Path) -> str:
    """Return a repo-relative path when possible, for portable reports."""
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate ML-1 against NFR-07")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--prompt", type=Path, default=DEFAULT_PROMPT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--model",
        default=os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL),
        help="OpenRouter model id (default: OPENROUTER_MODEL or %(default)s)",
    )
    parser.add_argument("--min-precision", type=float, default=0.7)
    parser.add_argument("--min-recall", type=float, default=0.7)
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Evaluate only the first N examples for a smoke run; disables the threshold gate",
    )
    parser.add_argument(
        "--check-dataset",
        action="store_true",
        help="Only validate the labeled dataset, without calling OpenRouter",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    args = build_parser().parse_args(argv)

    examples = load_examples(args.dataset)
    validate_examples(examples, default_dictionary())
    if args.check_dataset:
        print(f"Dataset OK: {len(examples)} examples")
        return

    token = os.getenv("OPENROUTER_TOKEN")
    if not token:
        raise SystemExit(
            "OPENROUTER_TOKEN is not set. Add it to .env or the environment."
        )
    if not args.prompt.is_file():
        raise SystemExit(f"Prompt file not found: {args.prompt}")

    prompt = load_prompt(args.prompt)
    selected = examples[: args.limit] if args.limit is not None else examples
    if not selected:
        raise SystemExit("No examples selected")

    def extractor(text: str):
        return extract_skills(
            text,
            prompt=prompt,
            token=token,
            model=args.model,
        )

    try:
        result = evaluate(selected, extractor)
    except OpenRouterError as error:
        raise SystemExit(str(error)) from error

    report = result.as_dict(
        model=args.model,
        prompt_version=args.prompt.stem,
        dataset=display_path(args.dataset),
        generated_at=datetime.now().astimezone().isoformat(),
    )
    report["thresholds"] = {
        "precision": args.min_precision,
        "recall": args.min_recall,
        "enforced": args.limit is None,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    metrics = result.metrics
    print(
        f"precision={metrics.precision:.3f} recall={metrics.recall:.3f} "
        f"f1={metrics.f1:.3f} examples={len(selected)}"
    )
    print(f"Report: {args.output}")

    if args.limit is not None:
        print("Smoke mode: threshold gate is disabled", file=sys.stderr)
        return
    if metrics.precision < args.min_precision or metrics.recall < args.min_recall:
        raise SystemExit(
            "NFR-07 threshold failed: "
            f"precision={metrics.precision:.3f} (min {args.min_precision}), "
            f"recall={metrics.recall:.3f} (min {args.min_recall})"
        )


if __name__ == "__main__":
    main()
