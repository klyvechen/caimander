"""What an installed caimander holds: every file the program reads, and a wheel that really carries them."""
import glob
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tracked(*paths):
    """The files git tracks in this checkout, under the given paths."""
    try:
        out = subprocess.run(["git", "-C", ROOT, "ls-files", "-z", "--"] + list(paths), stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        raise unittest.SkipTest("not a git checkout")
    return [name for name in out.decode("utf-8").split("\0") if name]


def can_build():
    """setuptools 61 is the first that reads pyproject.toml; before 70.1 a wheel needs the wheel package too."""
    try:
        import setuptools
    except ImportError:
        return False
    version = tuple(int(n) for n in re.findall(r"\d+", setuptools.__version__)[:2])
    return version >= (70, 1) or (version >= (61, 0) and importlib.util.find_spec("wheel") is not None)


class PackageTest(unittest.TestCase):
    def data_files(self):
        return [name for name in tracked("caimander") if not name.endswith(".py")]

    def test_package_data_covers_every_tracked_file_that_is_not_python(self):
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
            listed = re.search(r"(?m)^caimander = \[(.*)\]$", f.read())[1]
        package = os.path.join(ROOT, "caimander")
        shipped = {os.path.normpath(path) for pattern in re.findall(r'"([^"]+)"', listed)
                   for path in glob.glob(os.path.join(package, pattern))}
        self.assertEqual([], [name for name in self.data_files() if os.path.join(ROOT, os.path.normpath(name)) not in shipped])

    @unittest.skipUnless(can_build(), "no wheel build here: needs setuptools 61+ (with the wheel package before 70.1)")
    def test_a_built_wheel_carries_them_and_the_installed_command_starts(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "src")      # a copy: build/ and *.egg-info must not land in the repository
            for name in tracked():
                if os.path.isfile(os.path.join(ROOT, name)):
                    os.makedirs(os.path.dirname(os.path.join(source, name)), exist_ok=True)
                    shutil.copyfile(os.path.join(ROOT, name), os.path.join(source, name))
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            env["HOME"] = tmp

            def run(*args):
                done = subprocess.run(args, cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
                self.assertEqual(0, done.returncode, done.stdout.decode("utf-8", "replace")[-2000:])

            run(sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--no-index", "-w", "out", source)
            wheel, = glob.glob(os.path.join(tmp, "out", "*.whl"))
            with zipfile.ZipFile(wheel) as built:
                names = set(built.namelist())
            for name in self.data_files():
                self.assertIn(name, names)
            for name in ("caimander/board.css", "caimander/icon.svg", "caimander/apple-touch-icon.png"):
                self.assertIn(name, names)
            self.assertTrue([n for n in names if n.startswith("caimander/hub/templates/")])
            run(sys.executable, "-m", "venv", "venv")
            run("venv/bin/python", "-m", "pip", "install", "--no-deps", "--no-index", wheel)
            run("venv/bin/caimander", "--help")
            run("venv/bin/python", "-c", "import caimander.server")      # it reads the icons as it loads
