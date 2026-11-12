"""Standalone offline equivalent of the evaluate_rag validate command."""

import argparse
import json

from .validation import DEFAULT_DATASET, DEFAULT_MANIFEST, validate_files


def add_validation_arguments(parser):
    parser.add_argument("operation", choices=["validate"])
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    parser.add_argument("--identities")
    parser.add_argument("--previous-dataset")


def main():
    parser = argparse.ArgumentParser(prog="evaluate_rag")
    add_validation_arguments(parser)
    options = parser.parse_args()
    report = validate_files(
        options.manifest,
        options.dataset,
        identities_path=options.identities,
        previous_dataset_path=options.previous_dataset,
    )
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
    return 0 if report.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
