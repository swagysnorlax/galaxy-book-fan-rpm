#!/usr/bin/env bash
# Optional, per-kernel dracut installation after a successful GRUB trial.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
die() { printf 'Stopped: %s\n' "$*" >&2; exit 1; }
[[ $EUID == 0 ]] || die 'Run with sudo after reading the instructions.'
case "${1:-}" in
    install) [[ $# == 1 ]] || die 'Usage: persist.sh install'
             k=$(uname -r) ;;
    undo) [[ $# == 2 ]] || die 'Usage: persist.sh undo KERNEL_RELEASE'
          k=$2 ;;
    *) die 'Use install or undo KERNEL_RELEASE.' ;;
esac
[[ $k =~ ^[[:alnum:]][[:alnum:]_.+-]*$ ]] || die 'Invalid kernel release.'
cd /boot
image="/boot/initramfs-$k.img"
backup="$image.before-fan-rpm"
trial=/boot/fan-rpm.cpio
live=/sys/firmware/acpi/tables/DSDT
member=kernel/firmware/acpi/dsdt.aml
regular() { [[ -f $1 && -s $1 && ! -L $1 && -O $1 ]]; }
regular "$image" || die 'Need a regular, root-owned Fedora initramfs.'
if [[ $1 == undo ]]; then
    regular "$backup" || die 'No valid backup for that kernel.'
    lsinitrd "$backup" >/dev/null || die 'Backup cannot be listed.'
    [[ ! "$backup" -ef "$image" ]] || die 'Original is already in place.'
    mv -fT -- "$backup" "$image"
    printf 'Original image restored for %s. Boot normally.\n' "$k"
    exit 0
fi
[[ ! -e $backup && ! -L $backup ]] || die 'Backup already exists. Do not overwrite it.'
regular "$trial" || die 'Missing trusted trial archive.'
[[ $(stat -c %a "$trial") == 600 ]] || die 'Expected a private trial archive (0600).'
[[ -r $live && -d /lib/modules/$k ]] || die 'Missing live table or kernel modules.'
help=$(dracut --help)
[[ $help == *--add-confdir* ]] || die 'This dracut lacks --add-confdir.'
[[ $(cpio --quiet -it < "$trial") == "$member" ]] || die 'Unexpected trial archive.'
cpio --quiet -i --to-stdout "$member" < "$trial" | cmp - "$live" ||
    die 'Boot the exact trial archive and verify it before installing.'
lsinitrd "$image" >/dev/null || die 'Cannot list original initramfs.'
available=$(df -B1 --output=avail /boot | tail -1)
(( available > 2 * $(stat -c %s "$image") + 67108864 )) || die 'Insufficient space on /boot.'
stage=$(mktemp -d /boot/.fan-rpm.XXXXXXXX)
cleanup() {
    rm -f -- "$stage/new.img" "$stage/acpi/dsdt.aml" "$stage/conf/99-fan-rpm.conf"
    rmdir -- "$stage/acpi" "$stage/conf" "$stage" 2>/dev/null || true
}
trap cleanup EXIT
mkdir "$stage/acpi" "$stage/conf"
cat "$live" > "$stage/acpi/dsdt.aml"
printf 'acpi_override="yes"\nacpi_table_dir="%s/acpi"\n' "$stage" > "$stage/conf/99-fan-rpm.conf"
dracut --add-confdir "$stage/conf" "$stage/new.img" "$k"
lsinitrd "$stage/new.img" >/dev/null || die 'Cannot list new initramfs.'
# Only inspect the leading uncompressed archive, not the compressed main image.
cpio --quiet -i --to-stdout "$member" < "$stage/new.img" | cmp - "$live" ||
    die 'The new image does not contain the tested early table.'
chmod 600 "$stage/new.img"
if command -v selinuxenabled >/dev/null && selinuxenabled; then
    chcon --reference="$image" "$stage/new.img"
fi
# Keep the original inode, then atomically replace the active filename.
ln -T -- "$image" "$backup"
mv -fT -- "$stage/new.img" "$image"
printf 'Installed only for %s. Original saved at %s\n' "$k" "$backup"
printf 'Rollback from this directory: sudo bash persist.sh undo %s\n' "$k"
