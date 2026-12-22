"""Наоѓање и броење клетки на микроскопска слика со watershed.

    python src/watershed_segmentation.py                      # images/input/img.png
    python src/watershed_segmentation.py images/samples/crowded.png
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SQUARE = np.ones((3, 3), np.uint8)

# Праг како дел од Otsu: доволно низок за да останат и потемните клетки
THRESHOLD = 0.6
# Клетката ги задржува пикселите посветли од овој дел од сопствениот просек
TRIM = 0.6
# Го омекнува логаритмот, за шумот во темното да не изгледа како контраст
DARKNESS = 0.6
# Останатото е во радиуси на клетка, па важи за секое зголемување
HOLE = 0.5
SMALLEST = 0.2
SEED_SPACING = 0.5
FINE_BLUR = 0.35
WIDE_BLUR = 1.6


@dataclass
class Segmentation:
    blurred: np.ndarray
    binary: np.ndarray
    cleaned: np.ndarray
    relief: np.ndarray
    seeds: np.ndarray
    labels: np.ndarray  # 0 е позадина, секоја клетка има свој број

    @property
    def count(self) -> int:
        return len(np.unique(self.labels[self.labels > 0]))


def brightness(blurred):
    """Колку секој пиксел е посветол од позадината, и колку е тоа кај светлите клетки."""
    otsu, _ = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    otsu = max(otsu, 1)
    background = float(np.median(blurred[blurred <= otsu]))
    light = np.maximum(blurred.astype(np.float32) - background, 0)
    return light, max(otsu - background, 1.0)


def cell_radius(light, bright):
    """Половина од ширината на типична клетка, измерена од самата слика."""
    distance = cv2.distanceTransform(np.uint8(light > bright) * 255, cv2.DIST_L2, 5)
    ridges = distance[(distance >= cv2.dilate(distance, np.ones((5, 5)))) & (distance > 2)]
    return float(np.clip(np.median(ridges) if len(ridges) else 4, 3, 40))


def clean(binary, radius):
    """Ги брише ситните точки и ги пополнува малите дупки во клетките."""
    opened = cv2.morphologyEx(binary, cv2.MORPH_OPEN, SQUARE)
    _, gaps, stats, _ = cv2.connectedComponentsWithStats(1 - opened, connectivity=4)
    small = stats[:, cv2.CC_STAT_AREA] < HOLE * radius**2
    small[0] = False
    opened[small[gaps]] = 1
    return opened


def gaussian(image, sigma):
    return cv2.GaussianBlur(image, (0, 0), max(sigma, 0.5), borderType=cv2.BORDER_REFLECT_101)


def build_relief(light, bright, cleaned, radius):
    """Врв во средината на клетката, долина на работ и меѓу две клетки што се допираат."""
    distance = cv2.distanceTransform(cleaned * 255, cv2.DIST_L2, 5)
    tone = np.log(light + DARKNESS * bright)
    contrast = gaussian(tone, FINE_BLUR * radius) - gaussian(tone, WIDE_BLUR * radius)
    return gaussian(distance, FINE_BLUR * radius) / radius + contrast


def place_seeds(relief, cleaned, radius):
    """Едно семе за секој локален врв."""
    reach = 2 * max(1, round(SEED_SPACING * radius)) + 1
    inside = np.where(cleaned > 0, relief, -99).astype(np.float32)
    peaks = (inside >= cv2.dilate(inside, np.ones((reach, reach)))) & (cleaned > 0)
    _, seeds = cv2.connectedComponents(cv2.dilate(np.uint8(peaks), SQUARE) & cleaned)
    return seeds


def flood(relief, seeds, mask):
    """Watershed по висина: водата тргнува од врвовите и се спушта, секоја клетка со своја боја.

    cv2.watershed оди по разликата меѓу соседни пиксели, па не ги следи долините меѓу
    клетките што се допираат. Затоа поплавувањето е напишано овде.
    """
    if not mask.any():
        return seeds.copy()
    height, width = relief.shape
    inside = relief[mask > 0]
    scale = 255 / max(float(inside.max() - inside.min()), 1e-9)
    levels = np.clip((inside.max() - relief) * scale, 0, 255).astype(np.uint8)

    # рамка од еден пиксел, за да нема проверка на рабовите
    level = np.pad(levels, 1).ravel().tolist()
    free = np.pad((mask > 0) & (seeds == 0), 1).ravel().tolist()
    labels = np.pad(seeds, 1).ravel().tolist()
    stride = width + 2
    queues = [[] for _ in range(256)]
    for cell in np.flatnonzero(np.pad(seeds, 1)).tolist():
        queues[level[cell]].append(cell)
    for current, queue in enumerate(queues):
        for cell in queue:  # редицата расте додека се чита
            for neighbour in (cell - 1, cell + 1, cell - stride, cell + stride):
                if free[neighbour]:
                    free[neighbour] = False
                    labels[neighbour] = labels[cell]
                    queues[max(current, level[neighbour])].append(neighbour)
    return np.array(labels, np.int32).reshape(height + 2, stride)[1:-1, 1:-1]


def trim(labels, light, radius):
    """Го трга темниот раб на секоја клетка, па сè што е премало за клетка."""
    area = np.bincount(labels.ravel())
    average = np.bincount(labels.ravel(), weights=light.ravel()) / np.maximum(area, 1)
    trimmed = np.where(light > TRIM * average[labels], labels, 0)
    small = np.bincount(trimmed.ravel()) < max(15, SMALLEST * radius**2)
    return np.where(small[trimmed], 0, trimmed)


def segment(gray) -> Segmentation:
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    light, bright = brightness(blurred)
    radius = cell_radius(light, bright)
    binary = np.uint8(light > THRESHOLD * bright)
    cleaned = clean(binary, radius)
    relief = build_relief(light, bright, cleaned, radius)
    seeds = place_seeds(relief, cleaned, radius)
    labels = trim(flood(relief, seeds, cleaned), light, radius)
    return Segmentation(blurred, binary, cleaned, relief, seeds, labels)


def draw_outlines(image, labels):
    """Црвена линија каде што соседниот пиксел припаѓа на друга клетка или на позадината."""
    edge = np.zeros(labels.shape, bool)
    edge[:, :-1] |= labels[:, :-1] != labels[:, 1:]
    edge[:-1] |= labels[:-1] != labels[1:]
    outlined = image.copy()
    outlined[edge] = (0, 0, 255)
    return outlined


def save_figure(path, image, outlined, result):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    relief = np.where(result.cleaned > 0, result.relief, np.nan)
    # семињата се ситни точки, па на сликата се зголемени
    seeds = cv2.dilate(np.uint8(np.where(result.seeds > 0, result.seeds % 20 + 1, 0)), np.ones((9, 9)))
    panels = [
        ("Оригинална слика", image[..., ::-1], None),
        ("Праг", result.binary, "gray"),
        ("Чистење", result.cleaned, "gray"),
        ("Релјеф", relief, "viridis"),
        ("Семиња", seeds, "nipy_spectral"),
        (f"Watershed: {result.count} клетки", outlined[..., ::-1], None),
    ]
    figure, axes = plt.subplots(2, 3, figsize=(15, 10))
    for axis, (title, picture, colours) in zip(axes.flat, panels):
        axis.imshow(picture, cmap=colours)
        axis.set_title(title, fontsize=16, fontweight="bold")
        axis.axis("off")
    figure.tight_layout()
    figure.savefig(path, dpi=110)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("image", nargs="?", type=Path, default=ROOT / "images/input/img.png")
    parser.add_argument("--output", type=Path, default=ROOT / "images/output")
    args = parser.parse_args()

    image = cv2.imread(str(args.image))
    if image is None:
        parser.error(f"не може да се прочита сликата: {args.image}")
    result = segment(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    outlined = draw_outlines(image, result.labels)

    args.output.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(args.output / f"{args.image.stem}_result.png"), outlined)
    save_figure(args.output / f"{args.image.stem}_steps.png", image, outlined, result)
    print(f"Број на клетки: {result.count}")


if __name__ == "__main__":
    main()
