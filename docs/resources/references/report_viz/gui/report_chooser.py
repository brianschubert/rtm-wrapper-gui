"""

References
==========

1. https://stackoverflow.com/questions/16879971/example-of-the-right-way-to-use-qthread-in-pyqt
2. https://stackoverflow.com/q/20324804
3. https://stackoverflow.com/q/52973090
4. https://doc.qt.io/qtforpython-5/PySide2/QtCore/QCoreApplication.html#PySide2.QtCore.PySide2.QtCore.QCoreApplication.exec_,
"""
from __future__ import annotations

import logging
import os.path
import pathlib
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Optional, Union

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from report_viz import util
from report_viz.io import ReportLoaderWorker
from report_viz.report import PerformerReportTree, SignalCommsSignature


class ReportFileChooser(QtWidgets.QWidget):
    """
    Widget for choosing and loading performer reports.

    This widget loads new reports using a background worker, and provides
    a live progress dialog.

    Using a background worker is necessary so that loading reports doesn't completely
    freeze the GUI thread.
    """

    reports_changed = QtCore.pyqtSignal(PerformerReportTree)
    """
    Signal emitted when a performer report is successfully loaded.
    """

    _file_textbox: QtWidgets.QLineEdit
    _browse_button: QtWidgets.QPushButton
    _progress_dialog: QtWidgets.QProgressDialog
    _summary_tree: QtWidgets.QTreeWidget

    _loader_worker: ReportLoaderWorker
    _worker_thread: QtCore.QThread

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._init_widgets()
        self._init_signals()

    def _init_widgets(self) -> None:
        top_layout = QtWidgets.QVBoxLayout()
        top_layout.setContentsMargins(0, 0, 0, 0)

        self._file_textbox = QtWidgets.QLineEdit()
        self._file_textbox.setPlaceholderText("Report file...")
        self._file_textbox.setCompleter(_RelativePathCompleter())
        top_layout.addWidget(self._file_textbox)

        self._browse_button = QtWidgets.QPushButton()
        self._browse_button.setText("Browse")
        top_layout.addWidget(self._browse_button)

        self._summary_tree = QtWidgets.QTreeWidget()
        self._summary_tree.setColumnCount(2)
        self._summary_tree.setHeaderLabels(["Field", "Value"])
        self._summary_tree.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        header_font = QFont()
        header_font.setWeight(QFont.Weight.Bold)
        self._summary_tree.header().setFont(header_font)
        self._summary_tree.header().setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.ResizeToContents
        )
        self._summary_tree.setIndentation(10)  # Default 20
        self._summary_tree.setStyleSheet(
            """
            QTreeView::item { padding: 2px }
            """
        )
        # self._summary_textbox.setFrameShape(QtWidgets.QFrame.Shape.Box)
        top_layout.addWidget(self._summary_tree)

        self.setLayout(top_layout)

        # Create dialog widget. This widget is hidden/closed except during report loading.
        self._progress_dialog = QtWidgets.QProgressDialog()
        self._progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self._progress_dialog.setWindowTitle("Loading Reports")
        self._progress_dialog.setFixedSize(265, 110)
        self._progress_dialog.setCancelButtonText("Cancel")
        self._progress_dialog.setAutoClose(False)
        self._progress_dialog.close()

        # Start worker thread.
        # NOTE: just moving the worker to the worker thread isn't sufficient to
        # ensure that work happens in the worker thread (e.g., calling
        # self._loader_worker.method() would run in the current thread, not the worker
        # thread). To make sure work happens in the worker thread, jobs are submitted
        # and results are received via Qt signals. See references in module docstring
        # for more details.
        self._loader_worker = ReportLoaderWorker()
        self._worker_thread = QtCore.QThread(self)
        self._worker_thread.setObjectName("ReportLoaderWorker")
        self._loader_worker.moveToThread(self._worker_thread)
        self._worker_thread.start()

    def _init_signals(self) -> None:
        self._browse_button.clicked[bool].connect(self._browse_button_clicked)

        self._file_textbox.returnPressed.connect(self.load_report_file)

        self.reports_changed[PerformerReportTree].connect(self._update_summary)

        # Connect signals from worker thread.
        # This is how the worker thread updates the progress dialog in this thread,
        # and how it reports back results or errors.
        self._loader_worker.progress_changed.connect(self._on_progress)
        self._loader_worker.range_changed.connect(self._on_range)
        self._loader_worker.status_changed[str].connect(self._on_status)
        self._loader_worker.status_changed[str, str].connect(self._on_status)
        self._loader_worker.result_ready.connect(self._on_ready)
        self._loader_worker.error.connect(self._on_error)
        self._progress_dialog.canceled.connect(self._on_cancel)

        # Make sure the worker thread quits before the Qt app exits.
        # Per [4],
        # > We recommend that you connect clean-up code to the aboutToQuit() signal,
        # > instead of putting it in your application’s main() function because on
        # > some platforms the call may not return.
        QtCore.QCoreApplication.instance().aboutToQuit.connect(self._on_about_to_quit)

    def set_report_file(self, report_file: Union[str, pathlib.Path]) -> None:
        path = pathlib.Path(report_file).resolve()
        cwd = pathlib.Path.cwd()
        if path.is_relative_to(cwd):
            path = path.relative_to(cwd)
        self._file_textbox.setText(str(path))

    @QtCore.pyqtSlot()
    def load_report_file(self):
        logger = logging.getLogger(__name__)

        text = self._file_textbox.text()
        if text == "":
            self._on_ready(PerformerReportTree([]))
            return

        report_file = pathlib.Path(text)

        # Start loading the report file in the worker thread. Progress, results, and
        # errors are communicated back to the current thread (the GUI thread) via Qt
        # signals.

        logger.debug("assigning worker to load reports from %s", report_file)
        self._loader_worker.new_job[pathlib.Path].emit(report_file)

    @QtCore.pyqtSlot()
    def _on_about_to_quit(self) -> None:
        logger = logging.getLogger(__name__)
        logger.debug("quitting worker thread")
        self._worker_thread.quit()
        logger.debug("waiting on worker thread")
        self._worker_thread.wait()
        logger.debug("worker thread terminated")

    @QtCore.pyqtSlot(bool)
    def _browse_button_clicked(self) -> None:
        logger = logging.getLogger(__name__)
        dialog = QtWidgets.QFileDialog()

        cwd = pathlib.Path.cwd()
        current_selection_parent = pathlib.Path(self._file_textbox.text()).parent

        if current_selection_parent.exists():
            browse_directory = current_selection_parent
        else:
            browse_directory = cwd

        logger.debug("opening file dialog in %s", browse_directory)
        selected_file, _selected_filter = dialog.getOpenFileName(
            None,
            "Select report file",
            str(browse_directory),
            "JSON File (*.json);;Any File (*)",
        )
        if selected_file == "":
            # User closed the dialog before picking a file.
            logger.debug("user closed file dialog without selecting file")
            return
        logger.debug("user selected file %s", selected_file)

        display_path = pathlib.Path(selected_file)
        if display_path.is_relative_to(cwd):
            display_path = display_path.relative_to(cwd)

        self._file_textbox.setText(str(display_path))
        self.load_report_file()

    @QtCore.pyqtSlot(PerformerReportTree)
    def _update_summary(self, reports: PerformerReportTree) -> None:

        if not reports.signals:
            self._summary_tree.clear()
            return

        # Note: this retrieves the current value, which may not match the value
        # that was set when report loading started.
        report_file = self._file_textbox.text()
        report_path = pathlib.Path(report_file)

        try:
            report_size = os.path.getsize(report_path)
            if report_size > 1024 * 1024:
                report_size_disp = f"{round(report_size / (1024 * 1024), 1)} MiB"
            else:
                report_size_disp = f"{round(report_size / 1024, 1)} KiB"
        except OSError:
            report_size_disp = "N/A"

        start_time = min([r.time_start for r in reports.signals.values()])
        end_time = max([r.time_start for r in reports.signals.values()])
        start_timestamp = datetime.fromtimestamp(start_time, timezone.utc)
        end_timestamp = datetime.fromtimestamp(end_time, timezone.utc)

        activity_types = Counter(
            sig.activity_type.name for sig in reports.signals.values()
        )
        modalities = Counter(sig.modality.name for sig in reports.signals.values())
        modulations = Counter(sig.modulation.name for sig in reports.signals.values())
        protocols = Counter(sig.protocol.name for sig in reports.signals.values())
        signal_comms_meta = Counter(
            [SignalCommsSignature.from_signal(sig) for sig in reports.signals.values()]
        )

        summary_entries: list[Union[tuple[str, Any], tuple[str, Any, list]]] = [
            (
                "File",
                self._file_textbox.text(),
                [
                    ("Name", report_path.name),
                    ("Absolute path", report_path.resolve()),
                    ("Size", report_size_disp),
                ],
            ),
            (
                "Test time",
                util.format_hms(int(end_time - start_time)),
                [
                    ("Start (UTC)", f"{start_timestamp:%b %d %Y, %H:%M:%S %Z}"),
                    ("End (UTC)", f"{end_timestamp:%b %d %Y, %H:%M:%S %Z}"),
                    (
                        "Start (Local)",
                        f"{start_timestamp.astimezone():%b %d %Y, %H:%M:%S %Z}",
                    ),
                    (
                        "End (Local)",
                        f"{end_timestamp.astimezone():%b %d %Y, %H:%M:%S %Z}",
                    ),
                ],
            ),
            (
                "Reports",
                len(reports.sources) + len(reports.signals) + len(reports.energies),
                [
                    ("Sources", len(reports.sources)),
                    ("Signals", len(reports.signals)),
                    ("Energies", len(reports.energies)),
                ],
            ),
            (
                "Activity Types",
                len(activity_types),
                [
                    (name.replace("_", " "), str(count))
                    for name, count in activity_types.items()
                ],
            ),
            (
                "Protocols",
                len(protocols),
                [
                    (name.replace("_", " "), str(count))
                    for name, count in protocols.items()
                ],
            ),
            (
                "Modalities",
                len(modalities),
                [
                    (name.replace("_", " "), str(count))
                    for name, count in modalities.items()
                ],
            ),
            (
                "Modulations",
                len(modulations),
                [
                    (name.replace("_", " "), str(count))
                    for name, count in modulations.items()
                ],
            ),
            (
                "Comms Signature",
                len(signal_comms_meta),
                [
                    (signature.abbreviation, str(count))
                    for signature, count in signal_comms_meta.items()
                ],
            ),
        ]

        tree_items = []
        item_font = QtGui.QFont()

        item_font.setPixelSize(12)
        for key, value, *children in summary_entries:
            top_item = QtWidgets.QTreeWidgetItem([f"{key}:", str(value)])

            if children:
                for sub_key, sub_value in children[0]:
                    sub_item = QtWidgets.QTreeWidgetItem(
                        (f"{sub_key}:", str(sub_value))
                    )
                    sub_item.setFont(0, item_font)
                    sub_item.setFont(1, item_font)
                    top_item.addChild(sub_item)

            top_item.setFont(0, item_font)
            top_item.setFont(1, item_font)
            tree_items.append(top_item)

        self._summary_tree.clear()
        self._summary_tree.insertTopLevelItems(0, tree_items)
        self._summary_tree.expandAll()

        # Still needed despite using QtWidgets.QHeaderView.ResizeMode.ResizeToContents
        for col in range(self._summary_tree.columnCount()):
            self._summary_tree.resizeColumnToContents(col)

    @QtCore.pyqtSlot(int)
    def _on_progress(self, current: int) -> None:
        self._progress_dialog.setValue(current)

    @QtCore.pyqtSlot(int, int)
    def _on_range(self, minimum: int, maximum: int) -> None:
        self._progress_dialog.setRange(minimum, maximum)

    @QtCore.pyqtSlot(str)
    @QtCore.pyqtSlot(str, str)
    def _on_status(self, short: str, long: Optional[str] = None) -> None:
        logger = logging.getLogger(__name__)
        status = f"<b>{short}...</b>"
        if long is not None:
            status += f"<br>{long}"

        # logger.debug("updating status to %s", status)
        self._progress_dialog.setLabelText(status)

    @QtCore.pyqtSlot(PerformerReportTree)
    def _on_ready(self, new_reports: PerformerReportTree) -> None:
        logger = logging.getLogger(__name__)
        self._close_dialog()

        # report_type_summary = ", ".join(
        #     f"{report_type}: {count}"
        #     for report_type, count in Counter(
        #         r.report_type for r in new_reports
        #     ).items()
        # )
        # logger.debug("successfully loaded reports: %s", report_type_summary)
        self.reports_changed.emit(new_reports)

    @QtCore.pyqtSlot(Exception)
    def _on_error(self, exception: Exception) -> None:
        logger = logging.getLogger(__name__)
        self._close_dialog()

        logger.warning("failed to load reports", exc_info=exception)
        error_dialog = QtWidgets.QMessageBox()
        error_dialog.setWindowTitle("Error Loading Reports")
        error_dialog.setText(f"Unable to load report file: {str(exception)}")
        error_dialog.exec()

    @QtCore.pyqtSlot()
    def _on_cancel(self) -> None:
        # Note: the cancel slot needs to be in this (the GUI) thread so that the
        # cancel flag can be set while the worker thread in running.
        self._loader_worker.cancel()

    def _close_dialog(self) -> None:
        self._progress_dialog.close()


class _RelativePathCompleter(QtWidgets.QCompleter):

    _base_path: pathlib.Path

    def __init__(
        self, *args: Any, base_path: Optional[pathlib.Path] = None, **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)

        if base_path is None:
            self._base_path = pathlib.Path.cwd().resolve()
        else:
            self._base_path = base_path

        model = QtGui.QFileSystemModel(self)
        model.setRootPath(str(self._base_path.parent))
        self.setModel(model)
        self.setCompletionMode(QtWidgets.QCompleter.CompletionMode.PopupCompletion)
        self.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def splitPath(self, path: str) -> list[str]:

        resolved_path = pathlib.Path(path).resolve()
        parts = super().splitPath(str(resolved_path))

        if path.endswith(os.sep) or path.endswith(os.sep + ".."):
            parts.append("")

        return parts
