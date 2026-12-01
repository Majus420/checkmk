#!/usr/bin/env python3
"""
test_kernel.py - tests the check-side kernel comparison (lib/common.py:
rpmvercmp, kernel_same_flavor, kernel_is_newer; agent_based: re-check of
"reboot|kernel" lines from older agent plug-ins)

- rpmvercmp is compared with the awk copy in the agent plug-in and, if the
  rpm binary is installed, with rpm's own rpm.vercmp
- no Checkmk site needed: cmk.agent_based.v2 is replaced by a stub

Run:    python3 tests/test_kernel.py        (from the package directory)
"""

from __future__ import annotations

import importlib.util
import itertools
import random
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PLUGINS = HERE / "local/lib/python3/cmk_addons/plugins/linux_updates"
AGENT = HERE / "local/share/check_mk/agents/plugins/linux_updates"


def _load(name: str, path: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


common = _load("cmk_addons.plugins.linux_updates.lib.common", PLUGINS / "lib/common.py")


def _stub_cmk() -> None:
    class _Any:
        def __init__(self, *a, **k):
            pass

        def __call__(self, *a, **k):
            return _Any()

        def __getattr__(self, name):
            return _Any()

    v2 = types.ModuleType("cmk.agent_based.v2")
    v2.__getattr__ = lambda name: _Any  # type: ignore[attr-defined]
    for name in ("cmk", "cmk.agent_based", "cmk_addons", "cmk_addons.plugins",
                 "cmk_addons.plugins.linux_updates", "cmk_addons.plugins.linux_updates.lib"):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules["cmk.agent_based.v2"] = v2


_stub_cmk()
check = _load("linux_updates_check", PLUGINS / "agent_based/linux_updates.py")


def _awk_program() -> str:
    text = AGENT.read_text()
    m = re.search(r"awk -v run=\"\$_run\" -v flavor=\"\$_flavor\" '(.*?)'\)", text, re.DOTALL)
    assert m, "awk program not found in agent plug-in"
    funcs = m.group(1).split("\n    {\n")[0]
    return funcs + '\n{ r = vercmp($1, $2); print (r > 0) - (r < 0) }\n'


def awk_vercmp(pairs: list[tuple[str, str]]) -> list[int]:
    data = "".join(f"{a} {b}\n" for a, b in pairs)
    out = subprocess.run(["awk", _awk_program()], input=data, capture_output=True, text=True,
                         check=True, env={"LC_ALL": "C"})
    return [int(x) for x in out.stdout.split()]


def rpm_vercmp(pairs: list[tuple[str, str]]) -> list[int] | None:
    """rpm's own comparison (rpm.vercmp in rpm's lua). It parses [E:]V-R, so
    only strings with at most one "-" (kernel releases) or none are given."""
    if not shutil.which("rpm"):
        return None
    res: list[int] = []
    for i in range(0, len(pairs), 200):
        lua = "".join(f'print(rpm.vercmp("{a}", "{b}"), " ")' for a, b in pairs[i:i + 200])
        out = subprocess.run(["rpm", "--eval", "%{lua:" + lua + "}"], capture_output=True, text=True, check=True)
        res += [int(x) for x in out.stdout.split()]
    return res


def sign(x: int) -> int:
    return (x > 0) - (x < 0)


KERNELS = [
    "5.4.17-2136.361.4.5.el8uek.x86_64",
    "5.4.17-2136.361.4.el8uek.x86_64",
    "5.4.17-2136.355.3.4.el8uek.x86_64",
    "5.15.0-209.161.7.2.el8uek.x86_64",
    "4.18.0-553.126.1.el8_10.x86_64",
    "4.18.0-553.190.1.el8_10.x86_64",
    "4.18.0-553.190.1.rt7.391.el8_10.x86_64",
    "5.14.0-427.13.1.el9_4.x86_64",
    "5.14.0-503.100.1.el9_5.x86_64",
    "5.14.0-503.99.1.el9_5.x86_64",
    "6.11.4-201.fc40.x86_64",
    "6.10.12-100.fc39.x86_64",
    "5.15.0-91-generic",
    "5.15.0-101-generic",
    "6.1.0-28-amd64",
    "1.0~rc1", "1.0", "1.0^git1", "1.0a", "1.0.a", "1.01", "1.001", "1.0.0", "a", "1", "",
]


class RpmVercmp(unittest.TestCase):
    def test_reported_case(self) -> None:
        self.assertGreater(common.rpmvercmp("5.4.17-2136.361.4.5.el8uek.x86_64",
                                            "5.4.17-2136.361.4.el8uek.x86_64"), 0)
        self.assertLess(common.rpmvercmp("5.4.17-2136.361.4.el8uek.x86_64",
                                         "5.4.17-2136.361.4.5.el8uek.x86_64"), 0)

    def test_known(self) -> None:
        for a, b, want in [
            ("1.0", "1.0", 0), ("1.0", "2.0", -1), ("2.0.1", "2.0", 1), ("2.0", "2.0.1", -1),
            ("5.5p1", "5.5p2", -1), ("5.5p10", "5.5p1", 1), ("10xyz", "10.1xyz", -1),
            ("xyz10", "xyz10.1", -1), ("1.0~rc1", "1.0", -1), ("1.0^git1", "1.0", 1),
            ("1.0^git1", "1.01", -1), ("1.001", "1.1", 0), ("1.0a", "1.0", 1), ("1.0", "1.0a", -1),
            ("99", "100", -1), ("503.99.1", "503.100.1", -1), ("1", "a", 1),
        ]:
            with self.subTest(a=a, b=b):
                self.assertEqual(sign(common.rpmvercmp(a, b)), want)

    def test_python_awk_rpm_agree(self) -> None:
        rnd = random.Random(1)
        alphabet = ["1", "2", "10", "0", "a", "b", "el", ".", "-", "_", "~", "^", "+"]
        pairs = list(itertools.product(KERNELS, KERNELS))
        pairs += [("".join(rnd.choices(alphabet, k=rnd.randint(0, 6))),
                   "".join(rnd.choices(alphabet, k=rnd.randint(0, 6)))) for _ in range(3000)]
        nonempty = [(a, b) for a, b in pairs if a and b]
        py = [sign(common.rpmvercmp(a, b)) for a, b in nonempty]
        self.assertEqual(awk_vercmp(nonempty), py, "awk copy in the agent differs from python")
        for_rpm = [(a, b) for a, b in nonempty if "-" not in a + b and ":" not in a + b] + [
            (a, b) for a, b in itertools.product(KERNELS, KERNELS) if a and b and (a + b).count("-") == 2
        ]
        ref = rpm_vercmp(for_rpm)
        if ref is None:
            print("note: rpm not installed, skipped comparison with rpm.vercmp", file=sys.stderr)
        else:
            diffs = [(p, r, sign(common.rpmvercmp(*p))) for p, r in zip(for_rpm, ref) if r != sign(common.rpmvercmp(*p))]
            self.assertEqual(diffs, [], "python differs from rpm.vercmp")


class Flavor(unittest.TestCase):
    def test_flavor(self) -> None:
        same = [
            ("5.4.17-2136.361.4.5.el8uek.x86_64", "5.4.17-2136.361.4.el8uek.x86_64"),
            ("5.4.17-2136.361.4.5.el8uek.x86_64", "5.15.0-209.161.7.2.el8uek.x86_64"),
            ("5.14.0-427.13.1.el9_4.x86_64", "5.14.0-503.11.1.el9_5.x86_64"),
            ("6.10.12-100.fc39.x86_64", "6.11.4-201.fc40.x86_64"),
            ("5.15.0-91-generic", "5.15.0-101-generic"),
            ("6.1.0-28-amd64", "6.1.0-30-amd64"),
        ]
        different = [
            ("5.4.17-2136.361.4.5.el8uek.x86_64", "4.18.0-553.190.1.el8_10.x86_64"),
            ("4.18.0-553.190.1.el8_10.x86_64", "5.4.17-2136.361.4.5.el8uek.x86_64"),
            ("4.18.0-553.182.1.el8_10.x86_64", "4.18.0-553.190.1.rt7.391.el8_10.x86_64"),
            ("4.18.0-553.182.1.el8_10.x86_64", "4.18.0-553.190.1.el8_10.x86_64+debug"),
            ("5.15.0-91-generic", "5.15.0-101-lowlatency"),
            ("6.1.0-28-amd64", "6.1.0-31-rt-amd64"),
        ]
        for a, b in same:
            with self.subTest(a=a, b=b):
                self.assertTrue(common.kernel_same_flavor(a, b))
        for a, b in different:
            with self.subTest(a=a, b=b):
                self.assertFalse(common.kernel_same_flavor(a, b))


class OldAgentLines(unittest.TestCase):
    """reboot|kernel lines of agent plug-ins up to 1.3.5 are re-checked"""

    def reboot(self, detail: str) -> list:
        section = check.parse_linux_updates([["meta", "1.3.5", "0"], ["reboot", "kernel", "1793069967", detail]])
        return section.reboot

    def test_reported_line_dropped(self) -> None:
        self.assertEqual(self.reboot("5.4.17-2136.361.4.5.el8uek.x86_64 -> 5.4.17-2136.361.4.el8uek.x86_64"), [])

    def test_other_flavor_dropped(self) -> None:
        self.assertEqual(self.reboot("4.18.0-553.190.1.el8_10.x86_64 -> 5.4.17-2136.361.4.5.el8uek.x86_64"), [])

    def test_real_update_kept(self) -> None:
        d = "5.4.17-2136.361.4.el8uek.x86_64 -> 5.4.17-2136.361.4.5.el8uek.x86_64"
        self.assertEqual(self.reboot(d), [("kernel", 1793069967.0, d)])
        d = "5.15.0-91-generic -> 5.15.0-101-generic"
        self.assertEqual(self.reboot(d), [("kernel", 1793069967.0, d)])

    def test_other_reboot_kinds_untouched(self) -> None:
        section = check.parse_linux_updates([["reboot", "flag", "0", "linux-image"], ["reboot", "kernel", "0", ""]])
        self.assertEqual([k for k, _t, _d in section.reboot], ["flag", "kernel"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
