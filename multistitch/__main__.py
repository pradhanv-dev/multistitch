"""Allow `python -m multistitch ...` to invoke the CLI."""

import sys

from .cli import main


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
