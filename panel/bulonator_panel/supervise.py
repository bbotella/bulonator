"""Vigila el proceso hijo incluso si el servidor termina sin ejecutar su limpieza."""

import os
import signal
import subprocess
import sys
import time


def main():
    owner = int(sys.argv[1])
    proc = subprocess.Popen(sys.argv[2:])
    while True:
        try:
            return proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            if os.getppid() != owner:
                signal.signal(signal.SIGTERM, signal.SIG_IGN)
                os.killpg(os.getpgrp(), signal.SIGTERM)
                time.sleep(0.5)
                os.killpg(os.getpgrp(), signal.SIGKILL)


if __name__ == "__main__":
    sys.exit(main())
