"""Deterministic timeline extraction and conservative conflict detection."""

from __future__ import annotations

import calendar
import re
from datetime import date

from truthforge.models.domain import (
    Evidence,
    Source,
    TemporalObservation,
    TimelineConflict,
    TimelineEvent,
)

_DATE_VALUE = r"(20\d{2})(?:[-/.年](\d{1,2})(?:[-/.月](\d{1,2})(?:日)?)?)?"
_DATE_PATTERN = re.compile(rf"(?<!\d){_DATE_VALUE}")
_TEXT_DATE_PATTERN = re.compile(
    rf"(发生于|发生日期|报道发布于|报道日期为|转发日期为|发布于|日期为)\s*{_DATE_VALUE}"
)
_TIME_SENSITIVE_WORDS = ("今天", "刚刚", "最新", "去年", "目前")


class TimelineTool:
    def extract_events(
        self,
        evidence_pool: list[Evidence],
        *,
        sources: dict[str, Source] | None = None,
    ) -> list[TimelineEvent]:
        events: list[TimelineEvent] = []
        sources = sources or {}
        for evidence in evidence_pool:
            source = sources.get(evidence.source_id)
            observations = self._observations_for(evidence, source)
            if observations:
                events.extend(self._events_from_observations(evidence, observations))
            else:
                events.append(self._legacy_event(evidence))
        return events

    def detect_conflicts(
        self,
        events: list[TimelineEvent],
        *,
        claim_texts: dict[str, str] | None = None,
    ) -> list[TimelineConflict]:
        conflicts: list[TimelineConflict] = []
        by_claim: dict[str, list[TimelineEvent]] = {}
        for event in events:
            by_claim.setdefault(event.claim_id, []).append(event)
        for claim_id, claim_events in by_claim.items():
            claim_text = (claim_texts or {}).get(claim_id, "")
            time_sensitive = not claim_text or any(word in claim_text for word in _TIME_SENSITIVE_WORDS)
            relevant = [
                event
                for event in claim_events
                if event.role in {"event", "publication", "repost"}
                and event.normalized_start
                and event.normalized_end
            ]
            if len(relevant) < 2:
                continue
            event_dates = [event for event in relevant if event.role == "event"]
            publication_dates = [
                event for event in relevant if event.role in {"publication", "repost"}
            ]
            if not event_dates:
                event_dates = [event for event in relevant if event.role == "publication"]
            if not publication_dates:
                publication_dates = relevant
            earliest_event = min(event_dates, key=lambda event: event.normalized_start or date.max)
            latest_publication = max(
                publication_dates, key=lambda event: event.normalized_end or date.min
            )
            has_repost = any(event.role == "repost" for event in publication_dates)
            gap_days = (latest_publication.normalized_end - earliest_event.normalized_start).days
            precise_pair = earliest_event.precision == latest_publication.precision == "day"
            if time_sensitive and has_repost and gap_days > 365 and precise_pair:
                conflicts.append(
                    TimelineConflict(
                        id=f"timeline_gap_{claim_id}",
                        claim_id=claim_id,
                        conflict_type="old_news_repost",
                        description=(
                            f"可追溯事件日期为 {earliest_event.date}，较晚的转载或发布时间为 "
                            f"{latest_publication.date}，两者相隔超过一年；不能将转载时间当作事件发生时间。"
                        ),
                        severity=(
                            "high"
                            if any(word in claim_text for word in ("今天", "刚刚", "最新"))
                            else "medium"
                        ),
                        certainty="confirmed",
                        related_event_ids=[earliest_event.id, latest_publication.id],
                        related_observation_ids=[
                            observation_id
                            for observation_id in (
                                earliest_event.observation_id,
                                latest_publication.observation_id,
                            )
                            if observation_id
                        ],
                    )
                )
                continue
            if time_sensitive and any(event.precision != "day" for event in relevant):
                conflicts.append(
                    TimelineConflict(
                        id=f"timeline_uncertain_{claim_id}",
                        claim_id=claim_id,
                        conflict_type="date_uncertain",
                        description="相关日期仅精确到月份、年份或未知范围，无法确认事件与传播的精确先后。",
                        severity="low",
                        certainty="unresolved",
                        related_event_ids=[event.id for event in relevant],
                        related_observation_ids=[
                            event.observation_id for event in relevant if event.observation_id
                        ],
                    )
                )
        return conflicts

    @staticmethod
    def _observations_for(
        evidence: Evidence, source: Source | None
    ) -> list[TemporalObservation]:
        if source is None:
            return []
        selected_ids = set(evidence.temporal_observation_ids)
        return [
            observation
            for observation in source.temporal_observations
            if not selected_ids or observation.id in selected_ids
        ]

    @staticmethod
    def _events_from_observations(
        evidence: Evidence, observations: list[TemporalObservation]
    ) -> list[TimelineEvent]:
        return [
            TimelineEvent(
                id=f"event_{evidence.id}_{observation.id}",
                claim_id=evidence.claim_id,
                evidence_id=evidence.id,
                source_id=evidence.source_id,
                observation_id=observation.id,
                role=observation.role,
                event=f"证据 {evidence.id} 的{TimelineTool._role_label(observation.role)}",
                date=observation.raw_value,
                normalized_start=observation.normalized_start,
                normalized_end=observation.normalized_end,
                precision=observation.precision,
                date_confidence=TimelineTool._date_confidence(observation.precision),
            )
            for observation in observations
        ]

    def _legacy_event(self, evidence: Evidence) -> TimelineEvent:
        raw_value = evidence.date
        role = "publication"
        if not raw_value:
            match = _TEXT_DATE_PATTERN.search(evidence.quote)
            if match:
                prefix = match.group(1)
                raw_value = self._date_parts_to_raw(match.group(2), match.group(3), match.group(4))
                role = "repost" if "转发" in prefix else "event" if "发生" in prefix else "publication"
            else:
                match = _DATE_PATTERN.search(evidence.quote)
                raw_value = (
                    self._date_parts_to_raw(match.group(1), match.group(2), match.group(3))
                    if match
                    else None
                )
        start, end, precision = self._parse_interval(raw_value)
        return TimelineEvent(
            id=f"event_{evidence.id}",
            claim_id=evidence.claim_id,
            evidence_id=evidence.id,
            source_id=evidence.source_id,
            role=role,
            event=f"证据 {evidence.id} 的发布日期或文本日期",
            date=raw_value,
            normalized_start=start,
            normalized_end=end,
            precision=precision,
            date_confidence=self._date_confidence(precision),
        )

    @staticmethod
    def _parse_interval(raw_value: str | None) -> tuple[date | None, date | None, str]:
        if not raw_value:
            return None, None, "unknown"
        match = _DATE_PATTERN.fullmatch(raw_value)
        if match is None:
            return None, None, "unknown"
        try:
            year = int(match.group(1))
            if match.group(2) is None:
                return date(year, 1, 1), date(year, 12, 31), "year"
            month = int(match.group(2))
            if match.group(3) is None:
                return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]), "month"
            day = int(match.group(3))
            parsed = date(year, month, day)
            return parsed, parsed, "day"
        except ValueError:
            return None, None, "unknown"

    @staticmethod
    def _date_parts_to_raw(year: str, month: str | None, day: str | None) -> str:
        if month is None:
            return year
        if day is None:
            return f"{year}-{int(month):02d}"
        return f"{year}-{int(month):02d}-{int(day):02d}"

    @staticmethod
    def _date_confidence(precision: str) -> str:
        return {"day": "high", "month": "medium", "year": "low"}.get(precision, "unknown")

    @staticmethod
    def _role_label(role: str) -> str:
        return {"event": "事件日期", "publication": "发布日期", "repost": "转载日期", "retrieval": "检索日期"}[role]
