#!/usr/bin/env python3
"""
Find an entry of .github/trains.json by branch or by train.

resolve-train.py branch BRANCH
resolve-train.py train TRAIN
resolve-train.py default

Prints the entry as one line of JSON. TRAINS_JSON gives a different path for the file.
Each lookup checks the whole file. A copy of the script of the same name in
truenas_pyos.

Exit status:
  0  the entry is printed
  3  the file is correct, but no entry matches
  1  the file is missing or not correct, and stderr gives the reason
"""

from collections import Counter
import json
import os
import re
import sys
from types import MappingProxyType

__all__ = (
    "BRANCH",
    "DEFAULT",
    "DEFAULT_TRAIN",
    "FIELDS",
    "LOOKUPS",
    "NO_MATCH",
    "TRAIN",
    "TRAINS",
    "die",
    "load",
    "main",
    "usage",
)

# The field names in .github/trains.json.
TRAINS = "trains"
DEFAULT_TRAIN = "default_train"
TRAIN = "train"
BRANCH = "branch"

# The train goes into release tags and gh arguments. So it must not have shell
# metacharacters, and it must not start with "-".
FIELDS = MappingProxyType(
    {
        TRAIN: r"[A-Za-z0-9][A-Za-z0-9._-]*",
        BRANCH: r"[A-Za-z0-9][A-Za-z0-9._/-]*",
    }
)

# The fields that a lookup can use. Each value of these fields must be unique.
LOOKUPS = (BRANCH, TRAIN)
DEFAULT = "default"

NO_MATCH = 3


def die(*message):
    print("ERROR:", *message, file=sys.stderr)
    sys.exit(1)


def usage():
    print(
        f"usage: resolve-train.py {BRANCH} BRANCH | {TRAIN} TRAIN | {DEFAULT}",
        file=sys.stderr,
    )
    sys.exit(1)


def load(config):
    """Read the file and check it."""
    try:
        with open(config, encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        die(f"{config} is missing on this branch")
    except UnicodeDecodeError as error:
        die(f"{config} is not UTF-8: {error}")
    except json.JSONDecodeError as error:
        die(f"{config} is not valid JSON: {error}")
    except OSError as error:
        die(f"{config} is unreadable: {error.strerror}")

    trains = doc.get(TRAINS) if isinstance(doc, dict) else None
    if not isinstance(trains, list) or not trains:
        die(f"{config} has no {TRAINS}[] entries")

    malformed = []
    for index, entry in enumerate(trains):
        if not isinstance(entry, dict):
            malformed.append(f"{TRAINS}[{index}] is not an object")
            continue
        for field, pattern in FIELDS.items():
            value = entry.get(field)
            if not isinstance(value, str) or not re.fullmatch(pattern, value):
                malformed.append(f"{TRAINS}[{index}] {field}={json.dumps(value)}")
    if malformed:
        fields = "/".join(FIELDS)
        die(
            f"{config} has entries with a missing or malformed {fields}:",
            "; ".join(malformed),
        )

    duplicated = [
        f"{field} {value}"
        for field in LOOKUPS
        for value, count in Counter(e[field] for e in trains).items()
        if count > 1
    ]
    if duplicated:
        names = ", ".join(duplicated)
        die(
            f"{config} lists {names} more than once;",
            "two builds would fight over one release",
        )

    default_train = doc.get(DEFAULT_TRAIN)
    if not any(entry[TRAIN] == default_train for entry in trains):
        die(f"{config} {DEFAULT_TRAIN} does not name a {TRAINS}[] entry")

    return doc


def main(argv):
    if not argv:
        usage()

    lookup = argv[0]
    if lookup in LOOKUPS and len(argv) == 2:
        field = lookup
    elif lookup == DEFAULT and len(argv) == 1:
        field = TRAIN
    else:
        usage()

    doc = load(os.environ.get("TRAINS_JSON") or ".github/trains.json")
    key = doc[DEFAULT_TRAIN] if lookup == DEFAULT else argv[1]

    for entry in doc[TRAINS]:
        if entry[field] == key:
            print(json.dumps(entry, separators=(",", ":")))
            return 0
    return NO_MATCH


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
