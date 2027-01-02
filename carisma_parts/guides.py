from __future__ import annotations

from collections.abc import Iterable

from .matching import evaluate_applicability
from .models import CarProfile, FitStatus, Guide, GuideMatch

_STATUS_ORDER = {
    FitStatus.FIT_CONFIRMED: 0,
    FitStatus.FIT_CHECK: 1,
    FitStatus.NOT_FIT: 2,
}


class GuideStore:
    def __init__(self, guides: Iterable[Guide]) -> None:
        self._guides = list(guides)
        self._by_id = {g.id: g for g in self._guides}

    def get_guide(self, guide_id: str) -> Guide | None:
        return self._by_id.get(guide_id)

    def list_guides(
        self,
        profile: CarProfile,
        *,
        group_code: str | None = None,
        include_not_fit: bool = False,
    ) -> list[GuideMatch]:
        matches: list[GuideMatch] = []
        for guide in self._guides:
            if group_code is not None and guide.group_code != group_code:
                continue
            check = evaluate_applicability(
                guide.applicability,
                profile,
                group_code=guide.group_code,
            )
            if check.status == FitStatus.NOT_FIT and not include_not_fit:
                continue
            matches.append(GuideMatch(guide=guide, status=check.status, reasons=check.reasons))
        matches.sort(key=lambda m: (_STATUS_ORDER[m.status], m.guide.title.lower()))
        return matches
