"""Offline tests only. Never invoke sudo, access a real DSDT or modify boot files."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("quick", Path(__file__).resolve().parents[1] / "quick_install.py")
quick = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quick)

LOG = ("ACPI Error: AE_AML_OPERAND_TYPE, While resolving operands for [Add]\n"
       "ACPI Error: Aborting method FAN0._FST (AE_AML_OPERAND_TYPE)")
BOOT = ('index=0\nkernel="/boot/vmlinuz-current"\ninitrd="/boot/initramfs-current.img"\n'
        'index=1\nkernel="/boot/vmlinuz-old"\ninitrd="/boot/initramfs-old.img"\n')


class FastPath(unittest.TestCase):
    def test_syntax(self):
        subprocess.run(["bash", "-n"], input=quick.STAGE, text=True, check=True)

    def test_explicit_opt_in(self):
        result = subprocess.run([sys.executable, "-I", quick.__file__], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"--accept-risk", result.stderr)

    def test_diagnosis(self):
        quick.check_log(LOG)
        for log in ["", LOG.replace("FAN0", "BAT0"), LOG.replace("Add", "Store"),
                    "Table Upgrade: override [DSDT]\n" + LOG, LOG.replace("AE_AML_OPERAND_TYPE", "E")]:
            with self.assertRaises(ValueError):
                quick.check_log(log)

    def test_boot_entries(self):
        self.assertEqual(list(quick.entries(BOOT)), ["current", "old"])
        for bad in ["0-rescue-test", "x/y", "../other"]:
            self.assertEqual(list(quick.entries(BOOT.replace("old", bad))), ["current"])
        self.assertEqual(list(quick.entries(BOOT.replace("old.img", "wrong.img"))), ["current"])

    def test_tuned_suffix(self):
        info = BOOT.replace('.img"', '.img $tuned_initrd"')
        for env in ["", "tuned_initrd=", "saved_entry=example\ntuned_initrd="]:
            with patch.object(quick, "capture", return_value=env):
                self.assertEqual(list(quick.entries(info)), ["current", "old"])
                self.assertFalse(list(quick.entries(info.replace("$tuned_initrd", "$tuned_initrd extra"))))
        with patch.object(quick, "capture", return_value="tuned_initrd=/extra.img"):
            with self.assertRaises(ValueError):
                list(quick.entries(info))
        self.assertFalse(list(quick.entries(info.replace("$tuned_initrd", "$other"))))

    def test_preflight_refusals(self):
        for answers in [["SecureBoot enabled"], ["unknown"],
                        ["SecureBoot disabled", "--help"],
                        ["SecureBoot disabled", "--add-confdir", "/boot/vmlinuz-other"],
                        ["SecureBoot disabled", "--add-confdir", "/boot/vmlinuz-current", BOOT.split("index=1")[0]]]:
            with patch.object(quick, "capture", side_effect=answers), self.assertRaises(ValueError):
                quick.preflight("current")

    def test_decline(self):
        with patch("builtins.input", return_value="no"), self.assertRaises(ValueError):
            quick.confirm("Test", "INSTALL")


if __name__ == "__main__":
    unittest.main()
