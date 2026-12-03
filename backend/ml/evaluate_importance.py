"""CLI for SSK-30 importance calibration and ML-1 stability runs."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.ml.importance_evaluation import (
    DEFAULT_DATASET,
    DEFAULT_RUNS,
    DEFAULT_TOLERANCE,
    evaluate_importance,
    load_importance_cases,
    stability_summary,
    validate_importance_cases,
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
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "ml" / "importance_report.json"


def display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibrate importance and check ML-1 stability"
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--prompt", type=Path, default=DEFAULT_PROMPT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--model",
        default=os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL),
        help="OpenRouter model id (default: OPENROUTER_MODEL or %(default)s)",
    )
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE)
    return parser


def main(argv: list[str] | None = None) -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    args = build_parser().parse_args(argv)
    if args.runs < 1:
        raise SystemExit("--runs must be positive")

    cases = load_importance_cases(args.dataset)
    validate_importance_cases(cases, default_dictionary())
    token = os.getenv("OPENROUTER_TOKEN")
    if not token:
        raise SystemExit(
            "OPENROUTER_TOKEN is not set. Add it to .env or the environment."
        )
    if not args.prompt.is_file():
        raise SystemExit(f"Prompt file not found: {args.prompt}")
    prompt = load_prompt(args.prompt)

    def extractor(text: str):
        return extract_skills(
            text,
            prompt=prompt,
            token=token,
            model=args.model,
            temperature=args.temperature,
        )

    try:
        runs = [evaluate_importance(cases, extractor) for _ in range(args.runs)]
    except OpenRouterError as error:
        raise SystemExit(str(error)) from error

    stability = stability_summary(cases, runs, tolerance=args.tolerance)
    prompt_version = args.prompt.stem
    runtime_prompt_version = prompt_version.removeprefix("skill_extraction.")
    report = {
        "check": "SSK-30",
        "model": args.model,
        "prompt_version": prompt_version,
        "model_version": f"openrouter/{args.model}/prompt-{runtime_prompt_version}",
        "generated_at": datetime.now().astimezone().isoformat(),
        "dataset": display_path(args.dataset),
        "runs": args.runs,
        "temperature": args.temperature,
        "tolerance": args.tolerance,
        "importance": {
            "passed": all(run.passed for run in runs),
            "runs": [run.as_dict() for run in runs],
        },
        "stability": stability.as_dict(),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(
        f"importance_passed={all(run.passed for run in runs)} "
        f"stability_passed={stability.passed} runs={args.runs}"
    )
    print(f"Report: {args.output}")
    if not all(run.passed for run in runs) or not stability.passed:
        raise SystemExit("SSK-30 importance or stability check failed")


if __name__ == "__main__":
    main()
