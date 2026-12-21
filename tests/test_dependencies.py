"""Published dependency metadata."""
import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.version import Version

PYPROJECT = (Path(__file__).parent.parent / "pyproject.toml").read_text()


def test_python_310_gets_the_newest_airportsdata_it_supports():
    # "2026.6.24" sorts below the older "20260315", so an open range picks March.
    pins = [Requirement(line) for line in re.findall(r'"(airportsdata.*)"', PYPROJECT)]
    chosen = [pin for pin in pins if pin.marker and pin.marker.evaluate({"python_version": "3.10"})]
    assert [pin.specifier.contains(Version("20260315")) for pin in chosen] == [False]
