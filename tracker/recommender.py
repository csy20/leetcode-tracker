from statistics import mean
from typing import Dict, Iterable, List, Tuple

from .data_store import DIFFICULTY_WEIGHTS


class Recommender:
    """Ranks topics and suggests problems using a simple proficiency model."""

    def __init__(self, problem_bank: Iterable[dict]) -> None:
        self.problem_bank = list(problem_bank)

    def _average_difficulty(self, solves: List[dict]) -> float:
        weights = [DIFFICULTY_WEIGHTS.get(s["difficulty"], 1) for s in solves]
        return mean(weights) if weights else 1.5

    def topic_weakness(
        self, topic_stats: Dict[str, Dict[str, int]], topics_catalog: Iterable[str]
    ) -> List[Tuple[str, float]]:
        # Higher score -> weaker topic.
        weights = [bucket["weight"] for bucket in topic_stats.values()]
        avg_weight = mean(weights) if weights else 0.0
        results = []
        for topic in topics_catalog:
            weight = topic_stats.get(topic, {}).get("weight", 0)
            # Score is relative to the average coverage; clamp to keep >0.
            score = 1.0 + max(0.0, (avg_weight - weight) / (avg_weight + 1.0))
            results.append((topic, score))
        results.sort(key=lambda t: t[1], reverse=True)
        return results

    def recommend(
        self,
        solves: List[dict],
        topic_stats: Dict[str, Dict[str, int]],
        limit: int = 6,
    ) -> List[dict]:
        solved_titles = {s["title"] for s in solves}
        avg_diff = self._average_difficulty(solves)
        catalog_topics = sorted({t for p in self.problem_bank for t in p["topics"]})
        weakness_lookup = dict(self.topic_weakness(topic_stats, catalog_topics))

        ranked = []
        for problem in self.problem_bank:
            if problem["title"] in solved_titles:
                continue
            topic_score = sum(weakness_lookup.get(t, 1.0) for t in problem["topics"])
            diff_weight = DIFFICULTY_WEIGHTS.get(problem["difficulty"], 1)
            gap = abs(diff_weight - avg_diff)
            difficulty_score = max(0.6, 1.4 - 0.25 * gap)
            total = topic_score * difficulty_score
            ranked.append((total, problem))

        ranked.sort(key=lambda r: r[0], reverse=True)
        return [p for _, p in ranked[:limit]]

