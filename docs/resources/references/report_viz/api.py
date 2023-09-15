import argparse
import logging
import pathlib
import shlex
import signal
import sys
from typing import Callable, Final

import matplotlib.style as mpl_style
from PyQt6 import QtWidgets
from PyQt6.QtCore import QTimer

from report_viz import cli
from report_viz import gui as viz_gui
from report_viz import util


def _make_parser() -> argparse.ArgumentParser:
    """
    Create CLI argument parser.
    """
    parser = argparse.ArgumentParser()

    parser.add_argument("--log-level", type=cli.log_level, default=logging.WARNING)
    parser.add_argument("--report", type=pathlib.Path)
    parser.add_argument("--qt-args", type=str, default="")
    parser.add_argument("--splash", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--theme", choices=_THEMES.keys(), default="default")

    return parser


def _load_available_themes() -> dict[str, Callable[[QtWidgets.QApplication], None]]:
    themes = {"default": lambda _: None}

    for style in QtWidgets.QStyleFactory.keys():
        themes[style] = lambda app, style=style: app.setStyle(style)

    try:
        import qdarktheme

        themes["qdarktheme-dark"] = lambda _: qdarktheme.setup_theme("dark")
        themes["qdarktheme-light"] = lambda _: qdarktheme.setup_theme("light")
    except ImportError:
        pass

    try:
        # Note PyQt6 needs to be imported before qt_material is.
        import qt_material

        for theme_file in qt_material.list_themes():
            name = f"qtmaterial-{theme_file[:-4].replace('_', '-')}"
            themes[name] = lambda app, theme=theme_file: qt_material.apply_stylesheet(
                app, theme
            )

    except ImportError:
        pass

    return themes


_THEMES: Final = _load_available_themes()


def run() -> None:
    main(sys.argv[1:])


def main(args: list[str]) -> None:

    parsed_args = _make_parser().parse_args(args)

    util.setup_debug_root_logging(parsed_args.log_level)
    logger = logging.getLogger(__name__)
    logger.debug("cli %r", parsed_args)

    qt_argv = sys.argv[:1] + shlex.split(parsed_args.qt_args)
    logger.debug(f"starting QApplication with {qt_argv=}")
    app = QtWidgets.QApplication(qt_argv)

    logger.debug("setting theme")
    _THEMES[parsed_args.theme](app)
    if "-dark" in parsed_args.theme:
        mpl_style.use("dark_background")

    logger.debug("creating main window")
    window = viz_gui.MainWindow()
    window.resize(1200, 600)

    if parsed_args.splash:
        window._report_figure.show_splash()

    if parsed_args.report is not None:
        window._report_chooser_a.set_report_file(parsed_args.report)
        window._report_chooser_a.load_report_file()

    logger.debug("showing main window")
    window.show()

    # Ensure quick and graceful exit on keyboard interrupt when the Qt event
    # loop is running without any events.
    # https://stackoverflow.com/questions/4938723/
    signal.signal(
        signal.SIGINT,
        lambda *_args: QtWidgets.QApplication.quit(),
    )
    _timer = _setup_periodic_interrupt()

    logger.debug("starting app")
    app.exec()
    logger.debug("exiting normally")


def _setup_periodic_interrupt(msec: int = 1000) -> QTimer:
    """
    Ensure the that Python interpreter gets to run periodically while the Qt event
    loop is running.

    This is helpful for making sure that this program quits shortly after a
    keyboard interrupt is raised instead of stalling until the next Qt event.

    References
    ==========

    - https://stackoverflow.com/questions/4938723/
    """
    timer = QTimer()
    timer.start(msec)
    timer.timeout.connect(lambda: None)
    return timer
