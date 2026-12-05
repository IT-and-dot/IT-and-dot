from unittest import TestCase

import cv2 as cv
import numpy as np

from src.models.comparison import FindingOutcome
from src.models.fragment import FragmentKind
from src.services.image_matching import compare_images, prepare_image
from src.services.visual_comparison import Picture, image_pairs


def drawing(scale=1.0, label="120"):
    image = np.full((400, 560, 3), 255, np.uint8)
    black = (0, 0, 0)
    cv.rectangle(image, (50, 50), (512, 350), black, 3)
    cv.circle(image, (160, 190), 54, black, 3)
    cv.circle(image, (388, 190), 68, black, 3)
    cv.line(image, (214, 190), (320, 190), black, 2)
    cv.line(image, (80, 90), (479, 90), black, 2)
    cv.putText(image, label, (234, 84), cv.FONT_HERSHEY_SIMPLEX, 0.68, black, 2)
    for x, y in ((100, 125), (427, 283), (465, 310), (96, 330)):
        cv.rectangle(image, (x, y), (x + 25, y + 15), black, 2)
    return cv.resize(image, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)


def textured_image(seed, changed=False):
    colors = np.random.default_rng(seed).integers(30, 230, (35, 40, 3), dtype=np.uint8)
    image = cv.resize(colors, (560, 490), interpolation=cv.INTER_CUBIC)
    if changed:
        cv.rectangle(image, (219, 220), (279, 268), (200, 30, 70), -1)
    return image


def prepared(image, kind=FragmentKind.other_image):
    _, encoded = cv.imencode(".png", image)
    return prepare_image(encoded.tobytes(), kind)


class VisualComparisonTests(TestCase):
    def test_scale_does_not_create_difference(self):
        pair = compare_images(prepared(drawing()), prepared(drawing(0.52)))
        self.assertEqual(pair.outcome, FindingOutcome.compatible)
        self.assertEqual(pair.left_regions, ())

    def test_dimension_label_change_highlighted_in_both_sources(self):
        pair = compare_images(prepared(drawing()), prepared(drawing(label="130")))
        self.assertEqual(pair.outcome, FindingOutcome.conflict)
        for regions in (pair.left_regions, pair.right_regions):
            [(x, y, width, height)] = regions
            self.assertLess(x, 0.46)
            self.assertGreater(x + width, 0.46)
            self.assertLess(y, 0.20)
            self.assertGreater(y + height, 0.20)

    def test_local_change_in_texture_and_unrelated_frames(self):
        original = prepared(textured_image(18))
        change = compare_images(original, prepared(textured_image(18, changed=True)))
        self.assertEqual(change.outcome, FindingOutcome.conflict)
        self.assertTrue(change.left_regions and change.right_regions)
        unknown = compare_images(original, prepared(textured_image(21)))
        self.assertEqual(unknown.outcome, FindingOutcome.insufficient_data)

    def test_ambiguous_duplicates_are_not_paired_arbitrarily(self):
        image = prepared(drawing())
        self.assertEqual(list(image_pairs([Picture(1, image)], [Picture(2, image), Picture(3, image)])), [])
