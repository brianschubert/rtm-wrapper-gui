from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Final, Literal

import matplotlib.patches as mpl_patches
import pandas as pd
from nptyping import Float, Int, NDArray
from typing_extensions import TypeAlias

PathPixel: TypeAlias = NDArray[Literal["*, 2"], Int]
PathPhysical: TypeAlias = NDArray[Literal["*, 2"], Float]

ROI_HEADER_PATTERN: Final[re.Pattern] = re.compile(
    r"""; ENVI Output of ROIs \(5.3\)
; Number of ROIs: (?P<num_rois>\d+)
; File Dimension: (?P<image_width>\d+) x (?P<image_height>\d+)
;
; ROI name: (?P<name>[\w_]+)
; ROI rgb value: {(?P<rgb_r>\d{1,3}), (?P<rgb_g>\d{1,3}), (?P<rgb_b>\d{1,3})}
; ROI npts: (?P<num_points>\d{1,3})
;\s+ID\s{2,}X\s{2,}Y\s{2,}Map X\s{2,}Map Y\s{2,}Lat\s{2,}Lon"""
)


@dataclass
class SpecRoi:
    name: str
    rgb: tuple[float, float, float]
    xy: PathPixel
    map: PathPhysical
    latlon: PathPhysical
    image_dim: tuple[int, int]

    def patch_map(self) -> mpl_patches.Patch:
        # hull = sci_spatial.ConvexHull(self.map)
        # return mpl_patches.PathPatch(mpl_path.Path(hull.simplices))
        # return mpl_patches.Polygon(hull.simplices, color="pink")

        min_x, min_y = self.map.min(axis=0)
        max_x, max_y = self.map.max(axis=0)
        return mpl_patches.Rectangle(
            xy=(min_x, min_y),
            width=(max_x - min_x),
            height=(max_y - min_y),
            color=self.rgb,
            label=f"{self.name}",
        )

    @classmethod
    def load_txt(cls, roi_txt: str) -> SpecRoi:
        lines = [l.strip() for l in roi_txt.splitlines()]

        header = "\n".join(lines[:8])
        match = ROI_HEADER_PATTERN.fullmatch(header)
        if match is None:
            raise ValueError(
                f"invalid ROI header - must match pattern"
                f"\n---\n"
                f"{ROI_HEADER_PATTERN.pattern}"
                f"\n---\n"
                f"but got header"
                f"\n---\n"
                f"{header}"
                f"\n---"
            )
        col_names = re.split(r"\s{2,}", lines[7][1:].strip())
        if match["num_rois"] != "1":
            raise ValueError(
                f"only single ROI per file supported, got {match['num_rois']}"
            )

        body_string = io.StringIO()
        body_string.write("\n".join(lines[8:]))
        body_string.seek(0)
        df = pd.read_csv(
            body_string, delim_whitespace=True, names=col_names, index_col="ID"
        )
        if df.shape[0] != int(match["num_points"]):
            raise ValueError(
                f"malformed ROI: header specifies {match['num_points']} points,"
                f" but body contains {df.shape[0]} points"
            )

        return cls(
            name=match["name"],
            rgb=(
                int(match["rgb_r"]) / 255,
                int(match["rgb_g"]) / 255,
                int(match["rgb_b"]) / 255,
            ),
            xy=df[["X", "Y"]].to_numpy(),
            map=df[["Map X", "Map Y"]].to_numpy(),
            latlon=df[["Lat", "Lon"]].to_numpy(),
            image_dim=(int(match["image_width"]), int(match["image_height"])),
        )
