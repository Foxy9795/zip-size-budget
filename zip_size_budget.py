"""Check release ZIP size budgets without extracting or decompressing files."""

import argparse
import json
import sys
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def summarize(path):
    members = {}
    with path.open("rb") as source:
        archive_bytes = source.seek(0, 2)
        with ZipFile(source) as archive:
            for member in archive.infolist():
                if member.is_dir():
                    continue
                if member.filename in members:
                    raise ValueError(f"{path}: duplicate member name {member.filename!r}")
                members[member.filename] = member.file_size
    return archive_bytes, members


def compare(candidate, baseline=None):
    archive_bytes, members = summarize(candidate)
    result = {
        "archive_bytes": archive_bytes,
        "uncompressed_bytes": sum(members.values()),
        "member_count": len(members),
        "largest_members": [
            {"name": name, "bytes": size}
            for name, size in sorted(members.items(), key=lambda item: (-item[1], item[0]))[:10]
        ],
    }
    if baseline is not None:
        base_bytes, base_members = summarize(baseline)
        result["growth"] = {
            "archive_bytes": archive_bytes - base_bytes,
            "uncompressed_bytes": sum(members.values()) - sum(base_members.values()),
        }
    return result


def byte_limit(value):
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected a nonnegative integer number of bytes") from error
    if number < 0:
        raise argparse.ArgumentTypeError("expected a nonnegative integer number of bytes")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--max-archive-bytes", type=byte_limit)
    parser.add_argument("--max-uncompressed-bytes", type=byte_limit)
    parser.add_argument("--max-archive-growth", type=byte_limit)
    parser.add_argument("--max-uncompressed-growth", type=byte_limit, metavar="BYTES")
    args = parser.parse_args(argv)
    if args.max_archive_growth is not None and args.baseline is None:
        parser.error("--max-archive-growth requires --baseline")
    if args.max_uncompressed_growth is not None and args.baseline is None:
        parser.error("--max-uncompressed-growth requires --baseline")
    try:
        report = compare(args.candidate, args.baseline)
    except (BadZipFile, OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    budgets = {
        "archive_bytes": (report["archive_bytes"], args.max_archive_bytes),
        "uncompressed_bytes": (report["uncompressed_bytes"], args.max_uncompressed_bytes),
    }
    if args.max_archive_growth is not None:
        budgets["archive_growth"] = (report["growth"]["archive_bytes"], args.max_archive_growth)
    if args.max_uncompressed_growth is not None:
        budgets["uncompressed_growth"] = (
            report["growth"]["uncompressed_bytes"], args.max_uncompressed_growth
        )
    report["violations"] = [
        {"metric": metric, "actual": actual, "maximum": maximum}
        for metric, (actual, maximum) in budgets.items()
        if maximum is not None and actual > maximum
    ]
    print(json.dumps(report, indent=2))
    return int(bool(report["violations"]))


if __name__ == "__main__":
    raise SystemExit(main())
