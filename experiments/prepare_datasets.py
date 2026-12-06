"""Prepare independent CMU and synthetic datasets without importing the app."""

import argparse
import csv
from collections import Counter, defaultdict
from hashlib import md5, sha256
import json
from pathlib import Path
from random import Random
from statistics import mean, pstdev, stdev
from urllib.request import urlopen


SOURCE = "https://www.cs.cmu.edu/~keystroke/DSL-StrongPasswordData.csv"
CMU_MD5 = "470235f96568f28f9ea0da62234ec857"
SEED = 42
KEYS = ("period", "t", "i", "e", "five", "Shift.r", "o", "a", "n", "l")
FLOORS = {
    "dwell_mean_ms": 15, "dwell_std_ms": 15, "flight_mean_ms": 25,
    "flight_std_ms": 25, "duration_ms": 150, "keystroke_count": 1,
}
DEVIATIONS = tuple(f"z_{key}" for key in FLOORS)
CONTEXT = ("device_status", "ip_present", "ip_changed", "user_agent_present",
           "user_agent_changed", "recent_failed_attempts")


def acquire_cmu(path):
    if path.exists():
        payload = path.read_bytes()
    else:
        with urlopen(SOURCE, timeout=30) as response:
            payload = response.read()
    if md5(payload, usedforsecurity=False).hexdigest() != CMU_MD5:
        raise ValueError("CMU CSV does not match the publisher's MD5")
    if not path.exists():
        path.write_bytes(payload)
    return sha256(payload).hexdigest()


def aggregates(row):
    dwell = [float(row[f"H.{key}"]) * 1000 for key in KEYS]
    pairs = [f"{left}.{right}" for left, right in zip(KEYS, KEYS[1:])]
    flight = [float(row[f"UD.{pair}"]) * 1000 for pair in pairs]
    down = 0.0
    duration = dwell[0]
    for pair, hold in zip(pairs, dwell[1:]):
        down += float(row[f"DD.{pair}"]) * 1000
        duration = max(duration, down + hold)
    return dict(zip(FLOORS, (mean(dwell), pstdev(dwell), mean(flight),
                            pstdev(flight), duration, len(dwell))))


def split_groups(groups, train_end, validation_end):
    groups = sorted(groups)
    Random(SEED).shuffle(groups)
    return {"train": groups[:train_end], "validation": groups[train_end:validation_end],
            "test": groups[validation_end:]}


def cmu_examples(path):
    groups = defaultdict(dict)
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if len(reader.fieldnames or []) != 34:
            raise ValueError("Unexpected CMU columns")
        for row in reader:
            key = (int(row["sessionIndex"]), int(row["rep"]))
            subject = groups[row["subject"]]
            if key in subject:
                raise ValueError("Duplicate CMU repetition")
            subject[key] = aggregates(row)
    expected = {(session, rep) for session in range(1, 9) for rep in range(1, 51)}
    if len(groups) != 51 or any(rows.keys() != expected for rows in groups.values()):
        raise ValueError("Unexpected CMU subjects or session structure")

    profiles = {}
    for subject, rows in groups.items():
        enrollment = [rows[1, rep] for rep in range(1, 6)]
        profile = {}
        for name, floor in FLOORS.items():
            values = [sample[name] for sample in enrollment]
            profile[name] = (mean(values), max(stdev(values), floor))
        profiles[subject] = profile

    for split, subjects in split_groups(groups, 35, 43).items():
        for index, subject in enumerate(subjects):
            other = subjects[(index + 1) % len(subjects)]
            for (session, rep), probe in sorted(groups[subject].items()):
                if session == 1:
                    continue
                for claimed, label in ((subject, 0), (other, 1)):
                    deviations = {
                        f"z_{name}": abs(probe[name] - center) / scale
                        for name, (center, scale) in profiles[claimed].items()
                    }
                    yield {"source": "cmu_public", "split": split, "probe_subject": subject,
                           "claimed_subject": claimed, "session": session, "rep": rep,
                           "label": label, **probe, **deviations}


def synthetic_examples():
    rng = Random(SEED)
    for split, accounts in split_groups(range(1, 201), 140, 170).items():
        for account in accounts:
            labels = [0] * 40 + [1] * 10
            rng.shuffle(labels)
            mobility = rng.uniform(0.02, 0.15)
            for index, label in enumerate(labels, start=1):
                weights = (5, 12, 37, 46) if label == 0 else (12, 43, 34, 11)
                device = rng.choices(("missing", "new", "recognized_untrusted", "trusted"),
                                     weights=weights)[0]
                recognized = device in {"recognized_untrusted", "trusted"}
                ip = rng.random() < (0.98 if label == 0 else 0.93)
                ua = rng.random() < (0.99 if label == 0 else 0.94)
                ip_changed = ip and recognized and rng.random() < mobility + 0.16 * label
                ua_changed = ua and recognized and rng.random() < 0.05 + 0.16 * label
                failures = rng.choices(range(6), weights=(76, 15, 5, 2, 1, 1) if label == 0
                                      else (43, 23, 15, 10, 6, 3))[0]
                yield {
                    "source": "synthetic_context", "split": split, "account": account,
                    "attempt": index, "label": label, "device_status": device,
                    "ip_present": int(ip), "ip_changed": int(ip_changed),
                    "user_agent_present": int(ua), "user_agent_changed": int(ua_changed),
                    "recent_failed_attempts": failures,
                }


def write_examples(path, fields, examples):
    counts = defaultdict(Counter)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in examples:
            writer.writerow(row)
            counts[row["split"]][row["label"]] += 1
    return {
        "rows": sum(sum(count.values()) for count in counts.values()),
        "columns": list(fields),
        "label_counts": counts,
        "sha256": sha256(path.read_bytes()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "data")
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    raw = output / "DSL-StrongPasswordData.csv"
    manifest = {"seed": SEED, "cmu_source": SOURCE, "cmu_raw_sha256": acquire_cmu(raw)}
    manifest["cmu"] = write_examples(
        output / "cmu_attempts.csv",
        ("source", "split", "probe_subject", "claimed_subject", "session", "rep", "label",
         *FLOORS, *DEVIATIONS), cmu_examples(raw),
    )
    manifest["synthetic_context"] = write_examples(
        output / "synthetic_context.csv",
        ("source", "split", "account", "attempt", "label", *CONTEXT), synthetic_examples(),
    )
    report = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    (output / "manifest.json").write_text(report, encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()
