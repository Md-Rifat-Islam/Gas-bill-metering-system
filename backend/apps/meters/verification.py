"""Checks used to verify meter readings entered by billing staff."""
from django.db.models import (
    Count, DecimalField, Exists, ExpressionWrapper, F, IntegerField, OuterRef, Subquery,
)
from django.db.models.functions import TruncMonth
from rest_framework import filters, generics, serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated

from core.permissions import MeterPermission
from .models import Meter, MeterReading


def with_checks(qs):
    """Adds usage_value and month_count (readings of this meter in that month)."""
    same_month = (
        MeterReading.objects
        .annotate(ms=TruncMonth('reading_date'))
        .filter(meter=OuterRef('meter'), ms=OuterRef('month_start'))
        .order_by()                 # default ordering would break the grouping
        .values('meter')
        .annotate(c=Count('id'))
        .values('c')
    )
    return qs.annotate(
        usage_value=ExpressionWrapper(
            F('current_reading') - F('previous_reading'),
            output_field=DecimalField(max_digits=11, decimal_places=3),
        ),
        month_start=TruncMonth('reading_date'),
    ).annotate(month_count=Subquery(same_month, output_field=IntegerField()))


class MissingReadingSerializer(serializers.ModelSerializer):
    unit_no = serializers.CharField(source='unit.unit_no', read_only=True)
    building_name = serializers.CharField(source='unit.building.name', read_only=True)
    allottee_name = serializers.CharField(source='unit.allottee.name', read_only=True, default='')
    last_date = serializers.DateField(read_only=True)
    last_value = serializers.DecimalField(max_digits=10, decimal_places=3, read_only=True)

    class Meta:
        model = Meter
        fields = ['id', 'meter_no', 'unit_no', 'building_name', 'allottee_name',
                  'last_date', 'last_value']


class MissingReadingListView(generics.ListAPIView):
    """
    GET /api/v1/meters/readings/missing/?month=&year=&project=&building=&search=
    Meters of Active units with no reading in that month.
    """
    serializer_class = MissingReadingSerializer
    permission_classes = [IsAuthenticated, MeterPermission]
    filter_backends = [filters.SearchFilter]
    search_fields = ['meter_no', 'unit__unit_no', 'unit__allottee__name', 'unit__building__name']

    def get_queryset(self):
        params = self.request.query_params
        try:
            month, year = int(params['month']), int(params['year'])
            project = int(params.get('project') or 0)
            building = int(params.get('building') or 0)
        except (KeyError, ValueError):
            raise ValidationError('month and year are required numbers.')

        in_month = MeterReading.objects.filter(
            meter=OuterRef('pk'), reading_date__year=year, reading_date__month=month,
        )
        latest = MeterReading.objects.filter(meter=OuterRef('pk')).order_by('-reading_date', '-created_at')
        qs = (
            Meter.objects
            .filter(~Exists(in_month), unit__status='Active')
            .select_related('unit__building', 'unit__allottee')
            .annotate(
                last_date=Subquery(latest.values('reading_date')[:1]),
                last_value=Subquery(latest.values('current_reading')[:1]),
            )
            .order_by('unit__building__name', 'unit__floor_no', 'unit__unit_no')
        )
        if project:
            qs = qs.filter(unit__building__project_id=project)
        if building:
            qs = qs.filter(unit__building_id=building)
        return qs
