from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from itertools import combinations, product

from ..models.comparison import FindingKind, FindingOutcome
from ..models.fragment import DocumentFragment
from ..storage.s3 import storage
from .image_matching import INSUFFICIENT, PreparedImage, VisualMatch, compare_images, prepare_image

@dataclass(frozen=True)
class Picture:
    fragment_id: int
    image: PreparedImage


@dataclass(frozen=True)
class Pair:
    left: Picture
    right: Picture
    match: VisualMatch


def unique_best(choices: list[Pair]) -> Pair | None:
    if not choices:
        return None
    ranked = sorted(choices, key=lambda pair: pair.match.score, reverse=True)
    if len(ranked) == 1 or ranked[0].match.score - ranked[1].match.score >= 0.035:
        return ranked[0]
    return None


def image_pairs(left: list[Picture], right: list[Picture]) -> Iterator[Pair]:
    by_left: dict[int, list[Pair]] = defaultdict(list)
    by_right: dict[int, list[Pair]] = defaultdict(list)
    for first, second in product(left, right):
        match = compare_images(first.image, second.image)
        if match.outcome != FindingOutcome.insufficient_data:
            pair = Pair(first, second, match)
            by_left[first.fragment_id].append(pair)
            by_right[second.fragment_id].append(pair)

    if len(left) == len(right) == 1 and not by_left:
        yield Pair(left[0], right[0], INSUFFICIENT)
        return

    best_right = {key: unique_best(choices) for key, choices in by_right.items()}
    for choices in by_left.values():
        winner = unique_best(choices)
        if winner and best_right[winner.right.fragment_id] is winner:
            yield winner


def visual_pairs(fragments: list[DocumentFragment]) -> Iterator[Pair]:
    by_kind: dict[FindingKind, dict[int, list[Picture]]] = defaultdict(lambda: defaultdict(list))
    if len({fragment.document_id for fragment in fragments}) < 2:
        return
    for fragment in fragments:
        with closing(storage().get(fragment.image_s3_key).body) as body:
            picture = prepare_image(body.read(), fragment.kind)
        if picture:
            by_kind[picture.kind][fragment.document_id].append(Picture(fragment.id, picture))

    for documents in by_kind.values():
        for left, right in combinations(documents.values(), 2):
            yield from image_pairs(left, right)
