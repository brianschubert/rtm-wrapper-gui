"""
Atoms for implementing the command line interface.
"""
import argparse
import logging


def log_level(raw_arg: str) -> int:
    """
    Validate that the given CLI argument is a valid log level.

    References
    ==========

    1. https://docs.python.org/3/library/logging.html#logging.getLevelName
    """
    try:
        # Even though standard log levels are limited to {0, ..., 50}, we don't
        # validate the value of the integer. Log levels like -1 or 1000 are permitted.
        return int(raw_arg)
    except (TypeError, ValueError):
        pass

    # Attempt to lookup log level from string.
    resolved_level = logging.getLevelName(raw_arg)
    if isinstance(resolved_level, int):
        # A log level was found for the given level name.
        return resolved_level

    raise argparse.ArgumentTypeError(f"unable to interpret log level: {raw_arg}")
