# 🔬 Watershed Cell Segmentation

Finds, outlines and counts cell nuclei in fluorescence microscopy images with classical image processing. No training and no manual annotation.

![Every step on a crowded image](images/output/overcrowded_steps.png)

## Run it

```bash
pip install -r requirements.txt
python src/watershed_segmentation.py                              # images/input/img.png
python src/watershed_segmentation.py images/samples/touching.png  # any other image
```

It prints the count and writes two files to `images/output/`: `<name>_result.png` with the outlines and `<name>_steps.png` with every step.

## How it works

1. **Smooth:** a light Gaussian blur removes noise.
2. **Threshold:** everything brighter than 0.6 × Otsu above the background, low enough to keep dim cells.
3. **Clean up:** specks are removed and small holes filled.
4. **Relief:** distance to the edge plus local contrast. The middle of a cell is a peak, the dark dip between two touching cells a valley.
5. **Seeds:** one for every local peak.
6. **Watershed:** water spreads from the seeds, highest ground first, and stops where two cells meet. Each cell then drops its dim rim.

Sizes are measured in cell radii estimated from the image, so the same settings work at different magnifications.

The flood is written in this project instead of using `cv2.watershed`, which orders pixels by the difference between neighbours and so does not follow the valleys between touching cells.

## Results

Compared with hand-drawn cells. A cell counts as found when it overlaps the hand-drawn one by more than half (IoU > 0.5); the score is F1, averaged per image.

| Images                                  | First version | Now      |
| --------------------------------------- | ------------- | -------- |
| BBBC039, 154 images, never used before  | 0.79          | **0.91** |
| BBBC038, 372 images, not used for tuning | 0.70          | **0.86** |

| Sample            | Counted by hand | First version: found (correct) | Now: found (correct) |
| ----------------- | --------------- | ------------------------------ | -------------------- |
| `sparse.png`      | 10              | 10 (10)                        | 10 (10)              |
| `touching.png`    | 23              | 21 (21)                        | 23 (23)              |
| `crowded.png`     | 124             | 114 (87)                       | 140 (105)            |
| `overcrowded.png` | 369             | 90 (41)                        | 261 (190)            |

The settings were tuned on 170 other images of BBBC038. The hand labels of `crowded.png` skip several visible cells.

**Limits:** bright cells that overlap in a clump can still be counted as one, and it expects bright cells on a dark background.

## Structure

```
├── src/watershed_segmentation.py   # the whole pipeline
├── images/input/img.png            # the original test image
├── images/samples/                 # four images with known counts
├── images/output/                  # example results
└── requirements.txt
```

## Image credits

`images/samples/` comes from [BBBC038v1](https://bbbc.broadinstitute.org/BBBC038), Broad Bioimage Benchmark Collection (Caicedo et al., Nature Methods, 2019), CC0. `images/input/img.png` was provided with the student assignment.

## Academic info

Independent student project, FCSE Skopje (FINKI). Part of my portfolio: [GitHub profile](https://github.com/KLMnt89).
