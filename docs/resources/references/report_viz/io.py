"""
Background I/O for report files.

References
==========

 - https://stackoverflow.com/questions/16879971/example-of-the-right-way-to-use-qthread-in-pyqt
 - https://stackoverflow.com/q/20324804
 - https://stackoverflow.com/q/52973090

"""
import json
import logging
import pathlib
import time
from collections import defaultdict
from typing import Any

from PyQt6 import QtCore

from performer_merger.io import _load_single_report
from report_viz.report import PerformerReportTree


class ReportLoaderWorker(QtCore.QObject):
    """
    Worker for loading a performer report file in the background.

    This worker should be run in a separate Qt thread (not in the GUI thread).

    Progress, errors, and the final result are reported back to the main thread over
    Qt signals.

    Work can be started using the `load_report_file` slot, and cancelled midway through
    using the `cancel` slot.
    """

    new_job = QtCore.pyqtSignal(pathlib.Path)

    result_ready = QtCore.pyqtSignal(PerformerReportTree)

    error = QtCore.pyqtSignal(Exception)

    progress_changed = QtCore.pyqtSignal(int)

    range_changed = QtCore.pyqtSignal(int, int)

    status_changed = QtCore.pyqtSignal((str,), (str, str))

    _canceled_flag: bool

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._canceled_flag = False

        self.new_job[pathlib.Path].connect(self.load_report_file)

    @QtCore.pyqtSlot(pathlib.Path)
    def load_report_file(self, report_path: pathlib.Path) -> None:
        logger = logging.getLogger(__name__)
        logger.debug(
            "%s got job to load report file %s",
            QtCore.QThread.currentThread().objectName(),
            report_path,
        )
        self._canceled_flag = False
        try:
            reports = self._load_report_file(report_path)
            self.result_ready[PerformerReportTree].emit(reports)
        except Exception as ex:
            self.error[Exception].emit(ex)
        logger.debug("finished job")

    @QtCore.pyqtSlot()
    def cancel(self) -> None:
        logger = logging.getLogger(__name__)
        logger.debug("setting canceled flag")
        self._canceled_flag = True

    def _load_report_file(self, report_path: pathlib.Path) -> PerformerReportTree:

        self.range_changed[int, int].emit(0, 0)
        self.status_changed[str].emit("Parsing JSON")

        with open(report_path, "r") as fd:
            try:
                performer_dict = json.load(fd)
            except json.JSONDecodeError as ex:
                raise ValueError(
                    f"report file contains invalid JSON: {report_path}"
                ) from ex

        if not isinstance(performer_dict, dict):
            raise ValueError(
                f"report file {report_path} does not have a dictionary as the top-level object"
            )

        try:
            raw_reports = performer_dict["reports"]
        except (TypeError, KeyError) as ex:
            raise ValueError(
                "report file has bad format - expected top-level key 'reports' containing a list"
            ) from ex

        self.range_changed[int, int].emit(0, len(raw_reports))
        self.status_changed[str].emit("Loading reports")

        loaded_reports = []
        report_types: dict[str, int] = defaultdict(int)

        # Number of processed reports between status  updates.
        # Roughly every 1%.
        status_update_period = max(1, len(raw_reports) // 100)

        for report_num, report_dict in enumerate(performer_dict["reports"]):
            self.progress_changed[int].emit(report_num)

            if self._canceled_flag:
                raise RuntimeError("cancelled by user")

            loaded_report = _load_single_report(report_dict)
            report_types[loaded_report.report_type[:6]] += 1

            # Only emit status update occasionally for performance reasons.
            if report_num % status_update_period == 0:
                summary = ",  ".join(
                    f"{kind.capitalize()}: {count}"
                    for kind, count in report_types.items()
                )
                self.status_changed[str, str].emit("Loading reports", summary)

            loaded_reports.append(loaded_report)

        # Temporary example.
        # Verifies that this worker is indeed running in a separate thread.
        self.status_changed.emit("Building tree")
        self.range_changed[int, int].emit(0, 0)
        self.progress_changed.emit(0)
        time.sleep(0.5)
        tree = PerformerReportTree(loaded_reports)

        if self._canceled_flag:
            raise RuntimeError("cancelled by user")

        return tree
