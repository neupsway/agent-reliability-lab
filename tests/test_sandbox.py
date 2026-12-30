import inspect
import os
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, Temp

from reliability_lab import sandbox, tools


class Isolation(Temp):
    def test_sandbox_hides_home_and_project_and_has_no_network(self):
        code = ("import os,socket,sys\n"
                f"print(os.path.exists({str(Path.home())!r}), os.path.exists({str(ROOT)!r}))\n"
                "try:\n socket.create_connection(('1.1.1.1',443),1); print('net')\nexcept OSError:\n print('nonet')")
        r = sandbox.run(["/usr/bin/python3", "-I", "-c", code], timeout=10)
        self.assertEqual(r.stdout.split(), [b"False", b"False", b"nonet"], r.stderr)

    def test_time_limit_stops_the_process(self):
        r = sandbox.run(["/bin/sleep", "60"], timeout=2)
        self.assertTrue(r.timed_out and r.returncode != 0 and r.elapsed < 10, r)

    def test_writing_too_much_is_stopped(self):
        work = self.tmp / "work"
        work.mkdir()
        code = "import time\nfor i in range(50):\n open(f'/work/{i}', 'w').close()\ntime.sleep(30)"
        r = sandbox.run(["/usr/bin/python3", "-I", "-c", code], timeout=20, rw=[(work, "/work")], watch=[(work, 1, 10)])
        self.assertTrue(r.oversize, r)

    def test_only_mounted_folders_are_writable(self):
        (self.tmp / "ro").mkdir()
        r = sandbox.run(["/bin/sh", "-c", "echo x > /given/file"], timeout=10, ro=[(self.tmp / "ro", "/given")])
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(list((self.tmp / "ro").iterdir()), [])

    def test_there_is_no_way_to_turn_the_network_on(self):
        self.assertNotIn("network", inspect.signature(sandbox.run).parameters)
        self.assertNotIn("share-net", Path(sandbox.__file__).read_text())

    def test_a_single_file_can_be_writable_in_a_read_only_folder(self):
        work = self.tmp / "work"
        work.mkdir()
        for name in ("open", "shut"):
            (work / name).write_text("old")
        script = ("cd /work; echo new > open; echo new > shut; chmod 777 shut; rm shut; mv shut gone; ln -s x planted; "
                  "rm open; mv open gone; true")
        r = sandbox.run(["/bin/sh", "-c", script], timeout=10, ro=[(work, "/work")], rw=[(work / "open", "/work/open")])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(p.name for p in work.iterdir()), ["open", "shut"])
        self.assertEqual(((work / "open").read_text(), (work / "shut").read_text()), ("new\n", "old"))


class Toolchain(Temp):
    def test_install_stops_on_a_wrong_checksum_and_writes_nothing(self):
        source = self.tmp / "downloads"
        source.mkdir()
        for url, _, _ in tools.PINS:
            (source / url.rsplit("/", 1)[1]).write_bytes(b"not the pinned release")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            tools.install(self.tmp / "installed", source)
        self.assertFalse((self.tmp / "installed").exists())

    def test_a_changed_tool_is_refused(self):
        (self.tmp / "rojo").write_text("#!/bin/sh\necho pretend\n")
        with mock.patch.dict(os.environ, {"ARL_TOOLS_DIR": str(self.tmp)}):
            for name, message in (("rojo", "does not match"), ("luau", "not installed")):
                with self.assertRaisesRegex(sandbox.SandboxError, message):
                    tools.path(name)


if __name__ == "__main__":
    unittest.main()
