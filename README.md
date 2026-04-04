# Photogrammetry Image Prep Tool

A Python/tkinter desktop app for selecting image frames from a DNG movie camera sequence before ingesting into [RealityCapture](https://www.capturingreality.com/).

## Features

- Load a folder of DNG files (tested with 4000+ frame sequences)
- Analyze sharpness (Laplacian variance) and inter-frame similarity (perceptual hash)
- Select a target number of images using three toggleable filters:
  - **Uniform sampling** — evenly space selections across the full sequence
  - **Sharpness filter** — reject frames below a blur threshold
  - **Difference filter** — skip near-duplicate frames
- Thumbnail preview grid of selected frames
- Copy selected DNGs to an output folder

## Setup

```bash
pip install -r requirements.txt
python main.py
```

> **Windows tip:** If you have multiple Python versions, use the `py` launcher to target the one where deps are installed, e.g.:
> ```
> py -3.13 -m pip install -r requirements.txt
> py -3.13 main.py
> ```

## Requirements

- Python 3.9+
- See `requirements.txt`

## Usage

1. Click **Open Folder** and select a directory containing `.dng` files
2. Click **Analyze** — sharpness and difference scores are computed (cached after first run)
3. Set your **Target Count** and adjust filter toggles/thresholds in the left panel
4. Click **Select** to apply filters and update the thumbnail preview
5. Click **Export** and choose an output folder to copy the selected DNGs
