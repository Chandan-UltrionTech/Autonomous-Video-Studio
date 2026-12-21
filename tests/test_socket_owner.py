"""Run directly in Linux with PYTHONPATH=backend python3 tests/test_socket_owner.py."""
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from studio.socket_owner import owned_socket


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux broker lifecycle")
class RendererOwnership(unittest.TestCase):
    def test_crash_and_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "render.sock"
            dead = subprocess.run([sys.executable, "-c", """
import os, sys, socket
from pathlib import Path
from studio.socket_owner import owned_socket
with owned_socket(Path(sys.argv[1])):
    server = socket.socket(socket.AF_UNIX)
    server.bind(sys.argv[1])
    server.listen()
    os._exit(73)
""", str(path)], env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}, timeout=15)
            self.assertEqual(dead.returncode, 73)
            self.assertTrue(path.is_socket())
            with socket.socket(socket.AF_UNIX) as live:
                with owned_socket(path):
                    live.bind(str(path))
                    live.listen()
                    with self.assertRaises(BlockingIOError), owned_socket(path):
                        pass
                with self.assertRaises(FileExistsError), owned_socket(path):
                    pass
                self.assertTrue(path.is_socket())
            path.unlink()
            path.write_text("keep")
            with self.assertRaises(FileExistsError), owned_socket(path):
                pass
            self.assertEqual(path.read_text(), "keep")
            link = Path(temp) / "link.sock"
            link.symlink_to(path)
            with self.assertRaises(FileExistsError), owned_socket(link):
                pass


if __name__ == "__main__":
    unittest.main()
