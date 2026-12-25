import django_filters as filters
from django.db import models
from django_filters import rest_framework as drf_filters


def person(field_name):
    """A person filter that never validates membership: an id nobody holds filters to an empty page, not a 400,
    so a collection an external auditor can read does not reveal which accounts exist."""
    return filters.NumberFilter(field_name=field_name)


class IdFilterSet(drf_filters.FilterSet):
    """A filter on a relation takes a plain id and never checks that the row exists. The stock filter answers 400 for an
    id that is not there and an empty page for one the caller may not see, which tells the two apart; a number filter
    answers both with the empty page."""

    @classmethod
    def filter_for_field(cls, field, field_name, lookup_expr=None):
        if isinstance(field, models.ForeignKey) and lookup_expr in (None, "exact"):
            return filters.NumberFilter(field_name=field_name, lookup_expr="exact")
        return super().filter_for_field(field, field_name, lookup_expr)


class IdFilterBackend(drf_filters.DjangoFilterBackend):
    """The filter backend for every list: ``filterset_fields`` build on ``IdFilterSet``."""

    filterset_base = IdFilterSet
