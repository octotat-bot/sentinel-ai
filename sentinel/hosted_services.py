"""Start the six Linux HTTP workers from one clean, single-threaded interpreter."""
import os
import signal
import sys
import time

from .live import SERVICES, serve


def supervise(port):
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    children = set()
    try:
        for service in SERVICES:
            pid = os.fork()
            if pid == 0:
                signal.signal(signal.SIGTERM, signal.SIG_DFL)
                try:
                    serve(service, port)
                finally:
                    os._exit(1)
            children.add(pid)

        while not stopping:
            exited, _ = os.waitpid(-1, os.WNOHANG)
            if exited:
                children.remove(exited)
                raise RuntimeError("An internal HTTP service exited")
            time.sleep(.25)
    finally:
        for pid in children:
            os.kill(pid, signal.SIGTERM)
        for pid in children:
            os.waitpid(pid, 0)


if __name__ == "__main__":
    supervise(int(sys.argv[1]))
