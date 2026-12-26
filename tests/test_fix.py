"""Synthetic fixtures only. No local ACPI tables or hardware access."""
import importlib.util
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("rpm_fix", Path(__file__).resolve().parents[1] / "rpm_fix.py")
fix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fix)

ASL = """
DefinitionBlock ("", "DSDT", 2, "TEST", "DEMO", 1)
{
    Device (FAN0)
    {
        Name (_HID, EisaId ("PNP0C0B"))
        Name (SFST, Package () {Zero, Zero, Zero})
        Name (FANT, Package () {1000, 2000})
        Name (INDX, One)
        Method (_FST, 0, Serialized)
        {
            Local0 = INDX
            SFST [One] = Local0
            If (Local0 == Zero) { SFST [0x02] = Local0 }
            Else
            {
                Local0--
                Store (Index (FANT, Local0), Local1)
                Local1 += 0x0A
                SFST [0x02] = Local1
            }
            Return (SFST)
        }
    }
}
"""


def compile_demo(path, source=ASL):
    (path / "demo.asl").write_text(source)
    subprocess.run(["iasl", "-oa", "demo.asl"], check=True, cwd=path, capture_output=True)
    return (path / "demo.aml").read_bytes()


def checksum(blob):
    data = bytearray(blob)
    data[9] = (data[9] - sum(data)) & 255
    return bytes(data)


class TestFix(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = compile_demo(self.root)

    def test_round_trip(self):
        result = fix.checked_patch(self.data, self.root)
        self.assertEqual(len(result), len(self.data))
        self.assertEqual(sum(result) % 256, 0)
        self.assertEqual(struct.unpack_from("<I", result, 24)[0], 2)
        self.assertEqual(result[10:24], self.data[10:24])
        self.assertEqual(result[28:], self.data[28:].replace(fix.OLD, fix.NEW))
        self.assertTrue(fix.archive(self.root, result).startswith(b"070701"))
        with self.assertRaises(ValueError):
            fix.transform(result)

    def test_invalid_or_different(self):
        altered = self.data.replace(b"FANT", b"OTHR")
        for bad in [b"", self.data[:-1], self.data + b"\0",
                    b"SSDT" + self.data[4:], self.data[:-1] + bytes([self.data[-1] ^ 1]),
                    checksum(altered), checksum(self.data[:24]+b"\xff"*4+self.data[28:])]:
            with self.assertRaises(ValueError):
                fix.transform(bad)

    def test_ambiguous(self):
        duplicate = bytearray(self.data + fix.OLD)
        struct.pack_into("<I", duplicate, 4, len(duplicate))
        with self.assertRaises(ValueError):
            fix.transform(checksum(duplicate))

    def test_wrong_method(self):
        data = compile_demo(self.root, ASL.replace("_FST", "TST0"))
        with self.assertRaisesRegex(ValueError, "isolate"):
            fix.checked_patch(data, self.root)


if __name__ == "__main__":
    unittest.main()
