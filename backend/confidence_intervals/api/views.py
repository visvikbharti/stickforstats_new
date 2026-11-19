from rest_framework import viewsets, status, permissions
from core.guardian import scope as guardian_scope
from rest_framework.response import Response

from django.shortcuts import get_object_or_404

from ..models import ConfidenceIntervalProject, IntervalData, IntervalResult, SimulationResult, EducationalResource
from .serializers import (
    ConfidenceIntervalProjectSerializer,
    IntervalDataSerializer,
    IntervalResultSerializer,
    SimulationResultSerializer,
    EducationalResourceSerializer,
)


class ConfidenceIntervalProjectViewSet(viewsets.ModelViewSet):
    serializer_class = ConfidenceIntervalProjectSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return ConfidenceIntervalProject.objects.filter(user=self.request.user)

    def create(self, request, *args, **kwargs):
        # Add the user to the request data
        mutable_data = request.data.copy()
        mutable_data["user"] = request.user.id
        serializer = self.get_serializer(data=mutable_data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class IntervalDataViewSet(viewsets.ModelViewSet):
    serializer_class = IntervalDataSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return IntervalData.objects.filter(project__user=self.request.user)

    def perform_create(self, serializer):
        project = get_object_or_404(
            ConfidenceIntervalProject, id=self.request.data.get("project"), user=self.request.user
        )
        serializer.save(project=project)


class IntervalResultViewSet(guardian_scope.NotAssessedByGuardianMixin, viewsets.ModelViewSet):
    guardian_analysis = "confidence_interval"

    serializer_class = IntervalResultSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return IntervalResult.objects.filter(project__user=self.request.user)


class SimulationResultViewSet(viewsets.ModelViewSet):
    serializer_class = SimulationResultSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return SimulationResult.objects.filter(project__user=self.request.user)


class EducationalResourceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = EducationalResourceSerializer
    queryset = EducationalResource.objects.all()

    def get_queryset(self):
        queryset = EducationalResource.objects.all()

        # Handle case-studies endpoint by filtering for EXAMPLE content type in APPLICATIONS category
        if self.basename == "ci-case-studies":
            return queryset.filter(content_type="EXAMPLE", category="APPLICATIONS").order_by("order", "title")

        # Support for both 'category' and 'section' parameters (section is an alias for category)
        category = self.request.query_params.get("category")
        section = self.request.query_params.get("section")

        filter_value = category or section
        if filter_value:
            queryset = queryset.filter(category=filter_value)

        return queryset.order_by("category", "order")
