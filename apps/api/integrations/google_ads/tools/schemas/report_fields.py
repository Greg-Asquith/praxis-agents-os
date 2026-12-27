# apps/api/integrations/google_ads/tools/schemas/report_fields.py

"""Result contracts for Google Ads report-field discovery."""

from typing import Annotated

from pydantic import Field

from integrations.google_ads.operations.get_report_field import REPORT_FIELD_BATCH_LIMIT
from services.integrations.context.results import (
    IntegrationFanOutEntry,
    IntegrationFanOutOutput,
)

from .base import GoogleAdsStrictModel

type GoogleAdsFieldNames = list[str]


class GoogleAdsReportFieldSummary(GoogleAdsStrictModel):
    name: str
    category: str
    data_type: str
    selectable: bool
    filterable: bool
    sortable: bool
    is_repeated: bool


class GoogleAdsReportFieldList(GoogleAdsStrictModel):
    api_version: str
    resource: str
    search_matched: bool
    attribute_resources: GoogleAdsFieldNames
    attribute_resource_count: int = Field(ge=0)
    metrics: GoogleAdsFieldNames
    metric_count: int = Field(ge=0)
    segments: GoogleAdsFieldNames
    segment_count: int = Field(ge=0)
    compatibility_truncated: bool
    fields: list[GoogleAdsReportFieldSummary]
    field_count: int = Field(ge=0)
    truncated: bool


class GoogleAdsReportFieldDetail(GoogleAdsReportFieldSummary):
    type_url: str | None
    enum_values: list[str]
    selectable_with: list[str]
    attribute_resources: list[str]
    metrics: list[str]
    segments: list[str]


class GoogleAdsReportFieldDetails(GoogleAdsStrictModel):
    api_version: str
    fields: Annotated[list[GoogleAdsReportFieldDetail], Field(max_length=REPORT_FIELD_BATCH_LIMIT)]
    missing: Annotated[list[str], Field(max_length=REPORT_FIELD_BATCH_LIMIT)]


class GoogleAdsReportFieldListEntry(IntegrationFanOutEntry):
    data: GoogleAdsReportFieldList | None = None


class GoogleAdsListReportFieldsOutput(IntegrationFanOutOutput):
    results: list[GoogleAdsReportFieldListEntry]


class GoogleAdsReportFieldDetailsEntry(IntegrationFanOutEntry):
    data: GoogleAdsReportFieldDetails | None = None


class GoogleAdsGetReportFieldOutput(IntegrationFanOutOutput):
    results: list[GoogleAdsReportFieldDetailsEntry]
