import sys

from datum.app import main

# The geometry process loads this file too, and must not open a second window.
if __name__ == "__main__":
    sys.exit(main())
