"""Prompt templates, one `.txt` file each (P6.7): edit the text, not the code.

Placeholders are `$name`, filled by `string.Template`; JSON braces need no escaping.
"""

from functools import cache
from importlib.resources import files
from string import Template


@cache
def load(name: str) -> str:
    """The template `name.txt`, without the newline that ends the file."""
    return files(__name__).joinpath(f"{name}.txt").read_text(encoding="utf-8").removesuffix("\n")


def render(name: str, **values: object) -> str:
    return Template(load(name)).substitute(values)
