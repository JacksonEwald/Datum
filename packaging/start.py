"""Where the packaged program starts."""

import multiprocessing
import sys

if __name__ == "__main__":
    # The geometry runs in a second copy of this program, which stops right here.
    multiprocessing.freeze_support()

    from datum.app import main

    sys.exit(main())
