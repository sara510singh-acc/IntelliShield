"""Require two independent training runs to produce identical files."""

import argparse
from pathlib import Path


OUTPUT_FILES = ("model.joblib", "feature_schema.json", "confusion_matrices.png",
                "roc_curves.png", "model_comparison.png")
EXPECTED = ("metrics.json", *(f"{task}/{file}" for task in ("behavioral", "contextual")
                              for file in OUTPUT_FILES))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("repeat", type=Path)
    args = parser.parse_args()
    if args.original.resolve() == args.repeat.resolve():
        parser.error("Provide two distinct run directories")
    for name in EXPECTED:
        if (args.original / name).read_bytes() != (args.repeat / name).read_bytes():
            raise SystemExit(f"Reproduction differs: {name}")
    print(f"All {len(EXPECTED)} output files are byte-identical.")


if __name__ == "__main__":
    main()
