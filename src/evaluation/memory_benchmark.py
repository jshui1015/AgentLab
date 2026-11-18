"""Objective, standard-library oracles for the public memory-ab-v1 fixtures.

This module runs on the host scorer, never inside an Agent workspace.
"""
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path


WORD = r"[^\W_]+(?:'[^\W_]+)*"
FAMILIES = ("word_frequency", "sentiment", "deduplication", "retrieval")


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("’", "'")


def tokens(text):
    return re.findall(WORD, normalize(text))


def oracle(family, data):
    if family == "word_frequency":
        stop = {word for item in data["stopwords"] for word in tokens(item)}
        counts = Counter(word for word in tokens(data["text"]) if word not in stop)
        return {"total_tokens": sum(counts.values()), "unique_tokens": len(counts),
                "frequencies": dict(sorted(counts.items())),
                "top3": [word for word, _ in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:3]]}
    if family == "sentiment":
        lexicon = {word: 1 for word in data["positive"]} | {word: -1 for word in data["negative"]}
        scores = []
        for sentence in data["sentences"]:
            score, negate = 0, False
            for token in re.findall(WORD + r"|[.!?;]", normalize(sentence)):
                if token == "but":
                    score, negate = 0, False
                elif token in ".!?;":
                    negate = False
                elif token in {"not", "no", "never"}:
                    negate = not negate
                elif token in lexicon:
                    score += lexicon[token] * (-1 if negate else 1)
                    negate = False
            scores.append(score)
        labels = ["positive" if n > 0 else "negative" if n < 0 else "neutral" for n in scores]
        counts = Counter(labels)
        return {"scores": scores, "labels": labels,
                "distribution": {label: counts[label] for label in ("negative", "neutral", "positive")}}
    if family == "deduplication":
        groups = {}
        for doc in data["documents"]:
            groups.setdefault(tuple(tokens(doc["text"])), []).append(doc["id"])
        clusters = sorted((sorted(ids) for ids in groups.values()), key=lambda ids: ids[0])
        return {"canonical_ids": [ids[0] for ids in clusters], "clusters": clusters,
                "duplicate_count": len(data["documents"]) - len(clusters)}
    if family == "retrieval":
        query = set(tokens(data["query"]))
        scores = {doc["id"]: sum(count for word, count in Counter(tokens(doc["text"])).items() if word in query)
                  for doc in data["documents"]}
        ranked = sorted((key for key in scores if scores[key] > 0), key=lambda key: (-scores[key], key))
        return {"ranked_ids": ranked[:data["k"]], "overlap_scores": dict(sorted(scores.items()))}
    raise ValueError("Unknown benchmark family")


def strict_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON field")
            result[key] = value
        return result
    def invalid(_):
        raise ValueError("Non-finite JSON number")
    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid)


def equal(left, right):
    """JSON equality with strict types; bool must not count as integer one."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(equal(left[k], right[k]) for k in right)
    if isinstance(left, list):
        return len(left) == len(right) and all(equal(a, b) for a, b in zip(left, right))
    return left == right


def grade(text, expected):
    try:
        actual = strict_json(text)
        if not isinstance(actual, dict):
            raise ValueError("Expected an object")
    except (ValueError, TypeError, RecursionError):
        return {"valid_json": False, "exact_match": False, "field_score": 0.0, "correct_fields": []}
    correct = [key for key in expected if key in actual and equal(actual[key], expected[key])]
    # Extra output fields count as incorrect fields as well as failing exact match.
    denominator = len(set(expected) | set(actual))
    return {"valid_json": True, "exact_match": equal(actual, expected),
            "field_score": len(correct) / denominator if denominator else 1.0, "correct_fields": correct}


def load_dataset(directory):
    directory = Path(directory)
    cases = [strict_json(line) for line in (directory / "test.jsonl").read_text().splitlines() if line.strip()]
    return cases, strict_json((directory / "gold.json").read_text())
