"""The version the server reports to a client. Offline."""

import pathlib
import re
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from crossref_mcp_server import server  # noqa: E402

PYPROJECT = '[build-system]\nrequires = ["hatchling"]\n\n[project]\nname = "{name}"\nversion = "{version}"\n\n[project.urls]\nversion = "9.9.9"\n'


class VersionTest(unittest.TestCase):
    def test_a_checkout_gives_the_version_in_its_pyproject(self):
        version = re.search(r'(?m)^version = "([^"]+)"$', (ROOT / "pyproject.toml").read_text(encoding="utf-8")).group(1)
        self.assertEqual(server._checkout_version(ROOT), version)
        # The package under src/ finds the same file two folders up
        self.assertEqual(server._server_version(), version)

    def test_only_this_projects_pyproject_is_read(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            self.assertIsNone(server._checkout_version(folder), "no pyproject.toml")
            (folder / "pyproject.toml").write_text(PYPROJECT.format(name="another-project", version="3.2.1"), encoding="utf-8")
            self.assertIsNone(server._checkout_version(folder), "another project's file")
            (folder / "pyproject.toml").write_text(PYPROJECT.format(name="crossref-mcp-server", version="3.2.1"), encoding="utf-8")
            self.assertEqual(server._checkout_version(folder), "3.2.1")
            (folder / "pyproject.toml").write_text('[project]\nname = "crossref-mcp-server"\n', encoding="utf-8")
            self.assertIsNone(server._checkout_version(folder), "no version in the file")

    def test_the_server_is_given_its_version(self):
        made = server._create_server()
        # mcp 2.x keeps it on the server, mcp 1.x on the server inside it
        self.assertEqual(getattr(made, "version", None) or made._mcp_server.version, server._server_version())


if __name__ == "__main__":
    unittest.main()
