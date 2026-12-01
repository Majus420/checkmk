#!/bin/sh
# -----------------------------------------------------------------------------
# test_kernel.sh - tests the "newer kernel installed" detection of the agent
#                  plug-in (section "kernel (all backends)") with a fake /boot
#                  and a fake uname, under dash and bash
#
# Run:      sh tests/test_kernel.sh        (from the package directory)
# -----------------------------------------------------------------------------
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
PLUGIN="$HERE/local/share/check_mk/agents/plugins/linux_updates"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# kernel section only, /boot replaced by the fake directory
sed -n '/^# -* kernel (all backends)/,/^if \[ "\$CONTAINER" = "none" \]/p' "$PLUGIN" |
    sed '$d' | sed "s|/boot/|$WORK/boot/|g" >"$WORK/section.sh"
grep -q 'awk' "$WORK/section.sh" || { echo "FAIL: kernel section not found"; exit 1; }

cat >"$WORK/run.sh" <<EOS
uname() { echo "\$FAKE_RUN"; }
mtime() { echo 1700000000; }
TMP="$WORK"
: >"\$TMP/extra"
. "$WORK/section.sh"
cat "\$TMP/extra"
EOS

FAIL=0
N=0
# check <name> <running> <expected newest or "-"> <installed kernels...>
check() {
    _name=$1 _runk=$2 _exp=$3
    shift 3
    rm -rf "$WORK/boot"
    mkdir -p "$WORK/boot"
    for _k in "$@"; do : >"$WORK/boot/vmlinuz-$_k"; done
    for _sh in dash bash; do
        command -v "$_sh" >/dev/null 2>&1 || continue
        N=$((N + 1))
        _out=$(FAKE_RUN="$_runk" "$_sh" "$WORK/run.sh")
        if [ "$_exp" = "-" ]; then _want=""; else _want="reboot|kernel|1700000000|$_runk -> $_exp"; fi
        if [ "$_out" != "$_want" ]; then
            echo "FAIL [$_sh] $_name: got '$_out', want '$_want'"
            FAIL=$((FAIL + 1))
        fi
    done
}

# --- the reported case (comkdbansible02): running is the newest UEK, an older
#     UEK 361.4 and RHCK 4.18 kernels are installed as well
check "OL8 UEK running newest, 361.4 vs 361.4.5" \
    5.4.17-2136.361.4.5.el8uek.x86_64 - \
    0-rescue-adb1c90cd5b94a878d860646b7e373aa \
    4.18.0-553.126.1.el8_10.x86_64 4.18.0-553.182.1.el8_10.x86_64 4.18.0-553.190.1.el8_10.x86_64 \
    5.4.17-2136.355.3.4.el8uek.x86_64 5.4.17-2136.361.4.5.el8uek.x86_64 5.4.17-2136.361.4.el8uek.x86_64
check "OL8 UEK running 361.4, 361.4.5 installed" \
    5.4.17-2136.361.4.el8uek.x86_64 5.4.17-2136.361.4.5.el8uek.x86_64 \
    4.18.0-553.190.1.el8_10.x86_64 5.4.17-2136.361.4.el8uek.x86_64 5.4.17-2136.361.4.5.el8uek.x86_64
# --- mixed UEK / RHCK: the other flavor never counts
check "OL8 RHCK running newest, UEK (higher version) installed" \
    4.18.0-553.190.1.el8_10.x86_64 - \
    4.18.0-553.182.1.el8_10.x86_64 4.18.0-553.190.1.el8_10.x86_64 5.4.17-2136.361.4.5.el8uek.x86_64
check "OL8 RHCK running, newer RHCK and UEK installed" \
    4.18.0-553.182.1.el8_10.x86_64 4.18.0-553.190.1.el8_10.x86_64 \
    4.18.0-553.182.1.el8_10.x86_64 4.18.0-553.190.1.el8_10.x86_64 5.4.17-2136.361.4.5.el8uek.x86_64
check "OL8 UEK running, only older UEK and newer-looking RHCK" \
    5.4.17-2136.355.3.4.el8uek.x86_64 - \
    5.4.17-2136.355.3.4.el8uek.x86_64 4.18.0-553.190.1.el8_10.x86_64
check "OL8 UEK6 running, UEK7 on el8 installed" \
    5.4.17-2136.361.4.5.el8uek.x86_64 5.15.0-209.161.7.2.el8uek.x86_64 \
    5.4.17-2136.361.4.5.el8uek.x86_64 5.15.0-209.161.7.2.el8uek.x86_64
# --- RHEL 9 minor release change el9_4 -> el9_5 is the same flavor
check "RHEL9 el9_4 -> el9_5" \
    5.14.0-427.13.1.el9_4.x86_64 5.14.0-503.11.1.el9_5.x86_64 \
    5.14.0-427.13.1.el9_4.x86_64 5.14.0-503.11.1.el9_5.x86_64
check "RHEL9 numeric segment length (99 vs 100)" \
    5.14.0-503.99.1.el9_5.x86_64 5.14.0-503.100.1.el9_5.x86_64 \
    5.14.0-503.99.1.el9_5.x86_64 5.14.0-503.100.1.el9_5.x86_64
check "RHEL9 running newest" \
    5.14.0-503.100.1.el9_5.x86_64 - \
    5.14.0-503.99.1.el9_5.x86_64 5.14.0-503.100.1.el9_5.x86_64
check "RHEL8 kernel-rt and +debug not mixed with standard" \
    4.18.0-553.182.1.el8_10.x86_64 - \
    4.18.0-553.182.1.el8_10.x86_64 4.18.0-553.190.1.rt7.391.el8_10.x86_64 4.18.0-553.190.1.el8_10.x86_64+debug
check "Fedora fc39 -> fc40" \
    6.10.12-100.fc39.x86_64 6.11.4-201.fc40.x86_64 \
    6.10.12-100.fc39.x86_64 6.11.4-201.fc40.x86_64
check "Amazon Linux 2023" \
    6.1.112-122.189.amzn2023.x86_64 6.1.115-126.197.amzn2023.x86_64 \
    6.1.112-122.189.amzn2023.x86_64 6.1.115-126.197.amzn2023.x86_64
# --- Debian / Ubuntu / SUSE (flavor suffix, unchanged behaviour)
check "Ubuntu generic, lowlatency ignored" \
    5.15.0-91-generic 5.15.0-101-generic \
    5.15.0-91-generic 5.15.0-101-generic 5.15.0-130-lowlatency
check "Ubuntu running newest" \
    5.15.0-101-generic - \
    5.15.0-91-generic 5.15.0-101-generic
check "Debian amd64, rt-amd64 ignored" \
    6.1.0-28-amd64 6.1.0-30-amd64 \
    6.1.0-28-amd64 6.1.0-30-amd64 6.1.0-31-rt-amd64
check "SUSE default" \
    6.4.0-150600.23.25-default 6.4.0-150600.23.30-default \
    6.4.0-150600.23.25-default 6.4.0-150600.23.30-default 6.4.0-150600.23.33-kvmsmall
check "Raspberry Pi +rpt" \
    6.6.51+rpt-rpi-v8 6.6.62+rpt-rpi-v8 \
    6.6.51+rpt-rpi-v8 6.6.62+rpt-rpi-v8 6.6.62+rpt-rpi-2712
# --- edge cases
check "no /boot/vmlinuz at all" 5.14.0-503.11.1.el9_5.x86_64 -
check "only the running kernel" 5.14.0-503.11.1.el9_5.x86_64 - 5.14.0-503.11.1.el9_5.x86_64
check "only a rescue image" 5.14.0-503.11.1.el9_5.x86_64 - 0-rescue-0123456789abcdef

echo "$((N - FAIL)) of $N checks passed"
[ "$FAIL" -eq 0 ]
