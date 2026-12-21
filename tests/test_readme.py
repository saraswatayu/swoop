"""The README's argument tables match the real signatures."""
import inspect
import re
from pathlib import Path

import pytest

import swoop

README = (Path(__file__).parent.parent / "README.md").read_text()


@pytest.mark.parametrize("name", ["search", "check_price"])
def test_argument_table_matches_signature(name):
    section = README.split(f"### `{name}(")[1].split("\n###")[0]
    first_cells = re.findall(r"^\| (`.*?) \| `", section, re.M)
    documented = re.findall(r"`(\w+)`", " ".join(first_cells))
    assert sorted(documented) == sorted(inspect.signature(getattr(swoop, name)).parameters)
