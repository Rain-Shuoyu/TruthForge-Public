"""Deterministic text embeddings and topical admission for local retrieval."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass

DIMENSIONS = 384
_TOKEN_PATTERN = re.compile(r"[a-z0-9_]+|[一-鿿]+", re.IGNORECASE)
_CHINESE_RUN_PATTERN = re.compile(r"[一-鿿]+")

_TOPIC_ALIASES = (
    ("手机", "iphone", "smartphone", "phone", "galaxy", "pixel", "mobile device"),
    ("充电", "充满", "charger", "charging", "charge", "adapter"),
    ("电池", "锂电", "锂离子", "battery", "lithium"),
    ("爆炸", "起火", "过热", "fire", "overheat", "hazard"),
    ("损坏", "鼓包", "damaged", "swollen", "damaged battery"),
    ("二维码", "扫码", "qr code", "qr", "scan"),
    ("转走", "自动转走", "银行卡", "资金", "steal", "bank", "money", "funds", "account", "transfer"),
    ("米", "大米", "稻米", "rice"),
    ("塑料", "plastic"),
    ("食品", "食品安全", "food", "food safety"),
    ("安全事故", "事故", "incident", "safety incident", "source"),
    ("2023", "2025", "事件", "news", "historical", "old news"),
    ("今天", "刚刚", "最新", "currently", "today", "latest", "recent"),
    ("报道", "日期", "去年", "旧闻", "report", "published", "publication", "date", "repost"),
)
_COMMON_TOKENS = {
    "一个",
    "一些",
    "什么",
    "可以",
    "是否",
    "真的",
    "这是",
    "这个",
    "那个",
    "一定",
    "定会",
    "会爆",
    "都是",
    "做的",
    "怎么",
    "我们",
    "没有",
    "有关",
    "网传",
    "听说",
    "请核",
    "核查",
    "真假",
    "今天",
    "刚刚",
    "目前",
    "吗",
    "的",
    "是",
    "了",
    "and",
    "are",
    "but",
    "for",
    "from",
    "have",
    "into",
    "that",
    "the",
    "this",
    "was",
    "with",
}
_FUNCTION_CHARS = frozenset("的是了在和与或但也都把被将对从到给让吗呢啊呀")


@dataclass(frozen=True)
class TopicMatch:
    admitted: bool
    directness: float
    reason: str


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for match in _TOKEN_PATTERN.findall(text.lower()):
        if match and "一" <= match[0] <= "鿿":
            tokens.extend(match)
            tokens.extend(match[index : index + 2] for index in range(len(match) - 1))
        else:
            tokens.append(match)
    return tokens


def embed(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for token in tokenize(text):
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest, "big") % DIMENSIONS
        vector[index] += 1.0
    norm = math.sqrt(sum(value * value for value in vector))
    return vector if norm == 0 else [value / norm for value in vector]


def cosine_relevance(distance: float | None) -> float:
    if distance is None:
        return 0.0
    return round(max(0.0, min(1.0, 1.0 - distance / 2.0)), 3)


def topic_match(query: str, text: str) -> TopicMatch:
    normalized_query = query.lower()
    normalized_text = text.lower()
    query_groups = [
        group
        for group in _TOPIC_ALIASES
        if any(alias in normalized_query for alias in group)
    ]
    matched_groups = [
        group
        for group in query_groups
        if any(alias in normalized_text for alias in group)
    ]
    required_groups = 1 if len(query_groups) == 1 else 2
    if len(matched_groups) >= required_groups:
        groups = ",".join(group[0] for group in matched_groups)
        directness = min(1.0, 0.45 + 0.15 * len(matched_groups))
        return TopicMatch(True, round(directness, 2), f"topic_groups:{groups}")
    if query_groups:
        missing = ",".join(group[0] for group in query_groups if group not in matched_groups)
        return TopicMatch(False, 0.0, f"missing_topic_groups:{missing}")

    query_anchors = _lexical_anchors(query)
    text_anchors = _lexical_anchors(text)
    shared_anchors = sorted(query_anchors & text_anchors)
    if len(shared_anchors) >= 2:
        directness = min(0.8, 0.45 + 0.1 * len(shared_anchors))
        return TopicMatch(True, round(directness, 2), f"topic_anchors:{','.join(shared_anchors[:4])}")
    return TopicMatch(False, 0.0, "no_topical_match")


def _lexical_anchors(text: str) -> set[str]:
    normalized = text.lower()
    anchors = {
        token
        for token in tokenize(normalized)
        if len(token) >= 3 and token not in _COMMON_TOKENS and not _is_chinese(token)
    }
    for match in _CHINESE_RUN_PATTERN.finditer(normalized):
        run = match.group(0)
        anchors.update(
            run[index : index + 2]
            for index in range(len(run) - 1)
            if run[index] not in _FUNCTION_CHARS and run[index + 1] not in _FUNCTION_CHARS
        )
    return anchors


def _is_chinese(token: str) -> bool:
    return bool(token) and "一" <= token[0] <= "鿿"
