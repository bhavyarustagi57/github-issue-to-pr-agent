import signal
import threading

stopping = threading.Event()


def stop(_signum: int, _frame: object) -> None:
    stopping.set()


signal.signal(signal.SIGINT, stop)
signal.signal(signal.SIGTERM, stop)
stopping.wait()
