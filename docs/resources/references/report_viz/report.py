"""
Handling of performer reports.

The main report date types are imported from performer_merger.
"""
from __future__ import annotations

import collections
from typing import Iterable, Mapping, NamedTuple

from performer_merger.report import (
    ActivityType,
    AnyReport,
    EnergyReport,
    InstanceName,
    Modality,
    Modulation,
    Protocol,
    SignalReport,
    SourceReport,
)


class PerformerReportTree:
    """
    Hierarchical representation of a performer report.

    Assumes that all reports have unique instance names.

    Enables performant "upward" navigation of the performer report structure
    (e.g., energy -> signal, or signal -> source).
    """

    # TODO actual tree

    sources: dict[InstanceName, SourceReport]
    signals: dict[InstanceName, SignalReport]
    energies: dict[InstanceName, EnergyReport]

    _temp_energy_signals: dict[InstanceName, InstanceName]
    _temp_signal_sources: dict[InstanceName, InstanceName]

    def __init__(
        self,
        reports: Iterable[AnyReport],
    ) -> None:
        self.sources = {}
        self.signals = {}
        self.energies = {}

        indexed_reports = {
            SourceReport: self.sources,
            SignalReport: self.signals,
            EnergyReport: self.energies,
        }

        # Collect (instance -> report) dict for each report type.
        for report in reports:
            # Make sure instance name does not already exist.
            if any(
                report.instance_name in target for target in indexed_reports.values()
            ):
                raise ValueError(
                    f"multiple reports with same instance name: {report.instance_name}"
                )

            try:
                destination = indexed_reports[type(report)]
            except KeyError:
                raise TypeError(f"unknown report type: {type(report)}")

            destination[report.instance_name] = report

        # Prepare temporary reverse signal lookup from energies
        self._temp_energy_signals = {}
        for sig in self.signals.values():
            for energy_name in sig.energy_set:
                self._temp_energy_signals[energy_name] = sig.instance_name
        self._temp_signal_sources = {}
        for src in self.sources.values():
            for sig_name in src.signal_set:
                self._temp_energy_signals[sig_name] = src.instance_name
        # TODO validate existence of report connections

    @property
    def all_reports(
        self,
    ) -> Mapping[InstanceName, AnyReport]:
        return collections.ChainMap(self.sources, self.signals, self.energies)

    def temp_energy_signal(self, energy_name: InstanceName) -> SignalReport:
        return self.signals[self._temp_energy_signals[energy_name]]

    def extend(self, other: PerformerReportTree) -> None:

        if self.all_reports.keys() & other.all_reports.keys():
            raise ValueError("cannot extend - duplicate instance names")

        self.sources.update(other.sources)
        self.signals.update(other.signals)
        self.energies.update(other.energies)
        self._temp_energy_signals.update(other._temp_energy_signals)
        self._temp_signal_sources.update(other._temp_signal_sources)

    def condense_sources(self, source_name: str = "source") -> None:
        origin = "/".join({src.device_origin for src in self.sources.values()})
        single_source = SourceReport(
            instance_name=source_name,
            signal_set=list(self.signals.keys()),
            device_origin=origin,
        )
        self.sources = {single_source.instance_name: single_source}
        self._temp_signal_sources = {
            sig_name: single_source.instance_name for sig_name in self.signals.keys()
        }


class SignalCommsSignature(NamedTuple):
    """Terse summary of a signal report's comms metadata."""

    activity_type: ActivityType
    protocol: Protocol
    modality: Modality
    modulation: Modulation

    @classmethod
    def from_signal(cls, signal: SignalReport) -> SignalCommsSignature:
        return cls(
            activity_type=signal.activity_type,
            protocol=signal.protocol,
            modality=signal.modality,
            modulation=signal.modulation,
        )

    @property
    def abbreviation(self) -> str:
        return "/".join(
            "".join(part[0] for part in entry.name.split("_")[:2]) for entry in self
        )
