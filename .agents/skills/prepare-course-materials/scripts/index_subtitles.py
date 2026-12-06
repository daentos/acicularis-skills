#!/usr/bin/env python3
"""Index subtitle files in the caller's order and measure their time ranges."""

import argparse
import json
from pathlib import Path
import re
import sys


TIME = r"(?:(\d{2,}):)?([0-5]\d):([0-5]\d)[,.](\d{3})"
TIMING_LINE = re.compile(r"^\s*(?P<start>\S+)[ \t]+-->[ \t]+(?P<end>\S+)(?:[ \t]+.*)?$")
TIMESTAMP = re.compile(TIME)
VTT_METADATA = re.compile(r"^(?:WEBVTT|NOTE|STYLE|REGION)(?:[ \t]|$)")


def milliseconds(timestamp):
    match = TIMESTAMP.fullmatch(timestamp)
    if match is None:
        raise ValueError(f"invalid cue timestamp: {timestamp!r}")
    hours, minutes, seconds, fraction = match.groups()
    return ((int(hours or 0) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(fraction)


def clock(value):
    seconds, fraction = divmod(value, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{fraction:03}"


def read_cues(path):
    if path.suffix.lower() not in {".srt", ".vtt"}:
        raise ValueError("expected an SRT or VTT file")
    data = path.read_bytes()
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    source = data.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
    cues = []
    for block in re.split(r"\n(?:[ \t]*\n)+", source.strip()):
        lines = block.splitlines()
        if path.suffix.lower() == ".vtt" and lines and VTT_METADATA.match(lines[0]):
            continue
        timing = [
            (number, match)
            for number, line in enumerate(lines)
            if (match := TIMING_LINE.fullmatch(line)) and TIMESTAMP.fullmatch(match["start"])
        ]
        if len(timing) != 1 or timing[0][0] > 1:
            raise ValueError(f"unrecognized subtitle block starting with {lines[0][:80]!r}")
        line_number, match = timing[0]
        start, end = milliseconds(match["start"]), milliseconds(match["end"])
        if start > end:
            raise ValueError(f"cue {len(cues) + 1} ends before it starts")
        caption = " ".join(line.strip() for line in lines[line_number + 1:] if line.strip())
        cues.append((start, end, caption))

    if not cues:
        raise ValueError("no subtitle cues found")
    return cues


def write_index(directory, part, cues):
    target = directory / f"part-{part:02}.txt"
    with target.open("w", encoding="utf-8") as output:
        for index, (start, end, caption) in enumerate(cues, start=1):
            output.write(f"{index}\t{clock(start)}\t{clock(end)}\t{caption}\n")
    return str(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index-dir", type=Path, help="directory for numbered cue lists")
    parser.add_argument("files", metavar="SUBTITLES", nargs="+", type=Path)
    args = parser.parse_args()
    if args.index_dir:
        args.index_dir.mkdir(parents=True, exist_ok=True)

    files, errors = [], []
    cumulative = 0
    for part, path in enumerate(args.files, start=1):
        try:
            cues = read_cues(path)
            first = min(start for start, _, _ in cues)
            last = max(end for _, end, _ in cues)
            record = {
                "part": part,
                "file": str(path),
                "cues": len(cues),
                "first_start": clock(first),
                "last_end": clock(last),
                "last_end_ms": last,
                "cumulative_start": clock(cumulative) if not errors else None,
            }
            if args.index_dir:
                record["cue_index"] = write_index(args.index_dir, part, cues)
            files.append(record)
            cumulative += last
        except (OSError, ValueError) as error:
            errors.append({"part": part, "file": str(path), "error": str(error)})

    print(json.dumps({
        "method": "Each input is assumed to start at zero. The end of its latest cue supplies its duration.",
        "files": files,
        "total": clock(cumulative) if not errors else None,
        "total_ms": cumulative if not errors else None,
        "errors": errors,
    }, ensure_ascii=False, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
