"""
Misc utilities.
"""
from __future__ import annotations

import logging.config
from typing import NamedTuple


class Interval(NamedTuple):
    start: float
    end: float

    def __contains__(self, item: float) -> bool:
        return self.start <= item <= self.end

    @classmethod
    def reals(cls) -> Interval:
        return cls(float("-inf"), float("inf"))

    @classmethod
    def null(cls) -> Interval:
        return cls(float("nan"), float("nan"))

    @classmethod
    def unit(cls) -> Interval:
        return cls(0.0, 1.0)

    @property
    def length(self) -> float:
        return self.end - self.start

    def overlaps(self, other: Interval) -> bool:
        """
        Return True if the given interval overlaps with this intervals

        >>> Interval(0.0, 10.0).overlaps(Interval(5.0, 6.0))
        True
        >>> Interval(0.0, 5.0).overlaps(Interval(5.0, 6.0))
        True
        >>> Interval(0.0, 4.0).overlaps(Interval(5.0, 6.0))
        False
        """
        overlap_start = max(self.start, other.start)
        overlap_end = min(self.end, other.end)

        return overlap_start <= overlap_end

    def contains(self, other: Interval) -> bool:
        """
        Return True if the given interval is fully contained in this interval.

        >>> Interval(0, 100).contains(Interval(20, 30))
        True
        >>> Interval(0, 100).contains(Interval(90, 110))
        False
        >>> Interval(0, 100).contains(Interval(-100, 200))
        False
        >>> Interval(0, 100).contains(Interval(0, 100))
        True
        """
        return other.start in self and other.end in self

    def dilate(self, factor: float) -> Interval:
        """
        Re-scale the specified interval by the given factor, such that its center
        remains the same and its length becomes factor times its old length.

        >>> Interval.unit().dilate(2)
        Interval(start=-0.5, end=1.5)
        >>> Interval.unit().dilate(0.5)
        Interval(start=0.25, end=0.75)
        >>> Interval.unit().dilate(0)
        Interval(start=0.5, end=0.5)
        >>> Interval.reals().dilate(2) == Interval.reals()
        True
        >>> Interval.unit().dilate(float("inf")) == Interval.reals()
        True
        """
        if factor < 0:
            raise ValueError("factor must be non-negative")

        end_offset = (factor - 1) * self.length / 2
        return Interval(self.start - end_offset, self.end + end_offset)


def setup_debug_root_logging(level: int = logging.NOTSET) -> None:
    """
    Configure the root logger with a basic logging configuration.

    All records at the given level or above will be written to stdout.

    This function should be called once near the start of an application entry point,
    BEFORE any calls to ``logging.getLogger`` are made.

    Disables any existing loggers.
    """
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": True,
            "formatters": {
                "console": {
                    "format": "[{asctime},{msecs:06.2f}] {levelname:7s} ({threadName}:{name}) {funcName}:{lineno} {message}",
                    "style": "{",
                    "datefmt": "%Y-%m-%d %H:%M:%S",
                    "validate": True,
                },
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "console",
                    "level": "NOTSET",  # Capture everything.
                    "stream": "ext://sys.stdout",
                }
            },
            "root": {"handlers": ["console"], "level": level},
        }
    )


def format_hms(seconds: float, include_zero: bool = True, frac_digits: int = 0) -> str:
    """
    Format the given duration in seconds as human-readable
    hours, minutes, and seconds.

    >>> format_hms(123)
    '0h 2m 3s'
    >>> format_hms(123, False)
    '2m 3s'
    >>> format_hms(123*60 + 45)
    '2h 3m 45s'
    >>> format_hms(123.456, frac_digits=2)
    '0h 2m 3.46s'
    """
    running_seconds = seconds

    disp_hours = int(running_seconds / 3600)
    running_seconds = running_seconds % 3600
    disp_minutes = int(running_seconds / 60)
    disp_seconds = running_seconds % 60

    parts = (disp_hours, disp_minutes, f"{disp_seconds:.{frac_digits}f}")
    suffixes = ("h", "m", "s")

    return " ".join(
        f"{value}{suffix}"
        for value, suffix in zip(parts, suffixes)
        if include_zero or value != 0
    )
