#!/usr/bin/env python3
"""Check or build a local ACPI fan status override. Never writes to /boot."""
import argparse
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

LIMIT = 16 * 1024 * 1024
# Store(Index(FANT, Local0), Local1); Add(Local1, 10, Local1)
OLD = bytes.fromhex("70 88 46 41 4e 54 60 00 61 72 61 0a 0a 61")
# Add(DerefOf(Index(FANT, Local0)), 10, Local1); Noop; Noop
NEW = bytes.fromhex("72 83 88 46 41 4e 54 60 00 0a 0a 61 a3 a3")
# Require the else branch, decrement, status store and return as well.
START = bytes.fromhex("a1 1b 76 60")
END = bytes.fromhex("70 61 88 53 46 53 54 0a 02 00 a4 53 46 53 54")
METHOD = re.compile(r"(?m)^( *)Method \(_FST, 0, Serialized\) *(?://[^\n]*)?\n\1\{\n(.*?)^\1\}", re.S)
LINES = re.compile(
    r"(?m)^( +)Local0--\n\1Local1 = FANT \[Local0\]\n"
    r"\1Local1 \+= 0x0A\n\1SFST \[0x02\] = Local1\n"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(data):
    require(36 <= len(data) <= LIMIT and data[:4] == b"DSDT", "Expected one ACPI DSDT.")
    require(struct.unpack_from("<I", data, 4)[0] == len(data), "DSDT length mismatch.")
    require(sum(data) % 256 == 0, "Invalid ACPI checksum.")


def transform(data):
    validate(data)
    require(NEW not in data, "Already patched or mixed firmware. Stop.")
    require(data.count(OLD) == 1 and data.count(START + OLD + END) == 1,
            "No unique supported AML pattern. Do not force this patch.")
    offset = data.index(OLD)
    require(offset >= 36 and len(OLD) == len(NEW), "Unexpected layout.")
    rev = struct.unpack_from("<I", data, 24)[0]
    require(rev < 0xffffffff, "OEM revision cannot be incremented.")
    result = bytearray(data)
    result[offset:offset + len(OLD)] = NEW
    struct.pack_into("<I", result, 24, rev + 1)
    result[9] = 0
    result[9] = (-sum(result)) & 255
    validate(result)
    return bytes(result)


def disassemble(directory, name, data):
    path = directory / (name + ".aml")
    path.write_bytes(data)
    proc = subprocess.run(["iasl", "-d", path.name], cwd=directory,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    dsl = path.with_suffix(".dsl")
    require(proc.returncode == 0 and dsl.is_file(), "iasl could not disassemble this table.")
    text = dsl.read_text(encoding="latin-1")
    # Ignore the disassembler banner, source filename and ACPI header.
    header = re.search(r"(?m)^DefinitionBlock [^\n]*\n(?=\{)", text)
    require(header, "Unsupported iasl output format.")
    return text[header.end():]


def checked_patch(data, directory):
    patched = transform(data)
    before = disassemble(directory, "before", data)
    after = disassemble(directory, "after", patched)
    methods = [m for m in METHOD.finditer(before) if LINES.search(m[2])]
    require(len(methods) == 1, "Could not isolate the expected serialized _FST method.")
    method = methods[0]
    require("Return (SFST)" in method[2] and "SFST [One] = Local0" in method[2],
            "Unrecognized fan status package.")
    require(len(LINES.findall(before)) == 1, "Ambiguous ASL source.")
    expected = LINES.sub(
        r"\1Local0--\n\1Local1 = (DerefOf (FANT [Local0]) + 0x0A)\n"
        r"\1Noop\n\1Noop\n\1SFST [0x02] = Local1\n", before)
    require(after == expected, "Unexpected ASL difference. No override generated.")
    return patched


def archive(directory, patched):
    member = "kernel/firmware/acpi/dsdt.aml"
    table = directory / member
    table.parent.mkdir(parents=True)
    table.write_bytes(patched)
    env = dict(os.environ, LC_ALL="C")
    blob = subprocess.run(["cpio", "--quiet", "-o", "-H", "newc",
                           "--owner=0:0", "--reproducible"], cwd=directory,
                          input=(member + "\n").encode(), stdout=subprocess.PIPE,
                          env=env, check=True, timeout=30).stdout
    for flags, expected in [(["-it"], (member + "\n").encode()),
                            (["-i", "--to-stdout", member], patched)]:
        check = subprocess.run(["cpio", "--quiet", *flags], input=blob, cwd=directory,
                               stdout=subprocess.PIPE, check=True, env=env, timeout=30)
        require(check.stdout == expected, "Archive round-trip check failed.")
    return blob


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "build", "verify"])
    parser.add_argument("directory", nargs="?", type=Path,
                        help="New private directory for build, existing directory for verify")
    args = parser.parse_args()
    if (args.action == "check") != (args.directory is None):
        parser.error("check takes no directory. build and verify require a directory.")
    require(os.geteuid() != 0, "Run this program as your regular user. Only cat needs sudo.")
    require(not sys.stdin.isatty(), "Pipe the local DSDT to standard input. See README.")
    os.umask(0o077)
    data = sys.stdin.buffer.read(LIMIT + 1)
    validate(data)
    if args.action == "verify":
        require(START + NEW + END in data and OLD not in data, "Patched method is not active.")
        require(data == (args.directory / "dsdt.aml").read_bytes(),
                "The running DSDT differs from the local build.")
        print("Verified: the running DSDT exactly matches this build.")
        return
    with tempfile.TemporaryDirectory(prefix="rpm-check-") as tmp:
        tmp = Path(tmp)
        patched = checked_patch(data, tmp)
        print("Supported _FST pattern. Checksum, length and ASL difference verified.")
        if args.action == "build":
            blob = archive(tmp, patched)
            args.directory.mkdir(mode=0o700, exist_ok=False)
            (args.directory / "dsdt.aml").write_bytes(patched)
            (args.directory / "fan-rpm.cpio").write_bytes(blob)
            print("Created private dsdt.aml and fan-rpm.cpio. Do not share either file.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit("Stopped: " + str(exc))
