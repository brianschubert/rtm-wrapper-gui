#!/usr/bin/env python
# coding: utf-8

# # HSI Scratch
# 
# References
# * https://stackoverflow.com/q/65474639/11082165

# In[190]:


from __future__ import annotations

import pathlib
import statistics
from operator import attrgetter
from typing import Final, Literal

import cv2 as cv
import matplotlib as mpl
import matplotlib.colors as mpl_colors
import matplotlib.pyplot as plt
import numpy as np
import spectral
import spectral.io.envi as envi_io
from matplotlib import cm

from resources.references.mitll_jun16_tasks import SpecRoi

# %load_ext autoreload
# %autoreload complete


BASE_DIR: Final = pathlib.Path.cwd()
DATA_DIR: Final = BASE_DIR / "data" / "202307_gudular-spectral-target-detection" / "Data_in_brief_dataset"


# # Load data

# In[191]:


# Select between air- and space-borne datasets
dataset_choice: Literal["AVNG", "SENT"] = "AVNG"

# Locate and open chosen datafile.
if dataset_choice == "AVNG":
    spec_file_path = (
        DATA_DIR / "DATA" / "AIRBORNE" / "AVNG_PROCESSED" / "AVNG_REFL.hdr"
    )  # Air
elif dataset_choice == "SENT":
    spec_file_path = (
        DATA_DIR / "DATA" / "SPACE-BORNE" / "SENT_PROCESSED" / "SENT_REFL.hdr"
    )  # Space
else:
    raise RuntimeError("invalid dataset choice")
spec_file = envi_io.open(spec_file_path)

# Load hyperspectral image as NxMxC array.
spec_image = spec_file.load().asarray()
# Load wavelengths of each image channel.
spec_wavelengths = np.array(spec_file.metadata["wavelength"]).astype(float)

# Construct physical unit axis for image spatial dimensions.
# Note on physical map:
# - "Map X" is the smaller spatial dimension (436).
# - "Map Y" is the larger spatial dimension (1171).
# - "Map X" values ascend, "Map Y" values descend.
map_info = spec_file.metadata["map info"]
spec_map_x = float(map_info[3]) + np.arange(spec_image.shape[1]) * float(map_info[5])
spec_map_y = float(map_info[4]) - np.arange(spec_image.shape[0]) * float(map_info[6])
# Map axis scaled to km.
spec_map_x_km = spec_map_x / 1000
spec_map_y_km = spec_map_y / 1000

# Print image summary.
print(
    f"""\
File:\n{spec_file}
Shape: {spec_file.shape}
Names: {spec_file.filename}
Map: {spec_file.metadata["map info"]}
Map X: {spec_map_x[0]} to {spec_map_x[-1]} ({spec_map_x[-1] - spec_map_x[0]}m)
Map Y: {spec_map_y[0]} to {spec_map_y[-1]} ({spec_map_y[-1] - spec_map_y[0]}m)
Meta keys: {list(spec_file.metadata.keys())}
Image shape: {spec_image.shape}
"""
)

assert spec_image.shape[-1] == spec_wavelengths.size


# ## Plot spectrum hypercube

# In[192]:


get_ipython().run_cell_magic('time', '', '# %%script true  # Skip this cell. Long runtime and not needed by later cells.\n\n\nfig, ax = plt.subplots(\n    subplot_kw={"projection": "3d"}, figsize=(8, 8), constrained_layout=True\n)\nx_axis, y_axis = np.meshgrid(\n    spec_map_x_km,\n    spec_map_y_km,\n    indexing="xy",\n)\n\ndownsample = slice(None, None, 40), slice(None, None, 20)\n\n# Normalize pixels within each channel to [0,1].\ncolors = cm.viridis(spec_image / np.amax(spec_image, axis=2, keepdims=True))\nprint(spec_image.shape, colors.shape)\n\nfor channel, wavelength in enumerate(spec_wavelengths):\n    print(f"Plotting channel {channel+1}/{spec_image.shape[-1]} ({wavelength:3.0f}nm)")\n    ax.plot_surface(\n        x_axis[downsample],\n        y_axis[downsample],\n        np.array([[wavelength]]),\n        facecolors=colors[downsample[0], downsample[1], channel, :].squeeze(),\n        linewidth=0,\n        antialiased=False,\n        rstride=1,\n        cstride=1,\n    )\nax.set_xlabel("Map x (km)", labelpad=10)\nax.set_ylabel("Map y (km)", labelpad=10)\nax.set_zlabel("wavelength (nm)", labelpad=8)\nax.set_box_aspect(aspect=None, zoom=0.93)\nax.set_title("Spectrum hypercube")\n# fig.tight_layout()\n')


# ## Plot approximate visible light image

# In[193]:


# Loosely based on https://en.wikipedia.org/wiki/Visible_spectrum#Spectral_colors
rbg_wavelength_ranges = [
    # Tweaked
    (600, 665),  # R
    (500, 565),  # G
    (440, 500),  # B
    # Original
    # (625, 750),
    # (500, 565),
    # (450, 485),
]

# Spectral bands binned as R/G/B.
rgb_input_bands = [
    spec_image[..., (w_start <= spec_wavelengths) & (spec_wavelengths <= w_end)]
    for w_start, w_end in rbg_wavelength_ranges
]
print(
    f"# channels used to approximate RGB: {[channels.shape[-1] for channels in rgb_input_bands]}"
)

# Set visible image R/G/B channels as the mean across their respective
# associated bands.
visible_image = np.stack(
    [channels.mean(axis=-1) for channels in rgb_input_bands], axis=-1
)

# Rescale each channel to [0, 1].
channel_mins = visible_image.min(axis=(0, 1), keepdims=True)
channel_maxs = visible_image.max(axis=(0, 1), keepdims=True)
visible_image = (visible_image - channel_mins) / (channel_maxs - channel_mins)

# Brighten. Brighten red channel slightly less to improve appearance.
visible_image_bright = np.minimum(visible_image * [3, 4, 4], 1)

# Plot approximate visible image.
# Transposed - Map Y horizontal and Map X vertical.
fig, ax = plt.subplots(figsize=(10, 10), dpi=600)
ax.imshow(
    visible_image_bright.transpose(1, 0, 2),
    extent=(spec_map_y_km[0], spec_map_y_km[-1], spec_map_x_km[-1], spec_map_x_km[0]),
)
ax.set_title("Approximated visible light image (brightened)")
ax.set_xlabel("Map y (km)")
ax.set_ylabel("Map x (km)")
fig.tight_layout()


# ## Load targets

# In[194]:


# Load target ROIs for selected dated.
roi_txt_files = list(
    DATA_DIR.joinpath("TARGET_ROI").joinpath(dataset_choice).glob("T*/*.txt")
)
target_rois = [SpecRoi.load_txt(f.read_text()) for f in roi_txt_files]
target_rois.sort(key=attrgetter("name"))

# Pre-process ROIs (change map scale and colors)
for roi in target_rois:
    # Re-scale map units to km.
    roi.map /= 1000

    # Overwrite colors based on target name.
    target_color = roi.name.split("_")[2].lower()
    if target_color == "black":
        target_color = "navy"
    roi.rgb = mpl_colors.to_rgb(mpl_colors.CSS4_COLORS[target_color])


# ## Plot targets on visible light image

# In[195]:


fig, axs = plt.subplots(ncols=3, figsize=(10, 9), dpi=600)

# Plot just visible image.
ax = axs[0]
ax.set_title("No targets (bright)")
ax.imshow(
    visible_image_bright,
    extent=(spec_map_x_km[0], spec_map_x_km[-1], spec_map_y_km[-1], spec_map_y_km[0]),
)

# Plot targets on visible image.
ax = axs[1]
ax.set_title("Targets on image")
ax.imshow(
    visible_image,
    extent=(spec_map_x_km[0], spec_map_x_km[-1], spec_map_y_km[-1], spec_map_y_km[0]),
)
for roi in target_rois:
    patch = roi.patch_map()
    patch.set(linewidth=1, facecolor="none")
    ax.add_patch(patch)

# Plot targets on black background.
ax = axs[2]
ax.set_title("Targets on black")
ax.imshow(
    np.zeros(visible_image.shape),
    extent=(spec_map_x_km[0], spec_map_x_km[-1], spec_map_y_km[-1], spec_map_y_km[0]),
)
for roi in target_rois:
    patch = roi.patch_map()
    patch.set(linewidth=2)
    ax.add_patch(patch)

ax.legend()
fig.suptitle("Target locations")
fig.supxlabel("Map x (km)")
fig.supylabel("Map y (km)")
fig.tight_layout()


# ## Plot target zoom-ins

# In[196]:


fig, axs = plt.subplots(nrows=len(target_rois), ncols=2, figsize=(8, 20), dpi=300)

for ax_row, roi in zip(axs, target_rois):
    for ax, pad in zip(ax_row, (10, 2)):
        patch = roi.patch_map()  # can't reuse same patch on multiple axes

        start_x = patch.xy[0] - pad * patch._width
        start_y = patch.xy[1] - pad * patch._height
        end_x = patch.xy[0] + (1 + pad) * patch._width
        end_y = patch.xy[1] + (1 + pad) * patch._height

        patch_idx_x = (start_x <= spec_map_x_km) & (spec_map_x_km <= end_x)
        patch_idx_y = (start_y <= spec_map_y_km) & (spec_map_y_km <= end_y)

        ax.imshow(
            visible_image_bright[patch_idx_y, :, :][:, patch_idx_x, :],
            extent=(
                spec_map_x_km[patch_idx_x][0],
                spec_map_x_km[patch_idx_x][-1],
                spec_map_y_km[patch_idx_y][-1],
                spec_map_y_km[patch_idx_y][0],
            ),
        )
        patch.set(linewidth=2, facecolor="none")
        ax.add_patch(patch)
        ax.yaxis.set_major_formatter(mpl.ticker.StrMethodFormatter("{x:.2f}"))
        ax.xaxis.set_major_formatter(mpl.ticker.StrMethodFormatter("{x:.2f}"))
    ax_row[0].set_ylabel(roi.name)

fig.suptitle("Target locations")
fig.supxlabel("Map x (km)")
fig.supylabel("Map y (km)")
fig.tight_layout()


# # Detection

# ## Load target spectrums

# In[197]:


target_spectrum_choice: Literal["PIXEL", "POINT"] = "POINT"
target_lib_dir = (
    DATA_DIR
    / "TARGET_LIBRARY_SPECTRUM"
    / "PROCESSED_SPECTRUM"
    / f"{target_spectrum_choice}_SPECTRUM"
    / f"{target_spectrum_choice}_{dataset_choice}"
    / "envi_sli"
)
target_files = list(target_lib_dir.glob("T?.*"))

# Load target spectra. Sort by target names.
target_spectrum_libs: list[spectral.envi.SpectralLibrary] = sorted(
    [envi_io.open(path.as_posix()) for path in target_files], key=attrgetter("names")
)
# Extract summary arrays.
targets_names = [t.names[0] for t in target_spectrum_libs]
target_bands = np.array(target_spectrum_libs[0].bands.centers)
# Shape: T x 1 x C, where T=#targets and C=#channels
target_spectra = np.array(
    [
        target.spectra.reshape(1, -1)  # match image shape to help with broadcasting
        for target in target_spectrum_libs
    ]
)
assert target_spectrum_libs[0].bands.band_unit == "Nanometers"

print(
    f"""
Name: {targets_names}
Bands: {target_bands[0]} to {target_bands[-1]} ({len(target_bands)}) ({target_spectrum_libs[0].bands.band_unit})
Meta keys: {list(target_spectrum_libs[0].metadata.keys())}
Spectra shape: {target_spectra.shape}
"""
)


# ## Matched filter
# 
# HSI p.565

# In[198]:


# Extract slice of image consisting of only the bands for which we have target spectrum.
# Need when using point spectra, which are missing channels that are present in the image cube.
wavelength_in_target_bands = np.isin(spec_wavelengths, target_bands)

# Assert that target bands occupy a contiguous slice of the image spectra.
# flag = np.diff(wavelength_in_target_bands.astype(int))
# assert np.all(flag[flag != 0] == [1, -1])

input_image = spec_image[:, :, wavelength_in_target_bands]

# Collapse spatial dimensions. Shape NM x C.
input_image = input_image.reshape(-1, input_image.shape[-1])

# Step 1. Compute mean spectrum. Shape C.
input_mean = input_image.mean(axis=0, keepdims=True)
# Step 2. Compute centered spectra. Shapes Tx1xC and NMxC.
target_spectra_centered = target_spectra - input_mean
image_target_centered = input_image - input_mean
# Step 3. Compute cov. Shape CxC.
image_target_cov = np.cov(image_target_centered, rowvar=False)
# Step 4. Whitening matrix. Shape CxC.
# TODO use more numerically stable approach than direct inversion
whitening_mat = np.linalg.cholesky(np.linalg.inv(image_target_cov)).T
# Step 5. MF. Broadcast across each pixel. Shape TxC.
h = whitening_mat @ np.expand_dims(target_spectra_centered, -1)
h = h.squeeze()
# Shape T.
kappa = np.sum(h**2, axis=-1, keepdims=True)

# Step 6. Shape NMxCx1
image_target_whitened = whitening_mat @ np.expand_dims(input_image, -1)
# Shape: T x NM
image_target_proj = np.expand_dims(h, (1, 2)) @ np.expand_dims(image_target_whitened, 0)
image_target_proj = image_target_proj.squeeze()
# Shape T x NM.
mf = image_target_proj / kappa
yad = (image_target_whitened.transpose(0, 2, 1) @ image_target_whitened).reshape(1, -1)
nmf = image_target_proj / np.sqrt(kappa * yad)

# Shape TxNxM.
mf_spatial = mf.reshape(mf.shape[0], *spec_image.shape[0:2])
nmf_spatial = nmf.reshape(mf.shape[0], *spec_image.shape[0:2])


# In[199]:


print(whitening_mat.shape)


# In[200]:


fig, ax  = plt.subplots()
ax.plot(mf[0, :], nmf[0, :], "x");


# In[201]:


fig, ax  = plt.subplots()
print(yad[0])
ax.hist(yad.flat, range=(0, 1000));


# ## Plot MF score and detections.

# In[202]:


percentile = statistics.NormalDist().cdf(3)
detections = nmf_spatial > np.percentile(
    nmf_spatial, 100 * percentile, axis=(1, 2)
).reshape((-1, 1, 1))
# detections = nmf_spatial >= 0.9 * nmf_spatial.max(axis=(1,2), keepdims=True)
# nmf_norm = [
#     cv.normalize(img, None, 255, 0, cv.NORM_MINMAX, cv.CV_8U) for img in nmf_spatial
# ]
# detections = np.stack([cv.adaptiveThreshold(img,255,cv.ADAPTIVE_THRESH_MEAN_C, cv.THRESH_BINARY,11, -40).astype(bool) for img in nmf_norm])
print(np.sum(detections, axis=(1, 2)))


fig, axs = plt.subplots(nrows=detections.shape[0], ncols=3, figsize=(6, 12))
mesh_x, mesh_y = np.meshgrid(spec_map_x, spec_map_y)

for ax_row, target_idx in zip(axs, range(mf_spatial.shape[0])):
    detect_x = mesh_x[detections[target_idx, ...]]
    detect_y = mesh_y[detections[target_idx, ...]]
    # print(target_idx, detect_x, detect_y)
    if detect_x.size == 0:
        continue

    for roi in target_rois:
        if targets_names[target_idx][:2] == roi.name[:2]:
            true_target = roi
            break
    else:
        raise RuntimeError("Not target")
    patch = true_target.patch_map()  # can't reuse same patch on multiple axes

    pad = 3
    start_x = patch.xy[0] - pad * patch._width
    start_y = patch.xy[1] - pad * patch._height
    end_x = patch.xy[0] + (1 + pad) * patch._width
    end_y = patch.xy[1] + (1 + pad) * patch._height

    patch_idx_x = (start_x <= spec_map_x_km) & (spec_map_x_km <= end_x)
    patch_idx_y = (start_y <= spec_map_y_km) & (spec_map_y_km <= end_y)

    ax = ax_row[0]
    ax.imshow(
        visible_image_bright[patch_idx_y, :, :][:, patch_idx_x, :],
        extent=(
            spec_map_x_km[patch_idx_x][0],
            spec_map_x_km[patch_idx_x][-1],
            spec_map_y_km[patch_idx_y][-1],
            spec_map_y_km[patch_idx_y][0],
        ),
        aspect="auto",
    )
    ax.set_xlim(spec_map_x_km[patch_idx_x][0], spec_map_x_km[patch_idx_x][-1])
    ax.set_ylim(spec_map_y_km[patch_idx_y][-1], spec_map_y_km[patch_idx_y][0])
    ax.plot(*np.vstack((detect_x / 1000, detect_y / 1000)), "x")
    ax.set_ylabel(f"{targets_names[target_idx]} \n({true_target.name})")
    patch = roi.patch_map()
    patch.set(linewidth=2, facecolor="none")
    ax.add_patch(patch)

    ax = ax_row[1]
    ax.imshow(
        nmf_spatial[target_idx, patch_idx_y][:, patch_idx_x],
        extent=(
            spec_map_x_km[patch_idx_x][0],
            spec_map_x_km[patch_idx_x][-1],
            spec_map_y_km[patch_idx_y][-1],
            spec_map_y_km[patch_idx_y][0],
        ),
        aspect="auto",
        cmap="viridis",
    )

    ax = ax_row[2]
    ax.imshow(
        detections[target_idx, patch_idx_y][:, patch_idx_x],
        extent=(
            spec_map_x_km[patch_idx_x][0],
            spec_map_x_km[patch_idx_x][-1],
            spec_map_y_km[patch_idx_y][-1],
            spec_map_y_km[patch_idx_y][0],
        ),
        aspect="auto",
        cmap="viridis",
    )

    for ax in ax_row:
        ax.set_xticks([])
        ax.set_yticks([])


axs[0, 0].set_title("Image+Targets")
axs[0, 1].set_title("NMF")
axs[0, 2].set_title("Detection Mask")

fig.tight_layout()


# In[ ]:




