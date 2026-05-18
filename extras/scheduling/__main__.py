"""Allow `python -m extras.scheduling.scheduler` to work via `python -m extras.scheduling`."""
from extras.scheduling.scheduler import main
import sys

sys.exit(main())
