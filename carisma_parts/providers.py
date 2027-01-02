from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable

from .matching import evaluate_applicability, profile_signature
from .models import CarProfile, FitStatus, Group, Part, PartMatch

_STATUS_ORDER = {
    FitStatus.FIT_CONFIRMED: 0,
    FitStatus.FIT_CHECK: 1,
    FitStatus.NOT_FIT: 2,
}


class CatalogProvider(ABC):
    @abstractmethod
    def list_groups(self, profile: CarProfile) -> list[Group]:
        raise NotImplementedError

    @abstractmethod
    def list_parts(
        self,
        profile: CarProfile,
        group_code: str | None = None,
        *,
        include_not_fit: bool = False,
    ) -> list[PartMatch]:
        raise NotImplementedError


class InMemoryCatalogProvider(CatalogProvider):
    def __init__(self, groups: Iterable[Group], parts: Iterable[Part]) -> None:
        self._groups = {g.code: g for g in groups}
        self._parts = {p.id: p for p in parts}

    def list_groups(self, profile: CarProfile) -> list[Group]:
        return sorted(self._groups.values(), key=lambda g: (g.sort_order, g.code))

    def list_parts(
        self,
        profile: CarProfile,
        group_code: str | None = None,
        *,
        include_not_fit: bool = False,
    ) -> list[PartMatch]:
        group_rank = {code: g.sort_order for code, g in self._groups.items()}
        profile_key = profile_signature(profile)
        matches: list[PartMatch] = []

        for part in self._parts.values():
            if group_code is not None and part.group_code != group_code:
                continue
            check = evaluate_applicability(
                part.applicability,
                profile,
                group_code=part.group_code,
            )
            if check.status == FitStatus.NOT_FIT and not include_not_fit:
                continue
            on_other_profile = bool(part.verified_profile_key) and part.verified_profile_key != profile_key
            matches.append(
                PartMatch(
                    part=part,
                    status=check.status,
                    reasons=check.reasons,
                    verified_on_other_profile=on_other_profile,
                    how_to_check_on_car=part.applicability.how_to_check_on_car,
                )
            )

        matches.sort(
            key=lambda m: (
                group_rank.get(m.part.group_code, 999),
                _STATUS_ORDER[m.status],
                m.part.title.lower(),
            )
        )
        return matches


class MockCatalogProvider(InMemoryCatalogProvider):
    pass
