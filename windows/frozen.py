"""Both executables use the same application and bundled Python runtime."""
from pathlib import Path
import sys

if Path(sys.executable).stem.lower() == "crast-worker":
    from crastlib.worker import main
    sys.exit(main(sys.argv[1:]))
else:
    from crastlib.cli import main
    sys.exit(main())
