"""Allow ``python -m fritzboxmonitoring``."""

from fritzboxmonitoring.cli import app


if __name__ == "__main__":
    app(prog_name="fbmon")
