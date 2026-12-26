# Samsung Galaxy Book fan RPM reporting on Linux

**Tested on Samsung Galaxy Book2 Pro 360 running Fedora Linux 45 (Workstation Edition).** The one-boot trial restored RPM reporting. After installation with `persist.sh` and a normal restart, the fan reading remained available. Rollback was tested offline only.

This project fixes one specific ACPI fan-status error. On affected laptops the fan is audibly spinning, yet Linux reports **0 RPM** or fails to read the speed. The kernel log mentions `FAN0._FST`, `Add` and `AE_AML_OPERAND_TYPE`.

The tool builds a temporary Linux override from **your own** ACPI table. It changes how Linux reads a fan level. Samsung firmware still controls cooling. The result is a **nominal RPM estimate** for the selected level, so it cannot confirm that a fan is physically turning.

[Technical report](REPORT.md) · [Patcher](rpm_fix.py) · [Optional persistence helper](persist.sh) · [GitHub release text](GITHUB.md)

> **Use only on a matching system.** The override replaces an entire ACPI table in memory at boot. An incompatible table can prevent startup or disrupt suspend, battery reporting or cooling. Keep a working fallback kernel and recovery media. Never use another computer's AML, CPIO or boot image. Do not disable Secure Boot or kernel lockdown to try this fix.

## Optional one-command install

**Use at your own risk.** If the shortcut doesn’t work, undo any changes and follow the [step-by-step guide](#1-check-the-symptoms-and-boot-setup).

This shortcut skips the one-boot trial. A bad override can stop the default kernel from booting. The [manual trial](#1-check-the-symptoms-and-boot-setup) below is the recommended option. If RPM already works, leave your installation alone.

For Fedora Workstation with a separate writable `/boot`, standard GRUB entries and dracut, download and extract this repository. Read `quick_install.py` and `rpm_fix.py`, then open a terminal in the extracted folder as a regular user. Keep recovery media and make sure you can boot a different kernel from GRUB. Check for an official fix first.

```bash
python3 -I quick_install.py --accept-risk
```

1. The installer checks the platform and boot layout. It may ask for your sudo password and offer missing packages through DNF. It stops on unsupported settings, a working nonzero reading, a missing fan error, or incompatible firmware.
2. **Before typing `INSTALL`**, save the printed rollback command somewhere accessible after a failed boot. Verify the listed fallback works, the fan is physically spinning despite a broken reading, and no updates or previous overrides are active. Anything other than `INSTALL` cancels the boot change.
3. After the success message, restart normally. No GRUB edit, automatic restart, startup task or second installation command is required. Only the current default kernel's initramfs is replaced. Its original stays alongside it with the suffix `.before-fan-rpm`.

### Quick verification

After restart, check `sensors` while the fan is spinning. Also check charging, battery reporting and suspend/resume. For a byte comparison between the installed early table and the active one, run the following optional checks in Bash.

```bash
sudo bash -o pipefail -c 'cpio --quiet -i --to-stdout kernel/firmware/acpi/dsdt.aml < "/boot/initramfs-$(uname -r).img" | cmp - /sys/firmware/acpi/tables/DSDT' && echo "Tables match"
sudo journalctl -k -b --no-pager | grep -Ei 'Table Upgrade|DSDT.*override|FAN[0-9]+\._FST|AE_AML_OPERAND_TYPE'
```

Expect a table match and no recurring fan-method error. The shortcut deletes its temporary build files, so the manual guide's local build verification does not apply.

**If startup fails**, choose the untouched fallback kernel from GRUB and run the saved rollback command from the project directory. **If Fedora starts but the reading still fails or other behavior changes**, restore the original image the same way. Restart normally before attempting the manual trial. If the shortcut refused a safety check, resolve the cause first. Do not force a patch. See [rollback](#rollback-and-firmware-updates) for details.

## 1. Check the symptoms and boot setup

These instructions cover Fedora with Bash, GRUB, dracut and a separate, writable `/boot` partition. Use a standard kernel and separate initramfs. Stop if you use a unified kernel image, a different boot layout, an existing custom ACPI override, or cannot recover from a failed boot.

Install the tools and check the current system.

```bash
sudo dnf install python3 acpica-tools cpio lm_sensors dracut mokutil
sensors
sudo journalctl -k -b --no-pager | grep -Ei 'FAN[0-9]+\._FST|AE_AML_OPERAND_TYPE|operands for \[Add\]|Table Upgrade'
grep '^CONFIG_ACPI_TABLE_UPGRADE=y' "/boot/config-$(uname -r)"
findmnt --mountpoint /boot
mokutil --sb-state
cat /sys/kernel/security/lockdown
```

- A stopped fan can legitimately report zero. Check during normal use when you can hear it spinning. A physically failing fan needs hardware service.
- Look for an operand type error in the fan's `_FST` method. An unrelated ACPI error or a missing desktop widget is insufficient evidence.
- Use a kernel that exposes ACPI fan speed through sysfs or hwmon. Check for an official firmware or kernel fix first. If RPM already works, stop.
- Require the kernel option shown above, a separate `/boot`, Secure Boot disabled and lockdown inactive (`[none]`). If the checks are inconclusive, resolve them before proceeding. The instructions assume you can edit GRUB entries for one boot.

## 2. Check compatibility and build locally

Download the source ZIP, extract it, and open a terminal in the folder containing `rpm_fix.py`. Read the script before using it. In these pipelines **only** `cat` runs with administrator privileges.

```bash
sudo cat /sys/firmware/acpi/tables/DSDT | python3 -I rpm_fix.py check
```

Continue only if the check reports a supported pattern and a verified ASL difference. The check does not install anything. A refusal is intentional. Do not relax the pattern, change offsets or borrow another table.

```bash
sudo cat /sys/firmware/acpi/tables/DSDT | python3 -I rpm_fix.py build "$HOME/.local-fan-rpm"
```

This creates a **new** private directory containing `dsdt.aml` and `fan-rpm.cpio`. Existing directories are never overwritten. For a later rebuild, move the previous directory aside and start from a normal boot without an override.

## 3. Test for one boot

Confirm that you have a known-good older kernel in GRUB and a way to return to this guide. Copy only your locally generated archive into an unused path. This command refuses an existing file or symlink.

```bash
if sudo test -e /boot/fan-rpm.cpio || sudo test -L /boot/fan-rpm.cpio; then
    echo "Stop. The trial path is already in use."
else
    sudo install -m 600 -o root -g root "$HOME/.local-fan-rpm/fan-rpm.cpio" /boot/fan-rpm.cpio
fi
```

Confirm the copy succeeded. Save your work, restart, highlight the normal Fedora entry and press **E**. On the existing `initrd` or `initrdefi` line, insert **`/fan-rpm.cpio `** immediately after the command, before every existing image. Preserve the command name and every original argument. With a separate boot partition, GRUB sees the file at `/fan-rpm.cpio`.

Example only. The existing filename on your system will differ.

```diff
-initrd /initramfs-EXAMPLE.img
+initrd /fan-rpm.cpio /initramfs-EXAMPLE.img
```

Leave the `linux` line alone. If the screen differs from the described layout, press **Esc** to cancel. Otherwise press **Ctrl+X** to boot. These GRUB edits expire on restart. If startup fails, boot normally without editing GRUB. Copying the archive alone does not activate it.

## 4. Verify the running table and fan

Return to the extracted project directory on the trial boot.

```bash
sudo cat /sys/firmware/acpi/tables/DSDT | python3 -I rpm_fix.py verify "$HOME/.local-fan-rpm"
sensors
sudo journalctl -k -b --no-pager | grep -Ei 'Table Upgrade|DSDT.*override|FAN[0-9]+\._FST|AE_AML_OPERAND_TYPE|lockdown'
watch -n 2 sensors
```

Press **Ctrl+C** to exit the monitor. Require an exact table match, no recurring fan-method error and plausible readings when the fan runs. Some levels share an RPM value. Zero at idle is possible. Check ordinary use, charging, battery reporting and suspend/resume. If anything is abnormal, reboot without the trial and stop. No stress test is required.

## 5. Optional persistence for the tested kernel

The one-boot trial is sufficient to assess the fix. For persistence, use the following only during the successful trial boot, with the original archive still in place. Review `persist.sh` first. The helper requires dracut with `--add-confdir`, GNU utilities, hard links and a conventional Fedora initramfs. Avoid running it during updates.

```bash
uname -r
sudo bash persist.sh install
```

Save the kernel release and the rollback command it prints. The script compares the trial archive with the live table, builds a new image using a temporary dracut configuration, verifies the embedded early table, keeps the original as `/boot/initramfs-RELEASE.img.before-fan-rpm`, then replaces that kernel's image. It refuses to overwrite a backup.

Restart normally **without editing GRUB** and repeat step 4. This public helper intentionally leaves other kernels and global dracut configuration alone. A kernel update or initramfs rebuild may remove the fix. Check stock behavior first, then repeat the trial on the new kernel if needed. Do not restore an outdated backup over a newer rebuild.

## Rollback and firmware updates

- **Trial only:** reboot normally. The trial archive is inert unless added to the GRUB line.
- **Persistent installation:** if necessary, select the untouched older kernel in GRUB. Return to this folder and use the exact release printed during installation, even if a different kernel is now running. Replace the placeholder below.

  ```bash
  sudo bash persist.sh undo 'REPLACE_WITH_ORIGINAL_KERNEL_RELEASE'
  ```

  The helper restores the original image and consumes its backup. Restart normally. If the original is missing or stale, use the distribution's recovery procedure to rebuild a stock image for the affected kernel.
- **Before updating firmware:** remove all installed overrides, boot normally and confirm the override is absent. Never reuse an old table after an update. Check whether the vendor has fixed the issue.
- **Cleanup:** when the trial is over, remove only the trial archive you created and your private build directory if no longer needed. Neither is required by the rebuilt image. Keep the scripts for rollback.

## Troubleshooting

| Symptom | Action |
|---|---|
| Check fails or `iasl` cannot disassemble | Stop. The AML variant or disassembler output is unsupported. |
| Verification reports a different table | Check the selected kernel, GRUB file order, boot path, lockdown and current boot log. Do not persist. |
| Reading stays at zero with the fan spinning | Check `sensors` and the current boot log. Revert if the problem persists. This tool cannot add a missing kernel driver. |
| A GUI is blank but `sensors` works | Recheck the GUI's sensor selection or refresh it. Avoid patching again. |
| Backup exists | Determine which image is active. Never delete or overwrite the backup just to rerun installation. |

## Privacy and scope

Publish only the reviewed source files. Keep AML, DSL, CPIO, firmware, boot images, full logs, identifiers and local paths private. For a bug report, share the failing step, the generic error class and whether the synthetic tests pass. No system dump is needed.

This package does not implement manual fan control, custom curves or CPU tuning. See the [technical report and sources](REPORT.md) for limitations, validation and attribution.
