"""Shared report-quality and blind-review display contract."""
from __future__ import annotations

import re

SCORE = re.compile(r"(?:[0-9]\.[0-9]|10\.0) / 10")
SCORE_FIELDS = {"quality_score", "review_score", "blind_review_score", "quality_rating", "审校评分", "盲审评分", "质量评分"}
REVIEW_FIELDS = {"review", "quality_review", "blind_review", "审校", "盲审"}
SCORE_ERROR = "REVIEW_SCORE: use one decimal on a ten-point scale, e.g. 8.5 / 10"
LEGACY = re.compile(
    r"[\u2605\u2606\u2b50\U0001f31f]|(?:[一二三四五1-5]|[1-5]\.[0-9])\s*星|[五5]\s*分制"
    r"|(?<![0-9./])[0-5](?:\.[0-9]+)?\s*[/／]\s*5(?![0-9/])"
    r"|\b(?:five|[1-5])[- ]stars?\b|\b(?:five|5)[- ]point scale\b", re.I
)
LABELED = re.compile(
    r"(?:评分|盲审|审校分数|打分|\b(?:quality|review|blind review) score|\brating)"
    r"\s*(?:为|是|[:：=])?\s*[`*]*\s*(?=[+\-0-9])", re.I
)


def valid_score(value) -> bool:
    return isinstance(value, str) and SCORE.fullmatch(value) is not None


def invalid_review(value, in_review=False) -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            if key in SCORE_FIELDS or (in_review and key in {"score", "rating", "评分"}):
                if not valid_score(child):
                    return True
            if invalid_review(child, in_review or key in REVIEW_FIELDS):
                return True
    elif isinstance(value, list):
        return any(invalid_review(item, in_review) for item in value)
    elif isinstance(value, str):
        if LEGACY.search(value):
            return True
        for label in LABELED.finditer(value):
            score = SCORE.match(value, label.end())
            if not score or re.match(r"[0-9/]|[.][0-9]", value[score.end():]):
                return True
    return False


def require_review_format(value) -> None:
    if invalid_review(value):
        raise ValueError(SCORE_ERROR)
