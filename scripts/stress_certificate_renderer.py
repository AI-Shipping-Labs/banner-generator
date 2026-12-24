"""Measure sequential certificate renders inside a dedicated Linux cgroup.

Run in the Lambda image with --entrypoint python, a 2048 MiB memory limit.
Keep Tini as PID 1 (or use Docker's --init option) to exercise child reaping.
Mount the example JSON into the container and pass its path as the argument.
"""

from __future__ import annotations

import argparse
import base64
import json
import shutil
import tempfile
from pathlib import Path

from banner_generator.lambda_handler import handler

CGROUP = Path("/sys/fs/cgroup")
MIB = 1024**2
SIGNATURES = {"pdf": b"%PDF-", "png": b"\x89PNG\r\n\x1a\n"}


def report(completed: int) -> None:
    zombies = 0
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            fields = dict(line.split(":", 1) for line in status.read_text().splitlines())
        except (FileNotFoundError, ProcessLookupError):
            continue
        if fields["Name"].strip().startswith("chrome") and fields["State"].split()[0] == "Z":
            zombies += 1

    print(json.dumps({
        "completed": completed,
        "memory_mib": round(int((CGROUP / "memory.current").read_text()) / MIB, 1),
        "peak_memory_mib": round(int((CGROUP / "memory.peak").read_text()) / MIB, 1),
        "tmp_free_mib": round(shutil.disk_usage(tempfile.gettempdir()).free / MIB, 1),
        "chromium_zombies": zombies,
    }), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", type=Path)
    parser.add_argument("--count", type=int, default=200)
    args = parser.parse_args()
    if args.count < 2:
        parser.error("--count must be at least 2")
    payload = json.loads(args.example.read_text())
    payload.pop("s3", None)
    if not (CGROUP / "memory.current").is_file() or not (CGROUP / "memory.peak").is_file():
        parser.error("run this script inside a Linux cgroup v2 container")

    completed = 0
    report(completed)
    try:
        for index in range(args.count):
            format_name = "png" if index % 2 else "pdf"
            payload.update(format=format_name, name=f"Stress Test {index // 2 + 1:04d}")
            response = handler({"body": json.dumps(payload)})
            expected = SIGNATURES[format_name]
            if response["statusCode"] != 200 or not base64.b64decode(
                response["body"], validate=True
            ).startswith(expected):
                raise RuntimeError(f"Invalid certificate response at render {index + 1}")
            completed += 1
            if completed in {1, args.count // 2, args.count} or completed % 10 == 0:
                report(completed)
    except Exception:
        report(completed)
        raise


if __name__ == "__main__":
    main()
