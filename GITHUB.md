# GitHub publishing text

## Suggested repository name

`galaxy-book-fan-rpm`

## About

Local ACPI workaround for Samsung Galaxy Book fan RPM reporting on Linux. Checks for a specific _FST error, builds a private override and supports a one-boot GRUB trial.

## Suggested topics

`linux` `samsung` `galaxy-book` `acpi` `hwmon` `fan-speed` `fedora` `dracut`

## Release title

Fix for Galaxy Book fans showing 0 RPM on Linux when ACPI _FST fails

## Release body

**Tested on Samsung Galaxy Book2 Pro 360 running Fedora Linux 45 (Workstation Edition).** The one-boot trial restored RPM reporting. After installation with `persist.sh` and a normal restart, the fan reading remained available. Rollback was tested offline only.

Is your Galaxy Book fan spinning while Linux shows **0 RPM**? Check the current boot log for `AE_AML_OPERAND_TYPE` involving `Add` and `FAN0._FST`. On affected firmware, the status method tries to do arithmetic on a reference. This tool checks for that exact code pattern and builds an override that reads the numeric value first.

The one-boot trial restored changing RPM readings on an affected system. The readings are nominal values derived from firmware fan levels. This project leaves fan control and CPU profiles alone.

**Start with the README.** Download the source, review the scripts and run the compatibility check. Generate your own archive locally and test it for one boot. An optional Fedora/dracut helper is included for the tested kernel, along with rollback instructions.

**Optional one-command installation:** After reviewing the extracted source, run `python3 -I quick_install.py --accept-risk` from its folder. This experimental shortcut skips the trial boot. **Use at your own risk.** If the shortcut doesn’t work, undo any changes and follow the step-by-step guide in the README. Save the rollback command and confirm you can boot the fallback kernel before typing `INSTALL`. Restart normally after installation. The manual trial remains recommended.

The override replaces an ACPI table at boot. Keep a working fallback kernel. Do not disable security features, force a failed check, or install someone else's table.

**Privacy:** Never attach a BIOS dump, DSDT, AML, DSL, CPIO, boot image or full system log to a public issue. Share only the failing step and a redacted error description.

Thanks to the [Samsung Galaxy Book Linux driver project](https://github.com/joshuagrisham/samsung-galaxybook-extras#fan-speed-reporting) for documenting the underlying workaround.
