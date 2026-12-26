#!/usr/bin/env python3
"""Opt-in Fedora shortcut. No autostart, GRUB edits, or automatic reboots."""
import argparse
import errno
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

DSDT = "/sys/firmware/acpi/tables/DSDT"
PATCHER = Path(__file__).resolve().with_name("rpm_fix.py")
PACKAGES = {"iasl": "acpica-tools", "cpio": "cpio", "sensors": "lm_sensors",
            "mokutil": "mokutil", "dracut": "dracut", "lsinitrd": "dracut"}
RELEASE = r"[A-Za-z0-9][A-Za-z0-9_.+-]*"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def capture(*args):
    return subprocess.check_output(args, text=True, errors="replace").strip()


def confirm(message, word):
    require(input(f"{message}\nType {word} to proceed: ").strip() == word, "Cancelled.")


def check_log(log):
    require(not re.search(r"Table Upgrade:|DSDT.*override|ACPI:.*override.*DSDT", log, re.I),
            "An ACPI override is already active. Leave it alone.")
    errors = log.splitlines()
    for i, line in enumerate(errors):
        if re.search(r"FAN\d+\._FST\b", line, re.I):
            nearby = "\n".join(errors[max(0, i-6):i+1])
            if "AE_AML_OPERAND_TYPE" in nearby and "[Add]" in nearby:
                return
    raise ValueError("No matching fan _FST Add operand error in this boot's kernel log.")


def entries(info):
    # Accept only conventional Fedora kernel/initramfs pairs on separate /boot.
    if "$tuned_initrd" in info:
        env = capture("sudo", "grub2-editenv", "-", "list")
        require(not re.search(r"(?m)^tuned_initrd=.+$", env),
                "TuneD loads an extra initrd. Use the manual guide.")
    for block in re.split(r"(?m)^index=", info):
        fields = {}
        for line in block.splitlines():
            key, _, value = line.partition("=")
            if key in ("kernel", "initrd"):
                fields[key] = value.strip('"')
        match = re.fullmatch(r"/boot/vmlinuz-(" + RELEASE + ")", fields.get("kernel", ""))
        if match:
            name = match[1]
            image = f"/boot/initramfs-{name}.img"
            if not name.startswith("0-rescue") and fields.get("initrd") in (image, image + " $tuned_initrd"):
                yield name


def check_host(k):
    require(re.fullmatch(RELEASE, k), "Unexpected kernel release.")
    require(re.search(r'^ID="?fedora"?$', Path("/etc/os-release").read_text(), re.M),
            "Quick install only supports Fedora.")
    dmi = Path("/sys/class/dmi/id")
    require("samsung" in (dmi / "sys_vendor").read_text().lower() and
            "galaxy book" in (dmi / "product_family").read_text().lower(),
            "Cannot confirm a Samsung Galaxy Book.")
    require("[none]" in Path("/sys/kernel/security/lockdown").read_text(),
            "Kernel lockdown is active or unknown. Do not disable it for this fix.")
    require("rw" in capture("findmnt", "-rn", "-o", "OPTIONS", "--mountpoint", "/boot").split(","),
            "A separate writable /boot is required.")
    require("CONFIG_ACPI_TABLE_UPGRADE=y" in Path(f"/boot/config-{k}").read_text().splitlines(),
            "No kernel ACPI table upgrade support.")
    require(shutil.which("grubby") and Path("/boot/grub2").is_dir(),
            "Expected Fedora GRUB and grubby.")
    require(not os.path.lexists(f"/boot/initramfs-{k}.img.before-fan-rpm"),
            "A backup already exists. Review the current installation first.")
    require(not os.path.lexists("/boot/fan-rpm.cpio"),
            "A trial archive exists. Check your previous installation first.")


def preflight(k):
    require(capture("sudo", "env", "LC_ALL=C", "mokutil", "--sb-state").splitlines()[:1]
            == ["SecureBoot disabled"], "Secure Boot active or unknown. Do not bypass it.")
    require("--add-confdir" in capture("dracut", "--help"), "Unsupported dracut.")
    require(capture("sudo", "grubby", "--default-kernel") == f"/boot/vmlinuz-{k}",
            "Running and default kernel must match.")
    names = list(entries(capture("sudo", "grubby", "--info=ALL")))
    require(names.count(k) == 1, "Expected one conventional GRUB entry for this kernel.")
    others = [n for n in names if n != k and Path(f"/boot/vmlinuz-{n}").is_file()
              and Path(f"/boot/initramfs-{n}.img").is_file()]
    require(others, "No separate fallback kernel found.")
    fallback = capture("sudo", "lsinitrd", f"/boot/initramfs-{others[0]}.img")
    require("kernel/firmware/acpi/" not in fallback, "Fallback image may have an override.")
    print("Fallback kernel:", others[0])
    # Reading hwmon can trigger the diagnostic for this boot.
    readings = []
    for path in Path("/sys/class/hwmon").glob("hwmon*/name"):
        if path.read_text().strip() == "acpi_fan":
            readings.extend(path.parent.glob("fan*_input"))
    require(len(readings) == 1, "Expected one ACPI fan input.")
    try:
        require(int(readings[0].read_text()) == 0, "A nonzero RPM reading is already available.")
    except OSError as exc:
        if exc.errno != errno.EIO:  # EIO from a failed ACPI method
            raise
    check_log(capture("sudo", "journalctl", "-k", "-b", "--no-pager", "-o", "cat"))


# Runs only after consent. The fixed shell program receives AML on stdin.
# Never source a file from the checkout as root or evaluate user-supplied paths.
STAGE = r"""
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
cd /boot
exec 3<&0 </dev/null
die() { printf 'Stopped: %s\n' "$*" >&2; exit 1; }
k=$(uname -r)
[[ $k == "$1" && -d /lib/modules/$k ]] || die 'Kernel changed.'
[[ $(grubby --default-kernel) == "/boot/vmlinuz-$k" ]] || die 'Default kernel changed.'
image="/boot/initramfs-$k.img"
backup="$image.before-fan-rpm"
[[ -f $image && -s $image && ! -L $image && -O $image ]] || die 'Unexpected boot image.'
[[ ! -e $backup && ! -L $backup ]] || die 'Existing backup. Refusing to overwrite.'
shopt -s nullglob
for f in /etc/dracut.conf /etc/dracut.conf.d/*.conf /run/initramfs/dracut.conf.d/*.conf /usr/lib/dracut/dracut.conf.d/*.conf; do
    [[ -e $f ]] || continue
    if grep -Eq '^[[:space:]]*acpi_(override|table_dir)[[:space:]]*=' "$f"; then
        die 'Existing dracut ACPI settings. Review them first.'
    else
        [[ $? == 1 ]] || die 'Cannot read dracut configuration.'
    fi
done
current=$(lsinitrd "$image")
[[ $current != *kernel/firmware/acpi/*.aml* ]] || die 'Existing ACPI table in image.'
before=$(sha256sum < "$image")
available=$(df -B1 --output=avail /boot | tail -1)
(( available > 2 * $(stat -c %s "$image") + 67108864 )) || die 'Insufficient space on /boot.'
stage=$(mktemp -d /boot/.fan-rpm.XXXXXXXX)
cleanup() {
    rm -f -- "$stage/new.img" "$stage/acpi/dsdt.aml" "$stage/conf/99-fan-rpm.conf"
    rmdir -- "$stage/acpi" "$stage/conf" "$stage" 2>/dev/null || true
}
trap cleanup EXIT
mkdir "$stage/acpi" "$stage/conf"
cat <&3 > "$stage/acpi/dsdt.aml"
exec 3<&-
[[ $(sha256sum < /sys/firmware/acpi/tables/DSDT) == "$2  -" ]] || die 'Live table changed.'
[[ $(sha256sum < "$stage/acpi/dsdt.aml") == "$3  -" ]] || die 'Staged table mismatch.'
printf 'acpi_override="yes"\nacpi_table_dir="%s/acpi"\n' "$stage" > "$stage/conf/99-fan-rpm.conf"
dracut --add-confdir "$stage/conf" "$stage/new.img" "$k" </dev/null
listing=$(lsinitrd "$stage/new.img")
[[ $listing == *kernel/firmware/acpi/dsdt.aml* ]] || die 'Missing new table.'
cpio --quiet -i --to-stdout kernel/firmware/acpi/dsdt.aml < "$stage/new.img" |
    cmp - "$stage/acpi/dsdt.aml" || die 'Early archive verification failed.'
chmod 600 "$stage/new.img"
if command -v selinuxenabled >/dev/null && selinuxenabled; then
    chcon --reference="$image" "$stage/new.img"
fi
[[ $(sha256sum < "$image") == "$before" ]] || die 'Boot image changed while building.'
ln -T -- "$image" "$backup"
mv -fT -- "$stage/new.img" "$image"
printf 'Installed for %s. Backup: %s\n' "$k" "$backup"
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accept-risk", action="store_true", required=True,
                        help="Skip the one-boot trial. Requires a separate recovery kernel.")
    parser.parse_args()
    require(os.geteuid() != 0 and sys.stdin.isatty(), "Run in a terminal as a regular user.")
    os.umask(0o077)
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LC_ALL="C")
    k = os.uname().release
    print("EXPERIMENTAL: skips the trial boot. A faulty ACPI override can prevent startup.")
    check_host(k)
    missing = sorted({pkg for tool, pkg in PACKAGES.items() if not shutil.which(tool)})
    if missing:
        print("Review the package manager prompt for:", ", ".join(missing))
        subprocess.run(["sudo", "dnf", "install", *missing], check=True)
    preflight(k)
    original = subprocess.check_output(["sudo", "cat", DSDT])
    with tempfile.TemporaryDirectory(prefix="fan-rpm-") as tmp:
        build = Path(tmp) / "build"
        subprocess.run([sys.executable, "-I", str(PATCHER), "build", str(build)],
                       input=original, check=True)
        patched = (build / "dsdt.aml").read_bytes()
        print("Temporary build files will be removed automatically.")
        print("Keep this recovery command for use from the extracted project directory:")
        print("sudo bash persist.sh undo", k)
        confirm("Confirm the fan spins with a broken reading, you can boot the listed fallback, "
                "have recovery media, and no updates or other ACPI overrides are in use. "
                "Install directly at your own risk?", "INSTALL")
        subprocess.run(["sudo", "bash", "-c", STAGE, "stage", k,
                        hashlib.sha256(original).hexdigest(), hashlib.sha256(patched).hexdigest()],
                       input=patched, check=True)
    print("Restart normally, then follow Quick verification in README.md. No reboot was scheduled.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        sys.exit("Stopped: a required command failed. Review its output and the recovery guide.")
    except (OSError, ValueError, EOFError, KeyboardInterrupt) as exc:
        sys.exit(f"Stopped: {exc}")
