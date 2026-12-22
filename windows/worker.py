import sys

sys.dont_write_bytecode = True

from crastlib.worker import main

sys.exit(main(sys.argv[1:]))
