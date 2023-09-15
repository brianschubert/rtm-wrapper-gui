from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from beartype import beartype
from nptyping import NDArray, Number
from typing_extensions import Self, TypeAlias


@beartype
@dataclass
class CoordinatedArray:
    """An array whose entries have associated physical-unit coordinates."""

    data: NDArray[Literal["*, ..."], Number]

    axes: list[NDArray[Literal["*"], Number]]

    def __init__(
        self,
        data: NDArray[Literal["*, *, ..."], Number] | NDArray[Literal["*"], Number],
        axes: list[NDArray[Literal["*"], Number] | None],
    ) -> None:
        if data.ndim != len(axes):
            raise ValueError(
                f"dimension mismatch - data has {data.ndim} dimensions, but {len(axes)} axes were given"
            )

        for dim, ax in enumerate(axes):
            if ax is None:
                axes[dim] = np.arange(data.shape[dim])

        self.data = data
        self.axes = axes

    @property
    def copy(self) -> Self:
        return CoordinatedArray(
            data=self.data.copy(),
            x_axis=self.x_axis.copy(),
            y_axis=self.y_axis.copy(),
        )

    def __getitem__(self, item: Any) -> CoordinatedArray:
        index = _expand_index(item)

        return CoordinatedArray(
            data=self.data[index],
            axes=[ax[sub_index] for ax, sub_index in zip(self.axes, index)],
        )


def imaxes2extent(
    x_axis: NDArray[Literal["*"], Number], y_axis: NDArray[Literal["*"], Number]
) -> tuple[float, float, float, float]:
    """
    Extent of this image in physical units.

    Intended for passing to ``matplotlib.axes.Axes.imshow``.

    Note that this method returns the y-axis endpoints swapped, since imshow
    treats the y-axis extent values as being bottom-to-top, but plots the image
    top-to-bottom.
    """
    return x_axis[0], x_axis[-1], y_axis[-1], y_axis[0]


def _expand_index(val, expand_len: int = 0) -> tuple[slice, ...]:
    """
    Marshal the given index value into an indintically behaved index tuple with at least
    the given length.

    >>> class _IndexGetter:
    ...     def __getitem__(self, val):
    ...         return val
    >>> index_getter = _IndexGetter()
    >>> _expand_index(index_getter[:])
    (slice(None, None, None),)
    >>> _expand_index(index_getter[:, 1, [2,3], 4:5:6, True])
    (slice(None, None, None), 1, [2, 3], slice(4, 5, 6), True)
    >>> _expand_index(index_getter[..., 0])
    (Ellipsis, 0)
    >>> _expand_index(index_getter[..., 0], 2)
    (Ellipsis, 0)
    >>> _expand_index(index_getter[..., 0], 3)
    (slice(None, None, None), slice(None, None, None), 0)
    >>> _expand_index(index_getter[..., 0], 4)
    (slice(None, None, None), slice(None, None, None), slice(None, None, None), 0)
    >>> _expand_index(index_getter[1, ..., 2], 5)
    (1, slice(None, None, None), slice(None, None, None), slice(None, None, None), 2)
     >>> _expand_index(index_getter[1, :, 2], 5)
     (1, slice(None, None, None), 2, slice(None, None, None), slice(None, None, None))
    """

    expanded = val

    if not isinstance(expanded, tuple):
        expanded = (expanded,)

    if len(expanded) >= expand_len:
        return expanded

    try:
        ellipsis_pos = expanded.index(...)
        replace_count = 1
    except ValueError:
        ellipsis_pos = len(expanded)
        replace_count = 0

    return (
        expanded[:ellipsis_pos]
        + ((slice(None),) * (expand_len - len(expanded) + replace_count))
        + expanded[ellipsis_pos + 1 :]
    )
