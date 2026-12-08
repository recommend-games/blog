import logging
import sys


def init_logging(level: int) -> None:
    """Log to stdout, in the main process and in each worker process.

    Not in __main__, so worker processes can import it.
    """

    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        stream=sys.stdout,
    )
