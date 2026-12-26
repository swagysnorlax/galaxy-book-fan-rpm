# Technical report · Repairing ACPI fan RPM reporting

## Summary

**Tested on Samsung Galaxy Book2 Pro 360 running Fedora Linux 45 (Workstation Edition).** The one-boot trial restored RPM reporting. After installation with `persist.sh` and a normal restart, the fan reading remained available. Rollback was tested offline only.

On an affected Galaxy Book, the fan could be heard changing speed while Linux reported zero. The kernel failed inside the ACPI fan status method. A one-boot DSDT override corrected the operand used in the speed calculation. Linux then reported more than one nonzero RPM value, and the original fan-method error stopped recurring during the trial.

The patch changes the value returned to Linux. It does not set a fan target, change power profiles, write embedded-controller registers or flash the BIOS. The published package contains no firmware image, model-specific boot configuration or personal system logs.

## Diagnosis

The Differentiated System Description Table (DSDT) contains firmware methods written in ACPI Machine Language (AML). Linux uses the ACPI interpreter to evaluate `_FST`, the fan status method. This method returns a three-element package with a revision, a control value and speed in RPM.

In the affected implementation the controller provides a discrete state. The method maps it to a table index. A zero state takes a separate branch. The nonzero branch looks up an entry in `FANT`, adds a small correction and stores the result in the speed field of `SFST`.

The diagnostic combination is an `AE_AML_OPERAND_TYPE` error while resolving `Add`, followed by an aborted fan `_FST` call. The ACPI `Index` operation yields a reference. The affected code uses that reference where arithmetic needs the integer stored in the indexed package element. This is the issue documented by the [Samsung Galaxy Book Linux driver maintainer](https://github.com/joshuagrisham/samsung-galaxybook-extras#fan-speed-reporting).

A desktop application cannot repair a failed status method. A reported zero alone does not establish this diagnosis. Check whether the fan is actually spinning and whether the kernel reports the matching error.

## Minimal change

The following is a simplified ASL illustration of the affected branch. It is not a complete firmware table.

```diff
 Local0--
-Local1 = FANT [Local0]
-Local1 += 0x0A
+Local1 = (DerefOf (FANT [Local0]) + 0x0A)
+Noop
+Noop
 SFST [0x02] = Local1
```

The corrected expression reads the integer before adding the original correction of 10. The two no-operation instructions keep the AML block at 14 bytes. The local index, zero-state branch, lookup values, correction and return package stay intact. The patcher edits the original AML in place in a private memory buffer. It never recompiles the rest of the table.

### Acceptance checks

1. Require one DSDT with a valid signature, declared length and ACPI checksum. Reject oversized input, a previous patch and an OEM revision that cannot be incremented.
2. Locate one exact AML sequence with its surrounding branch, decrement, package write and return. A function name alone cannot qualify a table.
3. Replace the 14 bytes, increment the 32-bit OEM revision by one and recompute the checksum so the byte sum is zero modulo 256. Preserve table length and identity. The kernel uses the newer OEM revision when selecting a matching override.
4. Disassemble both versions with ACPICA's `iasl`. Require the exact source sequence in a serialized `_FST` method and the expected status package. Compare the entire disassembled body against the expected result. Stop on any other difference. A different disassembler format may cause a conservative refusal.
5. On build, wrap the patched table as `kernel/firmware/acpi/dsdt.aml` in an uncompressed `newc` archive. Verify its sole member and compare the extracted bytes with the patched table.
6. On the trial boot, compare the kernel's live DSDT byte for byte with the local build and check the actual sensor. Only then consider persistence.

The generic script has no device-ID allowlist. It recognizes a narrow code layout. A match does not certify a particular model or guarantee that replacing the entire ACPI table is safe.

## Optional direct installation

**Use at your own risk.** If the shortcut doesn’t work, undo any changes and follow the [step-by-step guide](README.md#1-check-the-symptoms-and-boot-setup).

The default guide still requires a successful one-boot trial. The separate `quick_install.py --accept-risk` path deliberately skips the trial and the live comparison before persistence. It uses the same unprivileged patcher, including disassembly and archive checks. It requires a matching kernel error, inactive lockdown, disabled Secure Boot, a conventional default kernel and a separate fallback. A listed kernel cannot prove recovery will work. The user must confirm that before installation.

After explicit confirmation, a privileged staging step checks the live source table and the generated AML against their build-time digests, uses a temporary dracut configuration, verifies the early archive, checks the original image for intervening changes and preserves it before replacement. The backup works with the existing `persist.sh undo` command. The direct installer does not change GRUB settings, schedule a reboot or install a login service. It has no automatic rollback. Compatibility with the laptop can only be verified after restarting.

## Validation and limits

| Check | Result and scope |
|---|---|
| Original failure | Fan audibly active, speed unavailable or zero, matching ACPI operand errors |
| Offline method test | A simulated level input exercised the stopped branch and multiple running states. The corrected method returned integers. |
| Hardware trial | The Linux kernel loaded the override. Multiple nonzero levels were observed and the previous fan error was absent from the trial log. |
| Published generator | Reproduced the previously tested patched AML byte for byte using the original local input. No real table is distributed. |
| Negative tests | Corrupt, truncated, wrong-signature, ambiguous, already patched, incompatible and wrong-method examples were refused. |
| Packaging | The generated CPIO round-tripped correctly. A disposable dracut image contained the expected table in its early archive. |
| Persistence on hardware | The unmodified GitHub helper rebuilt the current kernel’s initramfs with the previous override configuration hidden during the build. After a normal restart, the live DSDT matched both the locally generated table and the table in the installed image byte for byte. Linux reported nonzero RPM without the original fan-method error. This test covers one kernel and one laptop. |
| Direct installer | Automated installation and rollback tests passed. A rehearsal using disposable paths, a reduced dracut build and synthetic AML covered installation, backup and restoration. Simulated failures included an existing override, a bad digest, build failure, an incorrect early table and an existing backup. |
| Offline recovery tests | An isolated rehearsal with temporary paths, a reduced dracut build and synthetic data exercised staging, backup, repeat refusal, mismatch refusal and rollback. |

The sensor reports the firmware mapping. Multiple controller levels can map to one RPM value, and the reported value can remain steady while the sound changes. There was no independent tachometer calibration. This method cannot establish that a fan is physically operational or provide a safety monitor.

The one-boot trial uses a separate early archive. The optional helper embeds the same table in one kernel's early initramfs using dracut. It deliberately avoids a permanent global override that might silently carry an old table into future boots. Restore the original image before a firmware update. An ACPI override may affect kernel support or taint status. Reproduce unrelated issues on an unmodified boot before reporting them upstream.

## Reproduce the public tests

Run from the root of the source tree with Python 3, ACPICA tools and GNU cpio installed. No administrator access, laptop hardware or private input is needed.

```bash
python3 -IB -m unittest discover -s tests -v
bash -n persist.sh
```

The tests compile a small invented ACPI device, check the exact binary changes and exercise refusal cases. They do not edit the bootloader, load an override or prove compatibility with a real machine.

## Sources and credit

- [Samsung Galaxy Book Extras · Fan speed reporting](https://github.com/joshuagrisham/samsung-galaxybook-extras#fan-speed-reporting) — prior diagnosis and the explicit dereference workaround. Credit for the underlying workaround belongs to the upstream contributors.
- [Linux kernel · ACPI fan performance states](https://docs.kernel.org/admin-guide/acpi/fan_performance_states.html) — fan status reporting and the distinction between reading speed and setting a target.
- [Linux kernel · Upgrading ACPI tables via initrd](https://docs.kernel.org/admin-guide/acpi/initrd_table_override.html) — table identity, revision and archive placement.
- [Linux kernel lockdown](https://man7.org/linux/man-pages/man7/kernel_lockdown.7.html) — restrictions on overriding ACPI tables.
- [dracut configuration manual](https://man7.org/linux/man-pages/man5/dracut.conf.5.html) — ACPI override settings.
- [GNU GRUB manual](https://www.gnu.org/software/grub/manual/grub/grub.html) — editing a boot entry and loading multiple initrd images.
