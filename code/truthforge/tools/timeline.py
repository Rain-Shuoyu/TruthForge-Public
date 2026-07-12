"""Deterministic timeline extraction and conflict detection."""

from __future__ import annotations

import re
from datetime import date

from truthforge.models.domain import Evidence, TimelineConflict, TimelineEvent

_DATE_PATTERN = re.compile(r"(?<!\d)(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})(?:日)?")
_EVENT_DATE_PATTERN = re.compile(
    r"(?:发生于|发生日期|报道发布于|报道日期为|转发日期为|发布于|日期为)\s*"
    r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})(?:日)?"
)


class TimelineTool:
    def extract_events(self, evidence_pool: list[Evidence]) -> list[TimelineEvent]:
        events: list[TimelineEvent] = []
        for evidence in evidence_pool:
            match = _DATE_PATTERN.search(evidence.date or "")
            if match is None:
                match = _EVENT_DATE_PATTERN.search(evidence.quote)
            parsed = self._parse_date(match) if match else None
            events.append(
                TimelineEvent(
                    id=f"event_{evidence.id}",
                    claim_id=evidence.claim_id,
                    evidence_id=evidence.id,
                    event=f"证据 {evidence.id} 的发布日期或文本日期",
                    date=parsed.isoformat() if parsed else None,
                    date_confidence="high" if parsed else "unknown",
                )
            )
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
            known_dates = [event for event in claim_events if event.date]
            if len(known_dates) < 2:
                continue
            parsed_dates = [(event, date.fromisoformat(event.date)) for event in known_dates]
            earliest = min(parsed_dates, key=lambda pair: pair[1])
            latest = max(parsed_dates, key=lambda pair: pair[1])
            if (latest[1] - earliest[1]).days > 365:
                if claim_text and not any(
                    word in claim_text for word in ("今天", "刚刚", "最新", "去年")
                ):
                    continue
                severity = (
                    "high"
                    if any(word in claim_text for word in ("今天", "刚刚", "最新"))
                    else "medium"
                )
                conflicts.append(
                    TimelineConflict(
                        id=f"timeline_gap_{claim_id}",
                        claim_id=claim_id,
                        conflict_type="old_news_repost",
                        description=(
                            f"同一主张的可识别日期跨度超过一年（{earliest[1]} 至 {latest[1]}），"
                            "需核查是否为旧闻新传，而非将转发时间当作发生时间。"
                        ),
                        severity=severity,
                        related_event_ids=[earliest[0].id, latest[0].id],
                    )
                )
        return conflicts

    @staticmethod
    def _parse_date(match: re.Match[str] | None) -> date | None:
        if not match:
            return None
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
