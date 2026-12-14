"""`python -m ask_kit`: the way the assistants start it, so that nothing depends on the PATH."""

import sys

from ask_kit.ask import main

sys.exit(main())
