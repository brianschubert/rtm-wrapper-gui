"""
References
 - https://matplotlib.org/stable/gallery/user_interfaces/embedding_in_qt_sgskip.html
 - https://stackoverflow.com/questions/31490436/matplotlib-finding-out-xlim-and-ylim-after-zoom

Note: PyQt6.QtCore should be imported somewhere before this module is imported
to ensure that matplotlib picks the correct binding.
"""
from __future__ import annotations

import abc
import collections
import itertools
import logging
import pprint
import random
from typing import TYPE_CHECKING, Any, Callable, Final, Iterator, Literal, Optional

import matplotlib as mpl
from matplotlib import colors, ticker
from matplotlib.backend_bases import PickEvent
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from PIL import Image
from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt
from typing_extensions import TypeAlias

from performer_merger.report import EnergyReport, SignalReport
from report_viz import util

from ..report import PerformerReportTree
from .resources import LOGO

if TYPE_CHECKING:
    from matplotlib.artist import Artist
    from matplotlib.axes import Axes


class ReportFigure(QtWidgets.QWidget):

    canvas: FigureCanvasQTAgg

    axes: Axes

    toolbar: NavigationToolbar2QT

    _patch_stylizer: ReportPatchStylizer

    _reports: PerformerReportTree

    _artists: list[Artist]

    _rendered_xlim: util.Interval

    _rendered_ylim: util.Interval

    _max_render_energies: int

    _show_labels: bool

    _legend_loc: Literal[
        "upper left",
        "upper right",
        "lower left",
        "lower right",
        "upper center",
        "lower center",
        "center left",
        "center right",
    ]

    needs_redraw = QtCore.pyqtSignal()

    def __init__(
        self, parent: Optional[QtWidgets.QWidget] = None, *args, **kwargs
    ) -> None:
        super().__init__(parent, *args, **kwargs)

        layout = QtWidgets.QVBoxLayout()
        layout.setContentsMargins(10, 0, 10, 0)

        self.canvas = FigureCanvasQTAgg(Figure(figsize=(5, 3)))
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas)

        self.setLayout(layout)

        self.axes = self.canvas.figure.subplots()

        self._reports = PerformerReportTree([])
        self._artists = []
        self._rendered_xlim = util.Interval.null()
        self._rendered_ylim = util.Interval.null()

        self._patch_stylizer = BySignalKeyReportPatchStylizer(
            key=lambda signal: signal.modality.name
        )
        self._max_render_energies = 4000
        self._show_labels = False
        self._legend_loc = "upper right"

        self.canvas.mpl_connect("pick_event", self._mpl_on_pick)
        # Only listen to changes to one axis' limits to avoid have to handle multiple
        # events for a single change.
        # We choose to listen to changes in the ylims since external code that changes
        # both axes tends to set xlims first. E.g., pressing home in the nav toolbar
        # changes the xlims and then the ylims.
        self.axes.callbacks.connect("ylim_changed", self._mpl_on_limit_change)
        self.needs_redraw.connect(self._draw)

    def set_reports(self, reports: PerformerReportTree) -> None:
        # Remove currently rendered reports.
        self.clear_axes()

        self._reports = reports
        self._patch_stylizer.fit_reports(self._reports)

        # Nothing rendered.
        self._rendered_xlim = util.Interval.null()
        self._rendered_ylim = util.Interval.null()

        # Reset the nav stack.
        self.toolbar.update()

    def set_stylizer(self, stylizer: ReportPatchStylizer) -> None:
        self._patch_stylizer = stylizer
        self._patch_stylizer.fit_reports(self._reports)

    def scale_to_reports(self) -> None:
        signals = self._reports.signals
        if not signals:
            self.needs_redraw.emit()
            return
        time_start = min(r.time_start for r in self._reports.energies.values())
        time_stop = max(r.time_stop for r in self._reports.energies.values())
        # NOTE: xlim MUST be set first, since we want bot axes limits to be updated
        # when the ylim_changed event is emitted.
        self.axes.set_xlim(0, 6000)
        self.axes.set_ylim(time_start, time_stop)

    def resizeEvent(self, *args: Any) -> None:
        super().resizeEvent(*args)
        self.canvas.figure.tight_layout()

    def show_splash(self) -> None:
        self.clear_axes()
        self.axes.axis("off")

        artist = self.axes.imshow(Image.open(str(LOGO)))
        self._artists = [artist]
        self.canvas.figure.tight_layout()

    def clear_axes(self) -> None:
        for r in self._artists:
            r.remove()
        self._artists.clear()

    def _mpl_on_limit_change(self, ax: Axes) -> None:
        logger = logging.getLogger(__name__)
        logger.debug("resize xlim=%r ylim=%r", ax.get_xlim(), ax.get_ylim())

        new_xlim = util.Interval(*self.axes.get_xlim())
        new_ylim = util.Interval(*self.axes.get_ylim())

        # Facter by which to over-render. How much larger the render limits will be
        # set compared to the actual axis limits. This is to allow the user to pan
        # without needing to trigger a re-draw.
        render_padding_factor = 1.5

        # Trigger a re-draw if, after panning, an axis limit falls without this distance
        # of a render limit, as a percentage of the render limit's length.
        # E.g., if a render limit is (0,1) and this value is 0.1, then a re-draw will
        # be trigger if the axis limits dips outside (0.1, 0.9).
        redraw_padding = 0.05

        # Trigger if the factor by which a render limit's length exceeds the current
        # axis limit's length exceeds this value.
        # After a re-draw, the expected scale is exactly render_padding_factor.
        # This is how a re-draw is trigger when the user zooms-in.
        redraw_scale = render_padding_factor + 0.1

        if (
            # Check whether current limits are close to or fall outside
            # the rendered limits
            not self._rendered_xlim.dilate(1 - redraw_padding).contains(new_xlim)
            or not self._rendered_ylim.dilate(1 - redraw_padding).contains(new_ylim)
            # Check whether current limits are smaller than the rendered limits.
            or (self._rendered_xlim.length / new_xlim.length) > redraw_scale
            or (self._rendered_ylim.length / new_ylim.length) > redraw_scale
        ):
            # There's a significant change in axes limits relative to the current
            # render limits. Set new render limits and re-draw.
            self._rendered_xlim = new_xlim.dilate(render_padding_factor)
            self._rendered_ylim = new_ylim.dilate(render_padding_factor)
            self.needs_redraw.emit()

    def _mpl_on_pick(self, event: PickEvent) -> None:
        logger = logging.getLogger(__name__)
        label = event.artist.get_label()
        logger.debug("pick %r", label)

        try:
            picked_report = self._reports.all_reports[label]
        except KeyError:
            logger.error("picked non-existent report %s", label)
            return

        display_dict = picked_report.as_dict()
        for key, value in display_dict.items():
            if "_set" in key:
                display_dict[key] = f"&lt;{len(value)} reports&gt;"

        details_dialog = QtWidgets.QMessageBox(self)
        details_dialog.setWindowTitle(f"Details: {label}")
        details_dialog.setText(
            f"<pre>{pprint.pformat(display_dict, sort_dicts=False)}</pre>"
        )
        details_dialog.show()

    def refresh_canvas(self) -> None:
        """
        Trigger an immediate re-draw of the canvas.
        """
        logger = logging.getLogger(__name__)
        self.canvas.figure.tight_layout()
        self.canvas.draw_idle()
        # self.canvas.flush_events()
        logger.debug("refreshed canvas")

    def _limit_signals(self) -> list[SignalReport]:
        # Note: we sort the limits in case we switch to an inverted axis at some point.
        freq_interval = util.Interval(*sorted(self._rendered_xlim))
        time_interval = util.Interval(*sorted(self._rendered_ylim))

        return [
            r
            for r in self._reports.signals.values()
            if util.Interval(r.freq_lo, r.freq_hi).overlaps(freq_interval)
            and util.Interval(r.time_start, r.time_stop).overlaps(time_interval)
        ]

    def _draw(self) -> None:
        logger = logging.getLogger(__name__)

        if not self._reports.signals:
            logger.debug("reports not yet set")
            self.clear_axes()
            self.refresh_canvas()
            return

        signals = self._limit_signals()

        total_render_energies = sum(len(sig.energy_set) for sig in signals)

        logger.debug(
            "render limits contains %d signals and %d energies",
            len(signals),
            total_render_energies,
        )

        if total_render_energies < self._max_render_energies:
            energies = (
                self._reports.energies[name]
                for sig in signals
                for name in sig.energy_set
            )
        else:
            energies = []

        # self.axes.clear()

        self.clear_axes()
        self.axes.axis("on")
        # self.axes.set_xlim(
        #     min(s.freq_lo for s in signals),
        #     max(s.freq_hi for s in signals),
        # )
        # self.axes.set_xlim(0, 6000)
        # self.axes.set_ylim(
        #     0,
        #     max(s.time_stop for s in signals) - epoch,
        # )
        self.axes.set_xlabel("Frequency (MHz)")
        self.axes.set_ylabel("Time (s)")
        # self.axes.yaxis.set_major_formatter(
        #     ticker.FuncFormatter(lambda x, _pos: util.format_hms(x - epoch, False, 2))
        # )
        # self.axes.grid(True)

        sig_rects = [
            Rectangle(
                (sig.freq_lo, sig.time_start),
                sig.freq_hi - sig.freq_lo,
                sig.time_stop - sig.time_start,
                label=sig.instance_name,
                picker=2,
            )
            for sig in signals
        ]
        for r in sig_rects:
            r.set(
                **self._patch_stylizer.signal_style(
                    self._reports.signals[r.get_label()]
                )
            )

        energy_rects = [
            Rectangle(
                (energy.freq_lo, energy.time_start),
                energy.freq_hi - energy.freq_lo,
                energy.time_stop - energy.time_start,
                label=energy.instance_name,
                picker=2,
            )
            for energy in energies
        ]
        for r in energy_rects:
            r.set(
                **self._patch_stylizer.energy_style(
                    self._reports.energies[r.get_label()]
                )
            )

        text_artists = []
        references_artists = []
        label_xlim = util.Interval(*self.axes.get_xlim())
        label_ylim = util.Interval(*self.axes.get_ylim())
        for sig, rect in zip(signals, sig_rects):
            (line,) = self.axes.plot(
                (sig.reference_freq, (sig.freq_hi + sig.freq_lo) / 2),
                (
                    sig.reference_time,
                    (sig.time_start + sig.time_stop) / 2,
                ),
                linewidth=0.2,
                color=rect.get_edgecolor(),
            )

            try:
                energy_style = self._patch_stylizer.energy_style(
                    self._reports.energies[sig.energy_set[0]]
                )
            except IndexError:
                # Report has no energies - use signal style as backup
                energy_style = self._patch_stylizer.signal_style(sig)

            ref_color = energy_style["edgecolor"]
            if ref_color == "none":
                ref_color = energy_style["facecolor"]

            (ref_mark,) = self.axes.plot(
                sig.reference_freq,
                sig.reference_time,
                marker="v",
                markersize=3,
                color=ref_color,
            )
            center_freq = (sig.freq_hi + sig.freq_lo) / 2
            center_time = (sig.time_start + sig.time_stop) / 2
            (center_mark,) = self.axes.plot(
                center_freq,
                center_time,
                marker="o",
                markersize=3,
                color=rect.get_edgecolor(),
            )
            references_artists.extend((line, ref_mark, center_mark))

            if (
                self._show_labels
                and center_freq in label_xlim
                and center_time in label_ylim
            ):
                text_artists.append(
                    self.axes.text(
                        center_freq + 0.01 * label_xlim.length,
                        center_time,
                        f"{sig.instance_name} ({len(sig.energy_set)})",
                        horizontalalignment="left",
                        verticalalignment="center",
                        fontsize=6,
                    )
                )

        logger.debug(
            "plotting %d signals and %d energies", len(sig_rects), len(energy_rects)
        )

        self._artists = sig_rects + energy_rects + references_artists + text_artists

        for r in itertools.chain(sig_rects, energy_rects):
            self.axes.add_patch(r)

        self._draw_legend()
        # energy_rects = [
        #     Rectangle(
        #         (e.freq_lo, e.time_start - epoch),
        #         e.freq_hi - e.freq_lo,
        #         e.time_stop - e.time_start,
        #         facecolor="red",
        #         edgecolor="purple",
        #     )
        #     for e in energies
        # ]
        # for r in energy_rects:
        #     self.axes.add_patch(r)

        self.axes.set_aspect("auto")
        # self.axes.autoscale()
        self.refresh_canvas()

    def _draw_legend(
        self,
    ) -> None:

        handles = self._patch_stylizer.make_legend()

        signature_counters = collections.Counter(
            self._patch_stylizer._signal_signature(sig) for sig in self._limit_signals()
        )

        for handle in handles:
            for signature, count in signature_counters.items():
                label = handle.get_label()
                if signature in label:
                    handle.set_label(f"{label} ({count})")

        self.axes.legend(handles=handles, loc=self._legend_loc, fontsize=9)


class ReportFigureConfiguration(QtWidgets.QWidget):

    _report_figure: ReportFigure

    _max_energies_linedit: QtWidgets.QLineEdit

    _color_by_dropdown: QtWidgets.QComboBox()

    _time_tick_dropdown: QtWidgets.QComboBox()

    _freq_min_lineedit: QtWidgets.QLineEdit

    _freq_max_lineedit: QtWidgets.QLineEdit

    _time_min_lineedit: QtWidgets.QLineEdit

    _time_max_lineedit: QtWidgets.QLineEdit

    _show_labels: QtWidgets.QCheckBox

    _legend_loc_dropdown: QtWidgets.QComboBox

    def __init__(self, report_figure: ReportFigure, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._report_figure = report_figure
        self._init_widgets()
        self._init_signals()
        self._populate_from_figure()

    def _init_widgets(self) -> None:
        layout = QtWidgets.QVBoxLayout()

        self._max_energies_linedit = QtWidgets.QLineEdit()
        validator = QtGui.QIntValidator()
        validator.setRange(0, 999_999)
        self._max_energies_linedit.setValidator(validator)
        self._max_energies_linedit.setPlaceholderText("integer")
        self._max_energies_linedit.setMinimumWidth(40)
        layout.addLayout(
            _hbox_labelled_widget("Max energies: ", self._max_energies_linedit)
        )

        self._color_by_dropdown = QtWidgets.QComboBox()
        self.set_color_by_stylizers(
            {
                "Default": DefaultReportPatchStylizer(),
            }
        )
        layout.addLayout(_hbox_labelled_widget("Color: ", self._color_by_dropdown))

        self._time_tick_dropdown = QtWidgets.QComboBox()
        self.set_time_tick_options(
            {
                "Abs Unix Timestamp": lambda _epoch: ticker.FuncFormatter(
                    lambda x, _pos: x
                ),
            },
        )
        layout.addLayout(
            _hbox_labelled_widget("Time Ticks: ", self._time_tick_dropdown)
        )

        float_validator = QtGui.QDoubleValidator()

        self._freq_min_lineedit = QtWidgets.QLineEdit()
        self._freq_min_lineedit.setValidator(float_validator)
        temp_layout = _hbox_labelled_widget("Freq min: ", self._freq_min_lineedit)
        temp_layout.addWidget(QtWidgets.QLabel("MHz"))
        layout.addLayout(temp_layout)

        self._freq_max_lineedit = QtWidgets.QLineEdit()
        self._freq_max_lineedit.setValidator(float_validator)
        temp_layout = _hbox_labelled_widget("Freq max: ", self._freq_max_lineedit)
        temp_layout.addWidget(QtWidgets.QLabel("MHz"))
        layout.addLayout(temp_layout)

        self._time_min_lineedit = QtWidgets.QLineEdit()
        self._time_min_lineedit.setValidator(float_validator)
        temp_layout = _hbox_labelled_widget("Time min: ", self._time_min_lineedit)
        temp_layout.addWidget(QtWidgets.QLabel("s"))
        layout.addLayout(temp_layout)

        self._time_max_lineedit = QtWidgets.QLineEdit()
        self._time_max_lineedit.setValidator(float_validator)
        temp_layout = _hbox_labelled_widget("Time max: ", self._time_max_lineedit)
        temp_layout.addWidget(QtWidgets.QLabel("s"))
        layout.addLayout(temp_layout)

        self._show_labels = QtWidgets.QCheckBox()

        layout.addLayout(_hbox_labelled_widget("Show labels: ", self._show_labels))

        self._legend_loc_dropdown = QtWidgets.QComboBox()
        self._legend_loc_dropdown.addItems(
            [
                "upper right",
                "center right",
                "lower right",
                "lower center",
                "lower left",
                "center left",
                "upper left",
                "upper center",
            ]
        )
        layout.addLayout(_hbox_labelled_widget("Legend: ", self._legend_loc_dropdown))

        layout.addStretch()

        self.setLayout(layout)

    def _init_signals(self) -> None:
        self._max_energies_linedit.editingFinished.connect(
            self._on_max_energies_int_finished
        )
        self._color_by_dropdown.currentIndexChanged.connect(self._on_stylizer_change)
        self._time_tick_dropdown.currentIndexChanged.connect(self._on_time_tick_change)

        for lineedit in (
            self._freq_min_lineedit,
            self._freq_max_lineedit,
            self._time_min_lineedit,
            self._time_max_lineedit,
        ):
            lineedit.editingFinished.connect(self._on_axes_limits_changed)

        self._report_figure.axes.callbacks.connect(
            "xlim_changed", self._mpl_on_xlim_changed
        )
        self._report_figure.axes.callbacks.connect(
            "ylim_changed", self._mpl_on_ylim_changed
        )

        self._show_labels.stateChanged[int].connect(self._on_show_labels_changed)

        self._legend_loc_dropdown.currentIndexChanged.connect(
            self._on_legend_loc_changed
        )

    def set_color_by_stylizers(
        self, stylizers: dict[str, lambda: ReportPatchStylizer]
    ) -> None:
        self._color_by_dropdown.clear()
        for text, obj in stylizers.items():
            self._color_by_dropdown.addItem(text, obj)

    def set_time_tick_options(
        self, tickers: dict[str, Callable[[float], ticker.Formatter]]
    ) -> None:
        self._time_tick_dropdown.clear()
        for text, obj in tickers.items():
            self._time_tick_dropdown.addItem(text, obj)

    def _populate_from_figure(self) -> None:
        self._max_energies_linedit.setText(
            str(self._report_figure._max_render_energies)
        )

    def _on_max_energies_int_finished(self) -> None:
        max_energies = int(self._max_energies_linedit.text())

        if max_energies >= 5_000:
            reply = QtWidgets.QMessageBox.question(
                self,
                "Confirm Max Energies",
                f"Rendering a large number of energies can cause significant "
                f"slowdown. Proceed with setting the limit to {max_energies}?",
                QtWidgets.QMessageBox.StandardButton.Yes
                | QtWidgets.QMessageBox.StandardButton.No,
            )
            if reply != QtWidgets.QMessageBox.StandardButton.Yes:
                # Reset input box to current value.
                self._max_energies_linedit.setText(
                    str(self._report_figure._max_render_energies)
                )
                return

        self._report_figure._max_render_energies = int(
            self._max_energies_linedit.text()
        )
        self._report_figure.needs_redraw.emit()

    def _on_stylizer_change(self) -> None:
        if self._color_by_dropdown.currentData() is None:
            return
        self._report_figure.set_stylizer(self._color_by_dropdown.currentData())
        self._report_figure.needs_redraw.emit()

    def _on_time_tick_change(self) -> None:
        # TODO is this check still needed?
        if self._time_tick_dropdown.currentData() is None:
            return
        signals = self._report_figure._reports.signals
        if not signals:
            return
        epoch = min(r.time_start for r in signals.values())
        time_ticker_factory = self._time_tick_dropdown.currentData()
        ticker = time_ticker_factory(epoch)
        self._report_figure.axes.yaxis.set_major_formatter(ticker)
        # No need to re-draw report boxes. Just need mpl to re-draw the axes.
        self._report_figure.refresh_canvas()

    def _mpl_on_xlim_changed(self, ax: Axes) -> None:
        freq_min, freq_max = ax.get_xlim()
        self._freq_min_lineedit.setText(f"{freq_min:.2f}")
        self._freq_max_lineedit.setText(f"{freq_max:.2f}")

    def _mpl_on_ylim_changed(self, ax: Axes) -> None:
        time_min, time_max = ax.get_ylim()
        signals = self._report_figure._reports.signals

        if signals:
            epoch = min(r.time_start for r in signals.values())
            self._time_min_lineedit.setText(f"{time_min - epoch:.2f}")
            self._time_max_lineedit.setText(f"{time_max - epoch:.2f}")

    def _on_axes_limits_changed(self) -> None:
        freq_min = float(self._freq_min_lineedit.text())
        freq_max = float(self._freq_max_lineedit.text())
        time_min = float(self._time_min_lineedit.text())
        time_max = float(self._time_max_lineedit.text())

        signals = self._report_figure._reports.signals
        # if not signals:
        #     return
        epoch = min(r.time_start for r in signals.values())

        # Note: xlim should be set first, since a re-draw event is
        # triggered on ylim change.
        self._report_figure.axes.set_xlim(freq_min, freq_max)
        self._report_figure.axes.set_ylim(time_min + epoch, time_max + epoch)

    def _on_show_labels_changed(self, state: int) -> None:
        show_labels = Qt.CheckState(state) == Qt.CheckState.Checked

        self._report_figure._show_labels = show_labels
        self._report_figure.needs_redraw.emit()

    def _on_legend_loc_changed(self) -> None:
        self._report_figure._legend_loc = self._legend_loc_dropdown.currentText()
        self._report_figure._draw_legend()
        self._report_figure.refresh_canvas()


def _hbox_labelled_widget(label: str, widget: QtWidgets.QWidget) -> QtWidgets.QLayout:
    layout = QtWidgets.QHBoxLayout()
    layout.addWidget(QtWidgets.QLabel(label))
    layout.addWidget(widget)
    return layout


_SignatureStr: TypeAlias = str
_PatchKey: TypeAlias = Literal["facecolor", "edgecolor", "linestyle", "linewidth"]
_PatchKwarg: TypeAlias = dict[_PatchKey, Any]


class ReportPatchStylizer(abc.ABC):

    _signal_styles: dict[_SignatureStr, _PatchKwarg]
    _energy_styles: dict[_SignatureStr, _PatchKwarg]
    _reports: PerformerReportTree

    def __init__(self) -> None:
        self._signal_styles = {}
        self._energy_styles = {}

    @abc.abstractmethod
    def fit_reports(self, reports: PerformerReportTree) -> None:
        self._reports = reports

    @abc.abstractmethod
    def _signal_signature(self, signal: SignalReport) -> _SignatureStr:
        ...

    @abc.abstractmethod
    def _energy_signature(self, enegy: EnergyReport) -> _SignatureStr:
        ...

    def make_legend(self) -> list[Artist]:
        signal_handles = [
            Rectangle((0, 0), 0, 0, label=signature, **style)
            for signature, style in self._signal_styles.items()
        ]
        energy_handles = [
            Rectangle((0, 0), 0, 0, label=signature, **style)
            for signature, style in self._energy_styles.items()
        ]
        return signal_handles + energy_handles

    def signal_style(self, signal: SignalReport) -> dict[_PatchKey, Any]:
        signature = self._signal_signature(signal)
        try:
            return self._signal_styles[signature]
        except KeyError as ex:
            raise RuntimeError(
                f"no style known for signal signature {signature}"
            ) from ex

    def energy_style(self, energy: EnergyReport) -> dict[_PatchKey, Any]:
        signature = self._energy_signature(energy)
        try:
            return self._energy_styles[signature]
        except KeyError as ex:
            raise RuntimeError(
                f"no style known for energy signature {signature}"
            ) from ex


class DefaultReportPatchStylizer(ReportPatchStylizer):

    _SIGNAL_SIGNATURE: Final = "Signal"

    _ENERGY_SIGNATURE: Final = "Energy"

    def fit_reports(self, reports: PerformerReportTree) -> None:
        super().fit_reports(reports)
        signal_color, energy_color = itertools.islice(_color_gen(), 2)
        self._signal_styles = {
            self._SIGNAL_SIGNATURE: {
                "facecolor": "none",
                "edgecolor": colors.to_rgba(signal_color, 0.5),
                "linestyle": "dashed",
                "linewidth": 1,
            }
        }
        self._energy_styles = {
            self._ENERGY_SIGNATURE: {
                "facecolor": colors.to_rgba(energy_color, 0.2),
                "edgecolor": colors.to_rgba(energy_color, 0.5),
                "linestyle": "solid",
                "linewidth": 1,
            }
        }

    def _signal_signature(self, signal: SignalReport) -> _SignatureStr:
        return self._SIGNAL_SIGNATURE

    def _energy_signature(self, enegy: EnergyReport) -> _SignatureStr:
        return self._ENERGY_SIGNATURE


class BySignalKeyReportPatchStylizer(ReportPatchStylizer):

    _key_function: Callable[[SignalReport], _SignatureStr]

    def __init__(self, key: Callable[[SignalReport], _SignatureStr]) -> None:
        super().__init__()
        self._key_function = key

    def fit_reports(self, reports: PerformerReportTree) -> None:
        logger = logging.getLogger(__name__)

        super().fit_reports(reports)

        signal_signatures = {
            self._signal_signature(sig) for sig in reports.signals.values()
        }
        signal_signatures = sorted(signal_signatures)
        self._signal_styles = {
            signature: {
                "facecolor": "none",
                "edgecolor": colors.to_rgba(color, 0.5),
                "linestyle": "dashed",
                "linewidth": 1,
            }
            for signature, color in zip(signal_signatures, _color_gen())
        }
        self._energy_styles = {
            signature: {
                "facecolor": colors.to_rgba(_darken(style["edgecolor"][:3]), 0.5),
                "edgecolor": "none",
                "linestyle": "solid",
                "linewidth": 1,
            }
            for signature, style in self._signal_styles.items()
        }
        logger.debug(
            "fitted styles signal=%r energy=%r",
            self._signal_styles,
            self._energy_styles,
        )

    def make_legend(self) -> list[Artist]:
        fixed_handles = [
            Rectangle(
                (0, 0),
                0,
                0,
                label=f"Signal",
                linestyle="dashed",
                linewidth=2,
                facecolor="none",
                edgecolor=colors.to_rgba("gray", 0.5),
            ),
            Rectangle(
                (0, 0),
                0,
                0,
                label=f"Energy",
                linestyle="solid",
                linewidth=2,
                facecolor=colors.to_rgba("gray", 0.2),
                edgecolor=colors.to_rgba("gray", 0.5),
            ),
        ]
        key_handles = [
            Line2D(
                [0],
                [0],
                label=signature,
                linestyle="solid",
                linewidth=2,
                color=colors.to_rgba(style["edgecolor"], 0.5),
            )
            for signature, style in self._signal_styles.items()
        ]
        return fixed_handles + key_handles

    def _energy_signature(self, energy: EnergyReport) -> _SignatureStr:
        signal = self._reports.temp_energy_signal(energy.instance_name)
        return self._signal_signature(signal)

    def _signal_signature(self, signal: SignalReport) -> _SignatureStr:
        return self._key_function(signal)


class BySourceStylizer(BySignalKeyReportPatchStylizer):
    def __init__(self) -> None:
        super().__init__(key=self._get_source)

    def _get_source(self, signal: SignalReport) -> _SignatureStr:
        return self._reports._temp_signal_sources[signal.instance_name]


def _color_gen() -> Iterator[tuple[float, float, float]]:

    for c in mpl.rcParams["axes.prop_cycle"].by_key()["color"]:
        yield colors.to_rgb(c)

    while True:
        yield random.random(), random.random(), random.random()


def _darken(color: tuple[float, float, float]) -> tuple[float, float, float]:
    return tuple(0.8 * c for c in color)  # type: ignore
