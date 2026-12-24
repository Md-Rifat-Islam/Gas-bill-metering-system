import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Database, Download, Loader2, CheckCircle2, XCircle, Clock, RotateCcw } from 'lucide-react'
import api, { backupsAPI } from '@/api/client'
import { PageLoader, EmptyState, Modal } from '@/components/ui'
import toast from 'react-hot-toast'

const STATUS_META: Record<string, { label: string; className: string; icon: any }> = {
  pending:   { label: 'Queued',    className: 'badge-gray',   icon: Clock },
  running:   { label: 'Running',   className: 'badge-yellow', icon: Loader2 },
  completed: { label: 'Completed', className: 'badge-green',  icon: CheckCircle2 },
  failed:    { label: 'Failed',    className: 'badge-red',    icon: XCircle },
}

function formatDateTime(iso: string) {
  return new Date(iso).toLocaleString('en-GB', {
    day: '2-digit', month: 'short', year: 'numeric',
    hour: '2-digit', minute: '2-digit',
  })
}

export default function BackupsPage() {
  const qc = useQueryClient()
  const [target, setTarget] = useState<any | null>(null)
  const [confirmText, setConfirmText] = useState('')
  const [includeMedia, setIncludeMedia] = useState(true)

  const { data: restore } = useQuery({
    queryKey: ['restore-status'],
    queryFn: () => api.get('/settings/backups/restore-status/').then(r => r.data),
    refetchInterval: (query) => {
      const state = (query.state.data as any)?.state
      return state === 'queued' || state === 'running' ? 3000 : false
    },
  })
  const restoring = restore?.state === 'queued' || restore?.state === 'running'
  // Show a finished result for 10 minutes only.
  const recent = restore?.updated && Date.now() / 1000 - restore.updated < 600

  // Once a restore ends, everything cached on screen is out of date.
  const wasRestoring = useRef(false)
  useEffect(() => {
    if (wasRestoring.current && !restoring) qc.invalidateQueries()
    wasRestoring.current = restoring
  }, [restoring, qc])

  const { data, isLoading } = useQuery({
    queryKey: ['backups'],
    queryFn: () => backupsAPI.list().then(r => r.data),
    enabled: !restoring,
    refetchInterval: (query) => {
      const raw = query.state.data as any
      const list: any[] = raw?.results ?? raw ?? []
      const hasActive = Array.isArray(list) && list.some((b) => b.status === 'pending' || b.status === 'running')
      return hasActive ? 4000 : false
    },
  })

  const backups = data?.results ?? data ?? []
  const hasActiveBackup = backups.some((b: any) => b.status === 'pending' || b.status === 'running')
  const busy = hasActiveBackup || restoring

  const trigger = useMutation({
    mutationFn: () => backupsAPI.run(),
    onSuccess: () => {
      toast.success('Backup started — this can take a few minutes')
      qc.invalidateQueries({ queryKey: ['backups'] })
    },
  })

  const startRestore = useMutation({
    mutationFn: () => api.post(`/settings/backups/${target.id}/restore/`, {
      confirm: confirmText, include_media: includeMedia,
    }),
    onSuccess: () => {
      setTarget(null)
      qc.invalidateQueries({ queryKey: ['restore-status'] })
    },
  })

  const openRestore = (b: any) => { setTarget(b); setConfirmText(''); setIncludeMedia(true) }

  const handleDownload = async (id: number) => {
    try {
      await backupsAPI.download(id)
    } catch {
      toast.error('Could not download this backup')
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Backups</h1>
          <p className="page-subtitle">
            Full database dump + meter/payment photos. Runs automatically every night, or on demand below.
          </p>
        </div>
        <button className="btn-primary" onClick={() => trigger.mutate()} disabled={trigger.isPending || busy}>
          {trigger.isPending || hasActiveBackup ? (
            <><Loader2 className="w-4 h-4 animate-spin" /> Running…</>
          ) : (
            <><Database className="w-4 h-4" /> Run Backup Now</>
          )}
        </button>
      </div>

      {(restoring || (recent && restore.state !== 'idle')) && (
        <div className={`mb-4 p-3.5 rounded-xl border text-sm flex items-center gap-2 ${
          restoring ? 'bg-warning-50 border-warning-200 text-warning-700'
          : restore.state === 'done' ? 'bg-success-50 border-success-100 text-success-700'
          : 'bg-danger-50 border-danger-200 text-danger-700'
        }`}>
          {restoring && <Loader2 className="w-4 h-4 animate-spin shrink-0" />}
          {restore.message}
        </div>
      )}

      {isLoading ? <PageLoader /> : backups.length === 0 ? (
        <EmptyState icon={Database} title="No backups yet"
          description="Run one manually, or wait for tonight's scheduled backup" />
      ) : (
        <div className="table-wrapper overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Started</th><th>Trigger</th><th>Status</th><th>Size</th><th>Triggered By</th><th></th>
              </tr>
            </thead>
            <tbody>
              {backups.map((b: any) => {
                const meta = STATUS_META[b.status] ?? STATUS_META.pending
                const StatusIcon = meta.icon
                return (
                  <tr key={b.id}>
                    <td className="text-surface-600 text-sm">{formatDateTime(b.started_at)}</td>
                    <td className="text-xs text-surface-400 capitalize">{b.trigger}</td>
                    <td>
                      <span className={`${meta.className} inline-flex items-center gap-1`}>
                        <StatusIcon className={`w-3 h-3 ${b.status === 'running' ? 'animate-spin' : ''}`} />
                        {meta.label}
                      </span>
                      {b.status === 'failed' && b.error_message && (
                        <div className="text-[11px] text-danger-500 mt-1 max-w-xs truncate" title={b.error_message}>
                          {b.error_message}
                        </div>
                      )}
                    </td>
                    <td className="font-mono text-sm text-surface-600">
                      {b.file_size_mb != null ? `${b.file_size_mb} MB` : '—'}
                    </td>
                    <td className="text-surface-600 text-sm">{b.triggered_by_name || '—'}</td>
                    <td>
                      {b.status === 'completed' && (
                        <div className="flex gap-1 justify-end">
                          <button className="btn-ghost btn-sm" onClick={() => handleDownload(b.id)}
                            title="Download backup" aria-label="Download backup">
                            <Download className="w-3.5 h-3.5" />
                          </button>
                          <button className="btn-ghost btn-sm text-danger-500" onClick={() => openRestore(b)}
                            disabled={busy} title="Restore this backup" aria-label="Restore this backup">
                            <RotateCcw className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={!!target} onClose={() => setTarget(null)} title="Restore backup" size="sm">
        {target && (
          <div className="space-y-4">
            <p className="text-sm text-danger-700 bg-danger-50 rounded-xl p-3">
              This replaces current data with the backup from <strong>{formatDateTime(target.started_at)}</strong>.
              Everything entered after that, including payments and bills, will be lost.
              A safety backup is taken first.
            </p>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={includeMedia} onChange={e => setIncludeMedia(e.target.checked)} />
              Also restore photos and payment proofs
            </label>
            <div>
              <label className="label" htmlFor="restore-confirm">Type RESTORE to confirm</label>
              <input id="restore-confirm" className="input" value={confirmText}
                onChange={e => setConfirmText(e.target.value)} autoComplete="off" />
            </div>
            <div className="flex justify-end gap-3">
              <button className="btn-secondary" onClick={() => setTarget(null)}>Cancel</button>
              <button className="btn-primary !bg-red-600 hover:!bg-red-700"
                disabled={confirmText !== 'RESTORE' || startRestore.isPending}
                onClick={() => startRestore.mutate()}>
                {startRestore.isPending ? 'Starting…' : 'Restore'}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}