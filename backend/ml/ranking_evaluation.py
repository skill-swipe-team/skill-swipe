"""Offline ranking metrics, independent of the scoring implementation."""

from math import isfinite, log2


def ndcg(relevance, k=10):
    """NDCG@k for an ordered sequence containing the complete candidate set."""
    if k < 1:
        raise ValueError("k must be positive")
    if any(not isfinite(x) or x < 0 or x > 10 for x in relevance):
        raise ValueError("Relevance must be finite in [0, 10]")

    def dcg(values):
        return sum((2**value - 1) / log2(i + 2) for i, value in enumerate(values[:k]))

    ideal = dcg(sorted(relevance, reverse=True))
    return dcg(relevance) / ideal if ideal else 0.0
