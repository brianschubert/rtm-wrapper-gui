"""
Access to importlib resources.
"""

import importlib.resources as importlib_resources
from importlib.abc import Traversable
from typing import Final

GUI_RESOURCES: Final[Traversable] = importlib_resources.files(__package__)

ICON: Final[Traversable] = GUI_RESOURCES / "icon.gif"

LOGO: Final[Traversable] = GUI_RESOURCES / "logo.png"

LOGO_16: Final[Traversable] = GUI_RESOURCES / "logo_16.png"
