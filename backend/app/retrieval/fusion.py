"""Combining ranked lists."""

RRF_K = 60


def reciprocal_rank_fusion(rankings: list[list[str]], k: int = RRF_K) -> list[tuple[str, float]]:
    """Merge lists by rank: every list adds 1 / (k + rank) to an item's score.

    Cosine similarities and BM25 scores have different scales that also change from query to
    query. Ranks are comparable, so nothing has to be scaled or tuned.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1 / (k + rank)
    return sorted(scores.items(), key=lambda entry: -entry[1])
