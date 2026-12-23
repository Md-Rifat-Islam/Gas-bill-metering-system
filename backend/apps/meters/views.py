from rest_framework import generics, filters
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.views import APIView
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django_filters import rest_framework as df
from django.db.models import Q
from django.utils import timezone

from .models import Meter, MeterReading
from .verification import with_checks
from .serializers import MeterSerializer, MeterReadingSerializer, MeterCardSerializer
from core.permissions import MeterPermission, QuickReadingPermission
from apps.billing.models import Bill
from apps.audit.utils import log_action


class MeterListCreateView(generics.ListCreateAPIView):
    queryset           = Meter.objects.all().select_related('unit__building__project', 'unit__allottee')
    serializer_class   = MeterSerializer
    permission_classes = [IsAuthenticated, MeterPermission]
    filter_backends    = [filters.SearchFilter, DjangoFilterBackend]
    search_fields      = ['meter_no', 'barcode', 'unit__unit_no', 'unit__allottee__name']
    filterset_fields   = ['unit__building', 'unit__building__project']


class MeterDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset           = Meter.objects.all()
    serializer_class   = MeterSerializer
    permission_classes = [IsAuthenticated, MeterPermission]


# ── Date-range filter for readings ────────────────────────────────────────────
class MeterReadingFilter(df.FilterSet):
    date_from  = df.DateFilter(field_name='reading_date', lookup_expr='gte')
    date_to    = df.DateFilter(field_name='reading_date', lookup_expr='lte')
    month      = df.NumberFilter(field_name='reading_date', lookup_expr='month')
    year       = df.NumberFilter(field_name='reading_date', lookup_expr='year')
    week       = df.NumberFilter(field_name='reading_date', lookup_expr='week')
    meter      = df.NumberFilter(field_name='meter__id')
    building   = df.NumberFilter(field_name='meter__unit__building__id')
    project    = df.NumberFilter(field_name='meter__unit__building__project__id')
    # Verification checks (annotations come from with_checks)
    usage_eq   = df.NumberFilter(field_name='usage_value', lookup_expr='exact')
    usage_lt   = df.NumberFilter(field_name='usage_value', lookup_expr='lt')
    usage_gt   = df.NumberFilter(field_name='usage_value', lookup_expr='gt')
    usage_gte  = df.NumberFilter(field_name='usage_value', lookup_expr='gte')
    usage_lte  = df.NumberFilter(field_name='usage_value', lookup_expr='lte')
    multiple   = df.BooleanFilter(method='filter_multiple')

    def filter_multiple(self, queryset, name, value):
        return queryset.filter(month_count__gt=1) if value else queryset

    class Meta:
        model   = MeterReading
        fields  = ['meter', 'building', 'project', 'date_from', 'date_to', 'month', 'year', 'week']


class MeterReadingListCreateView(generics.ListCreateAPIView):
    queryset           = MeterReading.objects.all().select_related(
        'meter__unit__building__project', 'meter__unit__allottee', 'recorded_by'
    )
    serializer_class   = MeterReadingSerializer
    permission_classes = [IsAuthenticated, MeterPermission]
    parser_classes     = [MultiPartParser, FormParser, JSONParser]   # needed for photo upload
    # THE FIX: added filters.SearchFilter + search_fields so the Meter
    # Readings page can search by meter no / unit no / allottee / building
    # name, in addition to the date-range + project/building/meter filters
    # already provided by MeterReadingFilter below.
    filter_backends    = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class    = MeterReadingFilter
    search_fields      = [
        'meter__meter_no', 'meter__unit__unit_no',
        'meter__unit__allottee__name', 'meter__unit__building__name',
    ]
    ordering_fields    = ['reading_date', 'created_at', 'meter__meter_no']
    ordering           = ['-reading_date']

    def get_queryset(self):
        return with_checks(super().get_queryset())

    def perform_create(self, serializer):
        reading = serializer.save()
        log_action(
            self.request.user, 'meter_readings', reading.id, 'CREATE',
            None,
            MeterReadingSerializer(reading, context=self.get_serializer_context()).data,
        )


class MeterReadingDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Reading edit/delete. Permission (edit -> can_edit, delete -> can_delete)
    is already enforced by MeterPermission, including any per-user override
    set on the Staff -> Role & Permission tab — nothing extra needed there.

    THE FIX: this view previously did no audit logging at all, unlike every
    other module (Bill, Staff, etc.), so an edited/deleted reading left no
    trace of who changed it or what the prior values were. perform_update /
    perform_destroy below bring it in line with the rest of the system.

    NOTE: a MeterReading has no direct FK from Bill (Bill stores its own
    previous/current reading snapshot at creation time), so editing or
    deleting a reading here does NOT retroactively touch any bill already
    generated from it. If a reading tied to an already-billed month needs
    correction, the corresponding bill may need a manual adjustment too —
    this is a known limitation, not something this endpoint resolves.
    """
    queryset           = MeterReading.objects.all().select_related(
        'meter__unit__building__project', 'recorded_by'
    )
    serializer_class   = MeterReadingSerializer
    permission_classes = [IsAuthenticated, MeterPermission]
    parser_classes     = [MultiPartParser, FormParser, JSONParser]

    def perform_update(self, serializer):
        # Snapshot BEFORE .save() — serializer.instance is the same object
        # that update() mutates in place, so it must be serialized first.
        old_data = MeterReadingSerializer(serializer.instance, context=self.get_serializer_context()).data
        reading = serializer.save()
        new_data = MeterReadingSerializer(reading, context=self.get_serializer_context()).data
        log_action(self.request.user, 'meter_readings', reading.id, 'UPDATE', old_data, new_data)

    def perform_destroy(self, instance):
        old_data = MeterReadingSerializer(instance, context=self.get_serializer_context()).data
        record_id = instance.id
        instance.delete()
        log_action(self.request.user, 'meter_readings', record_id, 'DELETE', old_data, None)


# ── Quick Reading Dashboard ────────────────────────────────────────────────────
# Returns every meter in a building as a pre-joined "card" payload: unit,
# allottee, latest reading, computed reading/billing status. Built with two
# extra bulk queries (latest readings, current-month bills) instead of N+1
# per-meter queries, then joined in Python — safe for the hundreds-of-meters
# scale this feature targets. Not paginated on purpose: the grid needs the
# full building in one shot.
#
# Uses QuickReadingPermission (module='quick_reading') rather than
# MeterPermission — this is a distinct, override-able capability from
# general Meters access, per the Role & Permission tab's "Quick Reading"
# row. A user can be granted/denied this specific workflow independently
# of whether they can view/edit meters generally.
class MeterQuickDashboardView(generics.ListAPIView):
    serializer_class   = MeterCardSerializer
    permission_classes = [IsAuthenticated, QuickReadingPermission]
    filter_backends    = [filters.SearchFilter]
    search_fields      = ['meter_no', 'barcode', 'unit__unit_no', 'unit__allottee__name']
    pagination_class   = None

    def get_queryset(self):
        qs = Meter.objects.all().select_related(
            'unit', 'unit__building', 'unit__building__project', 'unit__allottee'
        )
        building_id = self.request.query_params.get('building_id')
        project_id  = self.request.query_params.get('project_id')
        if building_id:
            qs = qs.filter(unit__building_id=building_id)
        if project_id:
            qs = qs.filter(unit__building__project_id=project_id)
        return qs.order_by('unit__building__name', 'unit__floor_no', 'unit__unit_no')

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        meters = list(queryset)
        meter_ids = [m.id for m in meters]
        unit_ids  = [m.unit_id for m in meters]

        # Latest reading per meter — one query, reduced in Python.
        readings = (
            MeterReading.objects
            .filter(meter_id__in=meter_ids)
            .order_by('meter_id', '-reading_date', '-created_at')
        )
        latest_by_meter = {}
        for r in readings:
            if r.meter_id not in latest_by_meter:
                latest_by_meter[r.meter_id] = r

        # Current-month bill per unit — one query.
        today = timezone.now().date()
        month_start = today.replace(day=1)
        bills = Bill.objects.filter(unit_id__in=unit_ids, billing_month=month_start)
        bill_by_unit = {b.unit_id: b for b in bills}

        context = self.get_serializer_context()
        context.update({
            'latest_by_meter': latest_by_meter,
            'bill_by_unit': bill_by_unit,
            'month_start': month_start,
        })

        serializer = self.get_serializer(meters, many=True, context=context)
        data = serializer.data

        status_param = request.query_params.get('status')
        if status_param:
            data = [d for d in data if d['reading_status'].lower() == status_param.lower()]

        return Response({'count': len(data), 'results': data})


# ── Barcode / QR lookup ────────────────────────────────────────────────────────
class MeterBarcodeLookupView(APIView):
    """
    Resolves a scanned barcode/QR payload to a meter + full billing context
    in one call. Falls back to matching on meter_no so meters without a
    printed barcode can still be scanned via a QR that just encodes the
    meter number.

    Same permission as the Quick Reading Dashboard (QuickReadingPermission)
    since barcode scan-to-select is part of that same workflow.
    """
    permission_classes = [IsAuthenticated, QuickReadingPermission]

    def get(self, request):
        code = (request.query_params.get('code') or '').strip()
        if not code:
            return Response({'detail': 'Barcode/QR code is required.', 'code': 'MISSING_CODE'}, status=400)

        meter = Meter.objects.select_related(
            'unit', 'unit__building', 'unit__building__project', 'unit__allottee'
        ).filter(Q(barcode=code) | Q(meter_no=code)).first()

        if not meter:
            return Response({'detail': 'No meter found for this barcode.', 'code': 'NOT_FOUND'}, status=404)

        if meter.unit.status != 'Active':
            return Response({
                'detail': f'Meter {meter.meter_no} belongs to an inactive unit.',
                'code': 'INACTIVE',
            }, status=400)

        today = timezone.now().date()
        month_start = today.replace(day=1)

        latest_reading = (
            MeterReading.objects.filter(meter=meter)
            .order_by('-reading_date', '-created_at')
            .first()
        )
        already_today     = bool(latest_reading and latest_reading.reading_date == today)
        already_this_month = bool(latest_reading and latest_reading.reading_date >= month_start)
        bill = Bill.objects.filter(unit=meter.unit, billing_month=month_start).first()

        warnings = []
        if already_today:
            warnings.append('A reading was already recorded for this meter today.')
        elif already_this_month:
            warnings.append('This meter already has a reading recorded this billing month.')
        if bill:
            warnings.append('This unit has already been billed for the current month.')

        data = MeterCardSerializer(meter, context={
            'latest_by_meter': {meter.id: latest_reading} if latest_reading else {},
            'bill_by_unit': {meter.unit_id: bill} if bill else {},
            'month_start': month_start,
        }).data
        data['warnings'] = warnings
        return Response(data)