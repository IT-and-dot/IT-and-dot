from dataclasses import dataclass
from math import hypot
from typing import TypeAlias

import cv2 as cv
import numpy as np
from numpy.typing import NDArray

from ..models.comparison import FindingKind, FindingOutcome
from ..models.fragment import FragmentKind

Pixels: TypeAlias = NDArray[np.uint8]
Matrix: TypeAlias = NDArray[np.float64]
Region: TypeAlias = tuple[float, float, float, float]

FRAME = 640
CONTENT_SIZE = 576
KERNEL = cv.getStructuringElement(cv.MORPH_ELLIPSE, (5, 5))
IDENTITY = np.eye(2, 3)


@dataclass(frozen=True)
class PreparedImage:
    kind: FindingKind
    pixels: Pixels
    valid: Pixels
    original_to_frame: Matrix
    original_size: tuple[int, int]
    points: NDArray[np.float32]
    descriptors: Pixels | None


@dataclass(frozen=True)
class VisualMatch:
    score: float
    outcome: FindingOutcome
    code: str
    explanation: str
    left_regions: tuple[Region, ...] = ()
    right_regions: tuple[Region, ...] = ()


INSUFFICIENT = VisualMatch(
    0.0, FindingOutcome.insufficient_data, "visual_alignment_unconfirmed",
    "Общих ориентиров недостаточно для надёжного совмещения. Проверьте узел, ракурс и перекрытие изображений.",
)


def prepare_image(data: bytes, kind: FragmentKind) -> PreparedImage | None:
    rgb = cv.imdecode(np.frombuffer(data, np.uint8), cv.IMREAD_COLOR)
    if rgb is None or min(rgb.shape[:2]) < 36:
        return None
    gray = cv.cvtColor(rgb, cv.COLOR_BGR2GRAY)
    ink = gray < 185
    if np.std(gray) < 6:
        return None
    sample = rgb[::6, ::6].astype(np.int16)
    chroma = np.ptp(sample, axis=2)
    drawing = kind == FragmentKind.drawing or (
        kind != FragmentKind.photograph and np.mean(gray > 220) > 0.75
        and np.mean(chroma > 25) < 0.07 and 0.003 < np.mean(ink) < 0.24
    )
    x, y, width, height = (0, 0, gray.shape[1], gray.shape[0])
    if drawing:
        x, y, width, height = cv.boundingRect(ink.astype(np.uint8))
        if min(width, height) < 20:
            return None

    scale = CONTENT_SIZE / max(width, height)
    offset_x, offset_y = (FRAME - scale * width) / 2, (FRAME - scale * height) / 2
    matrix = np.array([[scale, 0, offset_x - x * scale], [0, scale, offset_y - y * scale]])
    pixels = cv.warpAffine(rgb, matrix, (FRAME, FRAME), borderValue=(255, 255, 255))
    if drawing:
        valid = np.full((FRAME, FRAME), 255, np.uint8)
    else:
        valid = cv.warpAffine(np.full(gray.shape, 255, np.uint8), matrix, (FRAME, FRAME))
    points, descriptors = cv.ORB_create(nfeatures=750).detectAndCompute(
        cv.cvtColor(pixels, cv.COLOR_BGR2GRAY), valid,
    )
    return PreparedImage(
        FindingKind.drawing if drawing else FindingKind.photograph, pixels, valid, matrix,
        (gray.shape[1], gray.shape[0]),
        np.array([point.pt for point in points], np.float32), descriptors,
    )


def feature_alignment(left: PreparedImage, right: PreparedImage) -> Matrix | None:
    if left.descriptors is None or right.descriptors is None:
        return None
    matcher = cv.BFMatcher(cv.NORM_HAMMING, crossCheck=True)
    matches = sorted(matcher.match(right.descriptors, left.descriptors), key=lambda match: match.distance)
    matches = [match for match in matches[:160] if match.distance < 54]
    if len(matches) < 10:
        return None
    origin = np.array([right.points[match.queryIdx] for match in matches])
    target = np.array([left.points[match.trainIdx] for match in matches])
    matrix, mask = cv.estimateAffinePartial2D(
        origin, target, method=cv.RANSAC, ransacReprojThreshold=3, maxIters=1000,
    )
    if matrix is None or mask is None:
        return None
    inliers = mask.ravel().astype(bool)
    scale = hypot(*matrix[:, 0])
    if inliers.sum() < max(10, len(matches) * 0.4) or not 0.55 < scale < 1.8:
        return None
    if cv.contourArea(cv.convexHull(target[inliers])) < FRAME ** 2 * 0.07:
        return None
    return matrix


def drawing_difference(left: Pixels, right: Pixels) -> tuple[float, Pixels]:
    first = (cv.cvtColor(left, cv.COLOR_BGR2GRAY) < 190).astype(np.uint8)
    second = (cv.cvtColor(right, cv.COLOR_BGR2GRAY) < 190).astype(np.uint8)
    first_only = first & (1 - cv.dilate(second, KERNEL))
    second_only = second & (1 - cv.dilate(first, KERNEL))
    coverage = (int(first_only.sum()) + int(second_only.sum())) / max(1, int(first.sum() + second.sum()))
    return 1 - coverage, (first_only | second_only) * 255


def photo_difference(left: Pixels, right: Pixels, overlap: Pixels) -> tuple[float, Pixels]:
    region = overlap > 0
    a = cv.GaussianBlur(left, (5, 5), 0).astype(np.int16)
    b = cv.GaussianBlur(right, (5, 5), 0).astype(np.int16)
    delta = a - b
    delta -= np.round(np.median(delta[region], axis=0)).astype(np.int16)
    error = np.max(np.abs(delta), axis=2)
    score = float(1 - np.mean(error[region] > 28))
    changed = (error > 38) & region
    mask = cv.morphologyEx(changed.astype(np.uint8) * 255, cv.MORPH_OPEN, KERNEL)
    return score, mask


def difference_boxes(mask: Pixels, min_area: int) -> list[tuple[int, int, int, int]]:
    merged = cv.dilate(mask, KERNEL)
    _, _, components, _ = cv.connectedComponentsWithStats(merged)
    candidates = [
        (int(x), int(y), int(w), int(h), int(area))
        for x, y, w, h, area in components[1:]
        if area >= min_area and max(w, h) >= 10
    ]
    candidates.sort(key=lambda box: box[4], reverse=True)
    return [box[:4] for box in candidates[:8]]


def map_boxes(
    boxes: list[tuple[int, int, int, int]], transform: Matrix, original_size: tuple[int, int],
) -> tuple[Region, ...]:
    inverse = cv.invertAffineTransform(transform)
    width, height = original_size
    regions = []
    for x, y, w, h in boxes:
        corners = np.array([[[x, y], [x + w, y], [x, y + h], [x + w, y + h]]], np.float64)
        points = cv.transform(corners, inverse)[0] / (width, height)
        lo = np.clip(points.min(axis=0), 0, 1)
        hi = np.clip(points.max(axis=0), 0, 1)
        if np.all(hi > lo):
            regions.append(tuple(round(float(value), 6) for value in (*lo, *(hi - lo))))
    return tuple(regions)


def compare_images(left: PreparedImage, right: PreparedImage) -> VisualMatch:
    drawing = left.kind == FindingKind.drawing
    if left.kind != right.kind:
        return INSUFFICIENT

    identical = np.array_equal(left.pixels, right.pixels)
    affine = None if identical else feature_alignment(left, right)
    if affine is None and not drawing and not identical:
        return INSUFFICIENT
    candidates = [IDENTITY] if affine is None else ([IDENTITY, affine] if drawing else [affine])

    best_score = 0.0
    best_transform = IDENTITY
    best_mask = np.zeros((FRAME, FRAME), np.uint8)
    for transform in candidates:
        aligned = cv.warpAffine(right.pixels, transform, (FRAME, FRAME), borderValue=(255, 255, 255))
        if drawing:
            score, mask = drawing_difference(left.pixels, aligned)
        else:
            right_valid = cv.warpAffine(right.valid, transform, (FRAME, FRAME), flags=cv.INTER_NEAREST)
            overlap = cv.erode(left.valid & right_valid, KERNEL, iterations=2)
            if cv.countNonZero(overlap) < 0.7 * max(cv.countNonZero(left.valid), cv.countNonZero(right_valid)):
                continue
            score, mask = photo_difference(left.pixels, aligned, overlap)
        if score > best_score:
            best_score, best_transform, best_mask = score, transform, mask

    if best_score < (0.78 if drawing else 0.87):
        return INSUFFICIENT
    boxes = difference_boxes(best_mask, min_area=55 if drawing else 140)
    if not boxes:
        return VisualMatch(
            best_score, FindingOutcome.compatible, "visual_no_significant_difference",
            "Изображения совмещены. Заметных отличий в сопоставимой области не найдено.",
        )

    left_regions = map_boxes(boxes, left.original_to_frame, left.original_size)
    second_to_first = np.vstack((best_transform, (0, 0, 1)))
    right_to_frame = (second_to_first @ np.vstack((right.original_to_frame, (0, 0, 1))))[:2]
    right_regions = map_boxes(boxes, right_to_frame, right.original_size)
    if not left_regions or not right_regions:
        return INSUFFICIENT
    return VisualMatch(
        best_score, FindingOutcome.conflict, "visual_local_difference",
        "В совмещённой области обнаружены локальные визуальные отличия. Проверьте выделенные участки.",
        left_regions, right_regions,
    )
