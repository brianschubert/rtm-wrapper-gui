"""
Main window.
"""
import logging
from typing import Any, Callable, Final, Iterable, Iterator

from matplotlib import ticker
from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon

from performer_merger.report import (
    AnyReport,
    EnergyReport,
    SignalReport,
    SourceReport,
)
from report_viz.gui.plot import (
    BySignalKeyReportPatchStylizer,
    BySourceStylizer,
    DefaultReportPatchStylizer,
    ReportPatchStylizer,
    _hbox_labelled_widget,
)

from .. import util
from ..report import PerformerReportTree, SignalCommsSignature
from .plot import ReportFigure, ReportFigureConfiguration
from .report_chooser import ReportFileChooser
from .resources import ICON, LOGO_16

_REPORT_STYLIZERS: Final[dict[str, ReportPatchStylizer]] = {
    "Default": DefaultReportPatchStylizer(),
    "By Activity": BySignalKeyReportPatchStylizer(
        key=lambda signal: signal.activity_type.name
    ),
    "By Modality": BySignalKeyReportPatchStylizer(
        key=lambda signal: signal.modality.name
    ),
    "By Modulation": BySignalKeyReportPatchStylizer(
        key=lambda signal: signal.modulation.name
    ),
    "By Protocol": BySignalKeyReportPatchStylizer(
        key=lambda signal: signal.protocol.name
    ),
    "By Comms Signature": BySignalKeyReportPatchStylizer(
        key=lambda signal: SignalCommsSignature.from_signal(signal).abbreviation
    ),
    "By Source": BySourceStylizer(),
    "By Instance Prefix": BySignalKeyReportPatchStylizer(
        key=lambda signal: signal.instance_name.split("_")[0][2:]
    ),
}

_TIME_TICK_FORMATTERS: Final[dict[str, Callable[[float], ticker.Formatter]]] = {
    "Relative HMS": lambda epoch: ticker.FuncFormatter(
        lambda x, _pos: util.format_hms(x - epoch, False, 0)
    ),
    "Relative HMS.sss": lambda epoch: ticker.FuncFormatter(
        lambda x, _pos: util.format_hms(x - epoch, False, 3)
    ),
    "Relative Seconds": lambda epoch: ticker.FuncFormatter(
        lambda x, _pos: f"{x - epoch:.3f}"
    ),
    "Abs Unix Timestamp": lambda _epoch: ticker.FuncFormatter(lambda x, _pos: x),
}


class MainWindow(QtWidgets.QMainWindow):

    _central_widget: QtWidgets.QWidget

    _report_chooser_a: ReportFileChooser

    _report_choose_b: ReportFileChooser

    _reports_a: PerformerReportTree

    _reports_b: PerformerReportTree

    _report_b_time_offset: QtWidgets.QLineEdit

    _report_figure: ReportFigure

    _report_figure_config: ReportFigureConfiguration

    # _active_reports: list[AnyReport]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._init_window()
        self._init_central_widget()
        self._init_status_bar()
        self._init_signals()

        self._reports_a = PerformerReportTree([])
        self._reports_b = PerformerReportTree([])

    def _init_window(self) -> None:
        self.setWindowTitle("SIGINT Report Viz")
        self.setWindowIcon(QIcon(str(ICON)))

    def _init_central_widget(self) -> None:
        splitter = QtWidgets.QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)

        # Main widget 1 - report chooser.
        chooser_layout = QtWidgets.QVBoxLayout()
        chooser_layout.setContentsMargins(0, 0, 10, 0)
        chooser_frame = QtWidgets.QWidget()
        # chooser_frame = QtWidgets.QFrame()
        # chooser_frame.setFrameShape(QtWidgets.QFrame.Shape.Panel)
        # chooser_frame.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
        # chooser_frame.setSizePolicy(
        #     QtWidgets.QSizePolicy.Policy.Fixed,
        #     QtWidgets.QSizePolicy.Policy.Expanding,
        # )
        chooser_frame.setLayout(chooser_layout)
        self._report_chooser_a = ReportFileChooser()
        chooser_layout.addWidget(self._report_chooser_a)
        self._report_chooser_b = ReportFileChooser()
        chooser_layout.addWidget(self._report_chooser_b)
        self._report_b_time_offset = QtWidgets.QLineEdit()
        self._report_b_time_offset.setValidator(QtGui.QDoubleValidator())
        self._report_b_time_offset.setText("0")
        chooser_layout.addLayout(
            _hbox_labelled_widget("Time offset:", self._report_b_time_offset)
        )

        # Main widget 2 - report plot.
        self._report_figure = ReportFigure()

        # Main widget 3 - report plot config.
        self._report_figure_config = ReportFigureConfiguration(self._report_figure)
        self._report_figure_config.set_color_by_stylizers(_REPORT_STYLIZERS)
        self._report_figure_config.set_time_tick_options(_TIME_TICK_FORMATTERS)
        self._report_figure_config.setMaximumWidth(170)

        # Add widgets to top splitter.
        splitter.addWidget(chooser_frame)
        splitter.addWidget(self._report_figure)
        splitter.addWidget(self._report_figure_config)
        # Set initial sizes of splitter sections.
        # https://doc.qt.io/qt-6/qsplitter.html#setSizes
        # Note: values smaller than the size hints of the sections will be replaced
        # by the sections size hint.
        # Note: extra space is distributed among sections according to the respective
        # weight of the sizes.
        splitter.setSizes([200, 450, 0])

        # Create top-level layout.
        top_layout = QtWidgets.QHBoxLayout()
        top_layout.addWidget(splitter)

        # Set top-level layout to central widget.
        self._central_widget = QtWidgets.QWidget()
        # self._central_widget.setStyleSheet("background-color: white;")
        self._central_widget.setStyleSheet(
            """
            QSplitter::handle {
                background: #AAA;
            }
            QSplitter::handle:hover {
                background: #999;
            }
            """
        )
        self._central_widget.setLayout(top_layout)
        self.setCentralWidget(self._central_widget)

    def _init_status_bar(self) -> None:
        logo_label = QtWidgets.QLabel()
        logo_label.setPixmap(QtGui.QPixmap(str(LOGO_16)).scaledToHeight(16))
        logo_label.setStyleSheet("QLabel { margin: 0px 0px 0px 10px; }")
        self.statusBar().addPermanentWidget(logo_label)

        status_text = QtWidgets.QLabel()
        status_text.setText(
            "Copyright TODO"
        )
        status_text.setStyleSheet("QLabel { color: #444; font-weight: bold; }")
        status_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.statusBar().addPermanentWidget(status_text, stretch=1)
        self.statusBar().setStatusTip("test")

        self.statusBar().setStyleSheet("QStatusBar { margin: 0px; background: #ddd; }")

    def _init_signals(self) -> None:
        self._report_chooser_a.reports_changed.connect(self._on_reports_loaded_a)
        self._report_chooser_b.reports_changed.connect(self._on_reports_loaded_b)
        self._report_b_time_offset.editingFinished.connect(
            self._report_chooser_b.load_report_file
        )

    @QtCore.pyqtSlot(PerformerReportTree)
    def _on_reports_loaded_a(self, reports: PerformerReportTree) -> None:
        reports = PerformerReportTree(
            _prefix_reports(reports.all_reports.values(), "a/")
        )
        reports.condense_sources("a")

        self._reports_a = reports
        self._on_reports_loaded()

    @QtCore.pyqtSlot(PerformerReportTree)
    def _on_reports_loaded_b(self, reports: PerformerReportTree) -> None:

        reports = PerformerReportTree(
            _prefix_reports(reports.all_reports.values(), "b/")
        )
        reports.condense_sources("b")

        time_offset = float(self._report_b_time_offset.text())
        if self._reports_a.signals:
            epoch_a = min(r.time_start for r in self._reports_a.signals.values())
            epoch_b = min(r.time_start for r in reports.signals.values())
            time_offset += epoch_a - epoch_b

        for r in reports.all_reports.values():
            if isinstance(r, SignalReport) or isinstance(r, EnergyReport):
                r.time_start += time_offset
                r.time_stop += time_offset

            if isinstance(r, SignalReport):
                r.reference_time += time_offset

        self._reports_b = reports
        self._on_reports_loaded()

    @QtCore.pyqtSlot(PerformerReportTree)
    def _on_reports_loaded(self) -> None:
        logger = logging.getLogger(__name__)

        logger.debug("creating merged report")
        total_reports = PerformerReportTree([])
        total_reports.extend(self._reports_a)
        total_reports.extend(self._reports_b)

        self._report_figure.set_reports(total_reports)
        self._report_figure.scale_to_reports()

        # TODO replace with handling reports_changed signal?
        self._report_figure_config._on_time_tick_change()


def _prefix_reports(reports: Iterable[AnyReport], prefix: str) -> Iterator[AnyReport]:

    for report in reports:
        report.instance_name = f"{prefix}{report.instance_name}"

        if isinstance(report, SourceReport):
            report.signal_set = [f"{prefix}{name}" for name in report.signal_set]
        if isinstance(report, SignalReport):
            report.energy_set = [f"{prefix}{name}" for name in report.energy_set]
        yield report
