import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Gauge, BookOpen, Eye, X, Pencil, Trash2,
  Calendar, CalendarDays, Filter, LayoutGrid, Search,
} from 'lucide-react'
import api, { metersAPI, projectsAPI, buildingsAPI } from '@/api/client'
import { PageLoader, EmptyState, Pagination, ConfirmDialog } from '@/components/ui'
import { ReadingModal } from '@/components/meters/ReadingModal'
import { usePermissions } from '@/hooks/usePermissions'
import { useConfirm } from '@/hooks'
import { formatDate } from '@/utils/helpers'
import toast from 'react-hot-toast'

// ── Date range filter bar ─────────────────────────────────────────────────────
type DateMode = 'all' | 'month' | 'week' | 'custom'

interface DateFilter {
  mode: DateMode
  year: number
  month: number   // 1-12
  week: number
  from: string
  to: string
}

function getThisWeek() {
  const now  = new Date()
  const day  = now.getDay()
  const mon  = new Date(now); mon.setDate(now.getDate() - (day === 0 ? 6 : day - 1))
  const sun  = new Date(mon); sun.setDate(mon.getDate() + 6)
  const fmt  = (d: Date) => d.toISOString().slice(0, 10)
  return { from: fmt(mon), to: fmt(sun) }
}

function DateFilterBar({ value, onChange }: { value: DateFilter; onChange: (v: DateFilter) => void }) {
  const now   = new Date()
  const MODES: { key: DateMode; label: string; icon: any }[] = [
    { key: 'all',    label: 'All Time',    icon: Filter },
    { key: 'month',  label: 'By Month',    icon: Calendar },
    { key: 'week',   label: 'This Week',   icon: CalendarDays },
    { key: 'custom', label: 'Custom Range',icon: Calendar },
  ]

  return (
    <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-3 mb-6 p-3 sm:p-4 bg-white rounded-2xl border border-surface-100 shadow-card">
      {/* Mode selector — horizontally scrollable on narrow screens instead of wrapping/crushing */}
      <div className="flex gap-1 bg-surface-100 rounded-xl p-1 overflow-x-auto max-w-full">
        {MODES.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => onChange({ ...value, mode: key })}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all flex items-center gap-1.5 whitespace-nowrap shrink-0 ${
              value.mode === key
                ? 'bg-white shadow-sm text-surface-900'
                : 'text-surface-500 hover:text-surface-700'
            }`}
          >
            <Icon className="w-3.5 h-3.5" />
            {label}
          </button>
        ))}
      </div>

      {/* Month picker */}
      {value.mode === 'month' && (
        <div className="flex items-center gap-2 flex-wrap">
          <select
            value={value.month}
            aria-label="Select month"
            onChange={e => onChange({ ...value, month: Number(e.target.value) })}
            className="input !py-1.5 !text-sm w-full sm:w-auto sm:max-w-[130px]"
          >
            {['January','February','March','April','May','June',
              'July','August','September','October','November','December'
            ].map((m, i) => (
              <option key={i} value={i + 1}>{m}</option>
            ))}
          </select>
          <select
            value={value.year}
            aria-label="Select year"
            onChange={e => onChange({ ...value, year: Number(e.target.value) })}
            className="input !py-1.5 !text-sm w-full sm:w-auto sm:max-w-[100px]"
          >
            {Array.from({ length: 5 }, (_, i) => now.getFullYear() - i).map(y => (
              <option key={y} value={y}>{y}</option>
            ))}
          </select>
        </div>
      )}

      {/* Custom range */}
      {value.mode === 'custom' && (
        <div className="flex items-center gap-2 flex-wrap">
          <input
            type="date"
            value={value.from}
            title="From Date"
            onChange={e => onChange({ ...value, from: e.target.value })}
            className="input !py-1.5 !text-sm w-full sm:w-auto sm:max-w-[150px]"
          />
          <span className="text-surface-400 text-sm hidden sm:inline">to</span>
          <input
            type="date"
            value={value.to}
            title="To Date"
            onChange={e => onChange({ ...value, to: e.target.value })}
            className="input !py-1.5 !text-sm w-full sm:w-auto sm:max-w-[150px]"
          />
        </div>
      )}

      {value.mode === 'week' && (
        <div className="text-sm text-surface-500 font-medium">
          {getThisWeek().from} → {getThisWeek().to}
        </div>
      )}
    </div>
  )
}

// ── Search + Project filter bar ───────────────────────────────────────────────
// Separate from DateFilterBar on purpose — keeps the date-mode row focused,
// and this row's controls (free-text search, project dropdown) are simple
// enough not to need their own component beyond this function.
function SearchProjectBar({
  search, onSearchChange, projectId, onProjectChange, projects,
}: {
  search: string
  onSearchChange: (v: string) => void
  projectId: string
  onProjectChange: (v: string) => void
  projects: any[] | undefined
}) {
  return (
    <div className="flex flex-col sm:flex-row gap-3 mb-4">
      <div className="relative flex-1 sm:min-w-[220px] sm:max-w-sm">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-surface-400" />
        <input
          className="input pl-9 w-full"
          placeholder="Search meter, unit, allottee…"
          value={search}
          onChange={e => onSearchChange(e.target.value)}
          aria-label="Search readings"
          title="Search readings"
        />
      </div>
      <select
        className="input flex-1 sm:flex-none sm:max-w-[220px]"
        value={projectId}
        onChange={e => onProjectChange(e.target.value)}
        aria-label="Filter by project"
        title="Filter by project"
      >
        <option value="">All Projects</option>
        {projects?.map((p: any) => (
          <option key={p.id} value={p.id}>{p.name}</option>
        ))}
      </select>
    </div>
  )
}

// ── Photo thumbnail in table ──────────────────────────────────────────────────
function MissingTable({ data, loading, page, onPage }: {
  data: any; loading: boolean; page: number; onPage: (p: number) => void
}) {
  if (loading) return <PageLoader />
  const rows: any[] = data?.results ?? []
  return (
    <>
      <p className="text-sm text-surface-500 mb-3">
        <strong>{data?.count ?? 0}</strong> active meter(s) with no reading in this month
      </p>
      <div className="table-wrapper overflow-x-auto">
        <table className="table">
          <thead>
            <tr>
              <th>Meter No.</th><th>Unit / Allottee</th><th>Building</th>
              <th>Last Reading Date</th><th className="text-right">Last Reading</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr><td colSpan={5}>
                <EmptyState icon={BookOpen} title="Nothing missing" description="Every meter here has a reading" />
              </td></tr>
            ) : rows.map(m => (
              <tr key={m.id}>
                <td className="font-mono text-xs font-semibold">{m.meter_no}</td>
                <td>
                  <div className="font-medium text-surface-800">{m.unit_no}</div>
                  <div className="text-xs text-surface-400">{m.allottee_name || '—'}</div>
                </td>
                <td className="text-surface-500 text-sm">{m.building_name}</td>
                <td className="text-sm">{m.last_date ? formatDate(m.last_date) : 'Never'}</td>
                <td className="font-mono text-right">{m.last_value ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pagination page={page} count={data?.count || 0} onChange={onPage} />
    </>
  )
}

function PhotoThumb({ url }: { url: string | null }) {
  const [show, setShow] = useState(false)
  if (!url) return <span className="text-surface-300 text-xs">—</span>
  return (
    <>
      <button onClick={() => setShow(true)} className="group relative">
        <img src={url} alt="meter" className="w-10 h-10 rounded-lg object-cover border border-surface-200 group-hover:ring-2 ring-brand-400 transition-all" />
        <div className="absolute inset-0 bg-black/0 group-hover:bg-black/20 rounded-lg flex items-center justify-center transition-all">
          <Eye className="w-4 h-4 text-white opacity-0 group-hover:opacity-100 transition-opacity" />
        </div>
      </button>
      {show && (
        <div className="fixed inset-0 z-[100] bg-black/90 flex items-center justify-center p-4" onClick={() => setShow(false)}>
          <img src={url} alt="Meter reading" className="max-w-full max-h-full rounded-xl object-contain" />
          <button className="absolute top-4 right-4 text-white" onClick={() => setShow(false)} title="Close">
            <X className="w-8 h-8" />
          </button>
        </div>
      )}
    </>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────
// NOTE: This page previously had a "Meters" tab (list + Assign Meter) that
// duplicated meter assignment against the Units page — a unit's meter
// could be set independently in two disconnected places, which caused a
// unique-constraint error when a meter was assigned to a unit that already
// had one from the other tab. Meter assignment now lives solely on the
// Units page (one meter icon per row, handles both assign and edit). This
// page is meter READING history + recording, and now also editing/deleting
// an existing reading (Edit/Delete gated on can.editMeters / can.deleteMeters,
// which mirror the Meters module's per-role default + per-user override on
// the Staff -> Role & Permission tab / Roles & RBAC page).
//
// Search + Project filter: `search` hits the backend SearchFilter on
// MeterReadingListCreateView (meter_no, unit_no, allottee name, building
// name). `project` maps straight onto MeterReadingFilter.project
// (meter__unit__building__project__id) — no backend change needed there,
// it already existed, it just wasn't wired up on this page yet.
export default function MetersPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { can } = usePermissions()
  const { confirmState, confirm, handleClose } = useConfirm()

  const [page, setPage] = useState(1)
  const [readingModal, setReadingModal] = useState(false)
  const [editingReading, setEditingReading] = useState<any | null>(null)
  const [search, setSearch] = useState('')
  const [projectFilter, setProjectFilter] = useState('')
  const [buildingFilter, setBuildingFilter] = useState('')
  // '' | zero | lt | gt | between | multiple | missing
  const [check, setCheck] = useState('')
  const [valueA, setValueA] = useState('')
  const [valueB, setValueB] = useState('')

  const now = new Date()
  const [dateFilter, setDateFilter] = useState<DateFilter>({
    mode:  'month',
    year:  now.getFullYear(),
    month: now.getMonth() + 1,
    week:  0,
    from:  '',
    to:    '',
  })

  // Build query params from date filter + search + project
  const readingParams = (): Record<string, string | number> => {
    const p: Record<string, string | number> = { page }
    if (search) p.search = search
    if (projectFilter) p.project = projectFilter
    if (buildingFilter) p.building = buildingFilter
    if (check === 'zero') p.usage_eq = 0
    if (check === 'lt' && valueA !== '') p.usage_lt = valueA
    if (check === 'gt' && valueA !== '') p.usage_gt = valueA
    if (check === 'between') {
      if (valueA !== '') p.usage_gte = valueA
      if (valueB !== '') p.usage_lte = valueB
    }
    if (check === 'multiple') {
      p.multiple = 'true'
      p.ordering = 'meter__meter_no,-reading_date'   // keeps duplicates together
    }
    switch (dateFilter.mode) {
      case 'month':
        p.month = dateFilter.month
        p.year  = dateFilter.year
        break
      case 'week': {
        const w = getThisWeek()
        p.date_from = w.from
        p.date_to   = w.to
        break
      }
      case 'custom':
        if (dateFilter.from) p.date_from = dateFilter.from
        if (dateFilter.to)   p.date_to   = dateFilter.to
        break
    }
    return p
  }

  const { data: readingsData, isLoading: loadingReadings } = useQuery({
    queryKey: ['meter-readings', dateFilter, page, search, projectFilter, buildingFilter, check, valueA, valueB],
    enabled: check !== 'missing',
    queryFn: () => metersAPI.readings(readingParams()).then(r => r.data),
  })

  // Key starts with 'meter-readings' so recording a reading refreshes it too.
  const { data: missingData, isLoading: loadingMissing } = useQuery({
    queryKey: ['meter-readings', 'missing', dateFilter.month, dateFilter.year, page, search, projectFilter, buildingFilter],
    queryFn: () => api.get('/meters/readings/missing/', {
      params: {
        month: dateFilter.month, year: dateFilter.year, page,
        search: search || undefined,
        project: projectFilter || undefined,
        building: buildingFilter || undefined,
      },
    }).then(r => r.data),
    enabled: check === 'missing',
  })

  // Record Reading needs a meter list to pick from — fetched here since
  // this page's own "Meters" tab (which used to provide this) is gone.
  const { data: metersData } = useQuery({
    queryKey: ['meters-all-for-reading'],
    queryFn: () => metersAPI.list({ page_size: 500 }).then(r => r.data),
  })

  // Projects + Buildings, used to drive the Project -> Building -> Meter
  // cascade in the Record Reading modal (same pattern as the Units page and
  // Quick Reading Dashboard), and now also to power the Project filter
  // dropdown above the table.
  const { data: projects } = useQuery({
    queryKey: ['projects-all'],
    queryFn: () => projectsAPI.list({ page_size: 500 }).then(r => r.data.results || r.data),
  })
  const { data: buildings } = useQuery({
    queryKey: ['buildings-all'],
    queryFn: () => buildingsAPI.list({ page_size: 200 }).then(r => r.data.results || r.data),
  })

  const deleteReading = useMutation({
    mutationFn: (id: number) => metersAPI.deleteReading(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['meter-readings'] })
      toast.success('Meter reading deleted')
    },
  })

  const handleDelete = async (r: any) => {
    const ok = await confirm(
      'Delete meter reading',
      `Delete the reading of ${r.current_reading} m³ recorded on ${formatDate(r.reading_date)} for meter ${r.meter_no}? ` +
      `This cannot be undone, and won't automatically adjust any bill already generated using this reading.`
    )
    if (ok) deleteReading.mutate(r.id)
  }

  const openCreate = () => { setEditingReading(null); setReadingModal(true) }
  const openEdit   = (r: any) => { setEditingReading(r); setReadingModal(true) }
  const closeModal = () => { setReadingModal(false); setEditingReading(null) }

  const meters   = metersData?.results   ?? []
  const readings = readingsData?.results ?? []

  const showActionsColumn = can.editMeters || can.deleteMeters

  return (
    <div>
      <div className="page-header flex-col items-stretch gap-3 sm:flex-row sm:items-center sm:gap-4">
        <div>
          <h1 className="page-title">Meter Readings</h1>
          <p className="page-subtitle">
            Reading history — assign or edit a unit's meter from the{' '}
            <button className="underline text-brand-600 hover:text-brand-700" onClick={() => navigate('/units')}>
              Units page
            </button>
          </p>
        </div>
        <div className="flex flex-col sm:flex-row gap-3 w-full sm:w-auto">
          <button className="btn-primary w-full sm:w-auto justify-center" onClick={() => navigate('/meters/quick-reading')}>
            <LayoutGrid className="w-4 h-4" /> Quick Reading Dashboard
          </button>
          <button className="btn-secondary w-full sm:w-auto justify-center" onClick={openCreate}>
            <BookOpen className="w-4 h-4" /> Record Reading
          </button>
        </div>
      </div>

      <SearchProjectBar
        search={search}
        onSearchChange={v => { setSearch(v); setPage(1) }}
        projectId={projectFilter}
        onProjectChange={v => { setProjectFilter(v); setBuildingFilter(''); setPage(1) }}
        projects={projects}
      />

      <DateFilterBar
        value={dateFilter}
        onChange={f => {
          setDateFilter(f)
          setPage(1)
          if (f.mode !== 'month' && check === 'missing') setCheck('')
        }}
      />

      <div className="flex flex-col sm:flex-row sm:flex-wrap gap-3 mb-4">
        <select
          className="input sm:max-w-[220px]"
          value={buildingFilter}
          onChange={e => { setBuildingFilter(e.target.value); setPage(1) }}
          aria-label="Filter by building"
        >
          <option value="">All Buildings</option>
          {(buildings ?? [])
            .filter((b: any) => !projectFilter || String(b.project_id) === projectFilter)
            .map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </select>
        <select
          className="input sm:max-w-[260px]"
          value={check}
          onChange={e => {
            setCheck(e.target.value)
            setPage(1)
            if (e.target.value === 'missing') setDateFilter({ ...dateFilter, mode: 'month' })
          }}
          aria-label="Verification check"
        >
          <option value="">All readings</option>
          <option value="zero">Usage is zero</option>
          <option value="lt">Usage less than…</option>
          <option value="gt">Usage greater than…</option>
          <option value="between">Usage between…</option>
          <option value="multiple">Multiple readings in a month</option>
          <option value="missing">Missing reading for the month</option>
        </select>
        {['lt', 'gt', 'between'].includes(check) && (
          <input
            type="number" step="0.001" className="input sm:max-w-[130px]"
            placeholder={check === 'between' ? 'From (m³)' : 'm³'}
            value={valueA}
            onChange={e => { setValueA(e.target.value); setPage(1) }}
          />
        )}
        {check === 'between' && (
          <input
            type="number" step="0.001" className="input sm:max-w-[130px]"
            placeholder="To (m³)"
            value={valueB}
            onChange={e => { setValueB(e.target.value); setPage(1) }}
          />
        )}
      </div>

      {check === 'missing' ? (
        <MissingTable data={missingData} loading={loadingMissing} page={page} onPage={setPage} />
      ) : loadingReadings ? <PageLoader /> : (
        <>
          {/* Horizontal scroll on narrow viewports — table keeps its columns
              instead of squashing them unreadably; user swipes to see more. */}
          <div className="table-wrapper overflow-x-auto -mx-4 px-4 sm:mx-0 sm:px-0">
            <table className="table min-w-[900px] sm:min-w-0">
              <thead>
                <tr>
                  <th>Photo</th>
                  <th>Date</th>
                  <th>Meter No.</th>
                  <th>Unit / Allottee</th>
                  <th>Building</th>
                  <th className="text-right">Previous</th>
                  <th className="text-right">Current</th>
                  <th className="text-right">Usage (m³)</th>
                  <th>Recorded By</th>
                  <th>Notes</th>
                  {showActionsColumn && <th></th>}
                </tr>
              </thead>
              <tbody>
                {readings.length === 0 ? (
                  <tr><td colSpan={showActionsColumn ? 11 : 10}>
                    <EmptyState
                      icon={BookOpen}
                      title="No readings found"
                      description="No readings match the selected filters"
                    />
                  </td></tr>
                ) : readings.map((r: any) => (
                  <tr key={r.id}>
                    <td><PhotoThumb url={r.reading_photo_url} /></td>
                    <td className="text-surface-600 text-sm font-medium">
                      {formatDate(r.reading_date)}
                      {r.month_count > 1 && (
                        <span className="badge-yellow ml-2 text-[10px]">{r.month_count}× this month</span>
                      )}
                    </td>
                    <td><span className="font-mono text-xs font-semibold">{r.meter_no}</span></td>
                    <td>
                      <div className="font-medium text-surface-800">{r.unit_no}</div>
                      <div className="text-xs text-surface-400">{r.allottee_name || '—'}</div>
                    </td>
                    <td className="text-surface-500 text-sm">{r.building_name}</td>
                    <td className="font-mono text-right text-surface-500">{r.previous_reading}</td>
                    <td className="font-mono text-right text-surface-700">{r.current_reading}</td>
                    <td className="text-right">
                      <span className="font-mono font-bold text-brand-600">{r.usage}</span>
                    </td>
                    <td className="text-surface-500 text-sm">{r.recorded_by_name || '—'}</td>
                    <td className="text-surface-400 text-sm max-w-xs truncate">{r.notes || '—'}</td>
                    {showActionsColumn && (
                      <td>
                        <div className="flex gap-1 justify-end">
                          {can.editMeters && (
                            <button
                              className="btn-ghost btn-sm"
                              title="Edit reading"
                              aria-label={`Edit reading for meter ${r.meter_no}`}
                              onClick={() => openEdit(r)}
                            >
                              <Pencil className="w-3.5 h-3.5" />
                            </button>
                          )}
                          {can.deleteMeters && (
                            <button
                              className="btn-ghost btn-sm text-danger-500 hover:bg-danger-50"
                              title="Delete reading"
                              aria-label={`Delete reading for meter ${r.meter_no}`}
                              onClick={() => handleDelete(r)}
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} count={readingsData?.count || 0} onChange={setPage} />
        </>
      )}

      <ReadingModal
        open={readingModal}
        onClose={closeModal}
        meters={meters}
        projects={projects}
        buildings={buildings}
        editReading={editingReading}
      />

      <ConfirmDialog
        open={confirmState.open}
        title={confirmState.title}
        message={confirmState.message}
        danger
        onClose={() => handleClose(false)}
        onConfirm={() => handleClose(true)}
      />
    </div>
  )
}