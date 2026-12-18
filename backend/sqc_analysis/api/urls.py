"""
URL routing for SQC Analysis API.

This module defines the URL patterns for the SQC Analysis API endpoints.
"""

from django.urls import path

from sqc_analysis.api.views import (
    QuickControlChartView,
    QuickProcessCapabilityView,
    QuickAcceptanceSamplingView,
    QuickMSAView,
    SQCSimulationView,
    SQCDemoDataView,
)

app_name = "sqc_analysis"

urlpatterns = [
    path("quick-control-chart/", QuickControlChartView.as_view(), name="quick-control-chart"),
    path("quick-capability/", QuickProcessCapabilityView.as_view(), name="quick-capability"),
    path("quick-sampling/", QuickAcceptanceSamplingView.as_view(), name="quick-sampling"),
    path("quick-msa/", QuickMSAView.as_view(), name="quick-msa"),
    path("simulation/", SQCSimulationView.as_view(), name="simulation"),
    path("demo/", SQCDemoDataView.as_view(), name="demo"),
]
