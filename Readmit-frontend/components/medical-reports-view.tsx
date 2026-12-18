'use client'

import { useCallback, useEffect, useState } from 'react'
import { AlertCircle, Bell, CheckCircle2, Download, Eye, FileText, Search, ShieldCheck, Upload, X } from 'lucide-react'

const API = (process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')

export const DOCUMENT_CATEGORIES = [
  'Blood Test Reports',
  'CT Scan Reports',
  'MRI Reports',
  'X-Ray Reports',
  'Ultrasound Reports',
  'ECG Reports',
  'Pathology Reports',
  'Doctor Prescriptions',
  'Discharge Summaries',
  'Consultation Reports',
  'Other Medical Documents',
] as const

export type MedicalDocumentItem = {
  document_id: string
  patient_id: string
  title: string
  category: string
  hospital_lab_name?: string | null
  report_date: string
  clinical_notes?: string | null
  original_filename: string
  mime_type: string
  file_size: number
  visibility_status: 'draft' | 'published' | 'archived'
  verification_status: 'pending_review' | 'verified'
  uploaded_by: string
  uploaded_by_name?: string | null
  uploaded_at: string
  published_by?: string | null
  published_at?: string | null
}

type PatientNotificationItem = {
  notification_id: string
  message: string
  link: string
  is_read: boolean
  created_at: string
}

function getCsrfToken(): string {
  if (typeof document === 'undefined') return ''
  return (
    document.cookie
      .split('; ')
      .find((part) => part.startsWith('readmit_csrf_token='))
      ?.split('=')
      .slice(1)
      .join('=') || ''
  )
}

async function fetchJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (['POST', 'PATCH', 'PUT', 'DELETE'].includes(method)) {
    const csrf = getCsrfToken()
    if (csrf) headers.set('X-CSRF-Token', csrf)
  }
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers,
    credentials: 'include',
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(typeof err?.detail === 'string' ? err.detail : 'Request failed')
  }
  return res.json() as Promise<T>
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDate(val?: string | null): string {
  if (!val) return '—'
  const d = new Date(val)
  if (Number.isNaN(d.getTime())) return val
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

function DocumentPreviewModal({
  doc,
  onClose,
  onDownload,
}: {
  doc: { item: MedicalDocumentItem; url: string } | null
  onClose: () => void
  onDownload: (item: MedicalDocumentItem) => void
}) {
  if (!doc) return null
  const isPdf = doc.item.mime_type === 'application/pdf'
  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" style={{ zIndex: 1200 }}>
      <div className="modal-card" style={{ maxWidth: '880px', width: '94vw', maxHeight: '90vh', display: 'flex', flexDirection: 'column', gap: '12px' }}>
        <div className="section-heading" style={{ marginBottom: 0 }}>
          <div>
            <div className="eyebrow">{doc.item.category}</div>
            <h2 style={{ margin: '2px 0' }}>{doc.item.title}</h2>
            <p style={{ margin: 0, fontSize: '0.85rem' }}>
              {doc.item.hospital_lab_name || '—'} · Report Date: {formatDate(doc.item.report_date)} · {formatBytes(doc.item.file_size)}
            </p>
          </div>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <button type="button" className="secondary-button" onClick={() => onDownload(doc.item)}>
              <Download size={16} /> Download Original
            </button>
            <button type="button" className="icon-button" aria-label="Close preview" onClick={onClose}>
              <X size={18} />
            </button>
          </div>
        </div>
        <div style={{ flex: 1, minHeight: '420px', maxHeight: '68vh', overflow: 'auto', border: '1px solid #e2e8f0', borderRadius: '10px', background: '#f8fafc', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          {isPdf ? (
            <iframe
              src={doc.url}
              title={doc.item.title}
              style={{ width: '100%', height: '65vh', border: 'none' }}
            />
          ) : (
            <img
              src={doc.url}
              alt={doc.item.title}
              style={{ maxWidth: '100%', maxHeight: '65vh', objectFit: 'contain' }}
            />
          )}
        </div>
      </div>
    </div>
  )
}

export function StaffMedicalReportsSection({
  patientId,
  role,
  onToast,
}: {
  patientId: string
  role: string
  onToast: (msg: string) => void
}) {
  const canUpload = ['admin', 'clinician', 'care_team', 'nurse'].includes(role)
  const [docs, setDocs] = useState<MedicalDocumentItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [preview, setPreview] = useState<{ item: MedicalDocumentItem; url: string } | null>(null)

  const [title, setTitle] = useState('')
  const [category, setCategory] = useState<string>(DOCUMENT_CATEGORIES[0])
  const [hospitalName, setHospitalName] = useState('')
  const [reportDate, setReportDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [clinicalNotes, setClinicalNotes] = useState('')
  const [visibilityStatus, setVisibilityStatus] = useState<'draft' | 'published'>('draft')
  const [verificationStatus, setVerificationStatus] = useState<'pending_review' | 'verified'>('verified')
  const [file, setFile] = useState<File | null>(null)

  const loadDocuments = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await fetchJson<MedicalDocumentItem[]>(
        `/api/medical-documents/patient/${encodeURIComponent(patientId)}`,
      )
      setDocs(Array.isArray(res) ? res : [])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load medical documents.')
    } finally {
      setLoading(false)
    }
  }, [patientId])

  useEffect(() => {
    void loadDocuments()
  }, [loadDocuments])

  useEffect(() => {
    return () => {
      if (preview?.url) URL.revokeObjectURL(preview.url)
    }
  }, [preview])

  async function handleUpload(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!title.trim() || !hospitalName.trim() || !reportDate || !file) {
      onToast('Please fill report title, hospital/lab name, report date, and select a PDF/JPG/PNG file.')
      return
    }
    setBusy(true)
    try {
      const form = new FormData()
      form.append('patient_id', patientId)
      form.append('title', title.trim())
      form.append('category', category)
      form.append('hospital_lab_name', hospitalName.trim())
      form.append('report_date', reportDate)
      form.append('clinical_notes', clinicalNotes.trim())
      form.append('visibility_status', visibilityStatus)
      form.append('verification_status', verificationStatus)
      form.append('file', file)

      await fetchJson<MedicalDocumentItem>('/api/medical-documents/upload', {
        method: 'POST',
        body: form,
      })
      setTitle('')
      setHospitalName('')
      setClinicalNotes('')
      setFile(null)
      const fileInput = document.getElementById('med-doc-file') as HTMLInputElement | null
      if (fileInput) fileInput.value = ''
      onToast(
        visibilityStatus === 'published'
          ? 'Medical report uploaded and published to patient portal.'
          : 'Medical report saved as Draft (hidden from patient until published).',
      )
      await loadDocuments()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to upload medical report.')
    } finally {
      setBusy(false)
    }
  }

  async function handlePublish(documentId: string) {
    setBusy(true)
    try {
      await fetchJson(`/api/medical-documents/${encodeURIComponent(documentId)}/publish`, {
        method: 'PATCH',
      })
      onToast('Report published and patient notified.')
      await loadDocuments()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to publish report.')
    } finally {
      setBusy(false)
    }
  }

  async function handleArchive(documentId: string) {
    setBusy(true)
    try {
      await fetchJson(`/api/medical-documents/${encodeURIComponent(documentId)}/archive`, {
        method: 'PATCH',
      })
      onToast('Report archived.')
      await loadDocuments()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to archive report.')
    } finally {
      setBusy(false)
    }
  }

  async function openPreview(item: MedicalDocumentItem) {
    try {
      const res = await fetch(
        `${API}/api/medical-documents/${encodeURIComponent(item.document_id)}/download?disposition=inline`,
        { credentials: 'include' },
      )
      if (!res.ok) throw new Error('Unable to load document preview')
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      setPreview({ item, url })
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Preview failed.')
    }
  }

  async function downloadFile(item: MedicalDocumentItem) {
    try {
      const res = await fetch(
        `${API}/api/medical-documents/${encodeURIComponent(item.document_id)}/download?disposition=attachment`,
        { credentials: 'include' },
      )
      if (!res.ok) throw new Error('Unable to download document')
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = item.original_filename || `${item.title}.pdf`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Download failed.')
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <DocumentPreviewModal
        doc={preview}
        onClose={() => {
          if (preview?.url) URL.revokeObjectURL(preview.url)
          setPreview(null)
        }}
        onDownload={(item) => void downloadFile(item)}
      />

      {canUpload && (
        <section className="surface-card full-card">
          <div className="section-heading">
            <div>
              <div className="eyebrow">STAFF PORTAL · PATIENT-LINKED DOCUMENTS</div>
              <h2>Medical Reports &amp; Documents</h2>
              <p>
                Upload PDF, JPG, JPEG, or PNG reports directly linked to verified Patient ID{' '}
                <code>{patientId}</code>. Draft reports stay hidden until explicitly published.
              </p>
            </div>
          </div>

          <form onSubmit={handleUpload} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', marginTop: '12px' }}>
            <div>
              <label htmlFor="med-doc-pid">Patient ID</label>
              <input id="med-doc-pid" type="text" value={patientId} readOnly style={{ background: '#f1f5f9' }} />
            </div>
            <div>
              <label htmlFor="med-doc-title">Report Title *</label>
              <input id="med-doc-title" type="text" placeholder="e.g. Complete Blood Count (CBC)" value={title} onChange={(e) => setTitle(e.target.value)} required />
            </div>
            <div>
              <label htmlFor="med-doc-cat">Report Category *</label>
              <select id="med-doc-cat" value={category} onChange={(e) => setCategory(e.target.value)}>
                {DOCUMENT_CATEGORIES.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="med-doc-lab">Hospital / Laboratory Name *</label>
              <input id="med-doc-lab" type="text" placeholder="e.g. City Diagnostics Lab" value={hospitalName} onChange={(e) => setHospitalName(e.target.value)} required />
            </div>
            <div>
              <label htmlFor="med-doc-date">Report Date *</label>
              <input id="med-doc-date" type="date" value={reportDate} onChange={(e) => setReportDate(e.target.value)} required />
            </div>
            <div>
              <label htmlFor="med-doc-vis">Visibility Status</label>
              <select id="med-doc-vis" value={visibilityStatus} onChange={(e) => setVisibilityStatus(e.target.value as 'draft' | 'published')}>
                <option value="draft">Draft (Staff only)</option>
                <option value="published">Published (Visible to Patient)</option>
              </select>
            </div>
            <div>
              <label htmlFor="med-doc-ver">Verification Status</label>
              <select id="med-doc-ver" value={verificationStatus} onChange={(e) => setVerificationStatus(e.target.value as 'pending_review' | 'verified')}>
                <option value="verified">Verified</option>
                <option value="pending_review">Pending Review</option>
              </select>
            </div>
            <div>
              <label htmlFor="med-doc-file">Upload Document (PDF, JPG, JPEG, PNG) *</label>
              <input
                id="med-doc-file"
                type="file"
                accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                required
              />
            </div>
            <div style={{ gridColumn: '1 / -1' }}>
              <label htmlFor="med-doc-notes">Optional Clinical Notes (Internal)</label>
              <input id="med-doc-notes" type="text" placeholder="Optional staff notes about this report" value={clinicalNotes} onChange={(e) => setClinicalNotes(e.target.value)} />
            </div>
            <div style={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end' }}>
              <button className="primary-button" type="submit" disabled={busy}>
                <Upload size={16} /> {busy ? 'Uploading…' : 'Upload Medical Report'}
              </button>
            </div>
          </form>
        </section>
      )}

      <section className="surface-card full-card">
        <div className="section-heading">
          <div>
            <div className="eyebrow">UPLOADED DOCUMENTS ({docs.length})</div>
            <h2>Patient Medical Documents</h2>
          </div>
        </div>

        {error && (
          <div className="error-banner" role="alert">
            <AlertCircle size={16} /> <span>{error}</span>
          </div>
        )}

        {loading ? (
          <div className="table-loading"><div /><div /><div /></div>
        ) : docs.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon"><FileText /></span>
            <b>No medical reports uploaded yet</b>
            <p>Upload a PDF or image report above for {patientId}.</p>
          </div>
        ) : (
          <div className="table-wrap" style={{ marginTop: '12px' }}>
            <table>
              <thead>
                <tr>
                  <th>Report Title</th>
                  <th>Category</th>
                  <th>Hospital / Lab</th>
                  <th>Report Date</th>
                  <th>Visibility</th>
                  <th>Verification</th>
                  <th>Uploaded By</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((doc) => (
                  <tr key={doc.document_id}>
                    <td>
                      <b>{doc.title}</b>
                      <div className="table-sub">{doc.original_filename} · {formatBytes(doc.file_size)}</div>
                    </td>
                    <td>{doc.category}</td>
                    <td>{doc.hospital_lab_name || '—'}</td>
                    <td>{formatDate(doc.report_date)}</td>
                    <td>
                      <span className={`status-pill status-${doc.visibility_status === 'published' ? 'completed' : doc.visibility_status === 'draft' ? 'pending' : 'cancelled'}`}>
                        {doc.visibility_status}
                      </span>
                    </td>
                    <td>
                      <span className={`status-pill status-${doc.verification_status === 'verified' ? 'completed' : 'pending'}`}>
                        {doc.verification_status}
                      </span>
                    </td>
                    <td>{doc.uploaded_by_name || doc.uploaded_by}</td>
                    <td>
                      <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                        <button type="button" className="small-action" onClick={() => void openPreview(doc)}>
                          <Eye size={14} /> View
                        </button>
                        <button type="button" className="small-action" onClick={() => void downloadFile(doc)}>
                          <Download size={14} /> Download
                        </button>
                        {canUpload && doc.visibility_status === 'draft' && (
                          <button type="button" className="small-action" disabled={busy} onClick={() => void handlePublish(doc.document_id)}>
                            <CheckCircle2 size={14} /> Publish
                          </button>
                        )}
                        {canUpload && doc.visibility_status !== 'archived' && (
                          <button type="button" className="small-action" disabled={busy} onClick={() => void handleArchive(doc.document_id)}>
                            Archive
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

export function PatientMedicalReportsPage({
  onToast,
  patientName,
  patientId,
}: {
  onToast: (msg: string) => void
  patientName?: string | null
  patientId?: string | null
}) {
  const [docs, setDocs] = useState<MedicalDocumentItem[]>([])
  const [notifications, setNotifications] = useState<PatientNotificationItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [preview, setPreview] = useState<{ item: MedicalDocumentItem; url: string } | null>(null)
  const [myHistory, setMyHistory] = useState<any>(null)

  const loadReports = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const params = new URLSearchParams()
      if (search.trim()) params.set('q', search.trim())
      if (category) params.set('category', category)
      if (dateFrom) params.set('start_date', dateFrom)
      if (dateTo) params.set('end_date', dateTo)
      const qs = params.toString() ? `?${params.toString()}` : ''
      const [repRes, notifRes, histRes] = await Promise.all([
        fetchJson<MedicalDocumentItem[]>(`/api/medical-documents/my-reports${qs}`),
        fetchJson<PatientNotificationItem[]>('/api/medical-documents/my-notifications'),
        fetchJson<any>('/api/patients/me/history').catch(() => null),
      ])
      setDocs(Array.isArray(repRes) ? repRes : [])
      setNotifications(Array.isArray(notifRes) ? notifRes : [])
      setMyHistory(histRes)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load your medical reports.')
    } finally {
      setLoading(false)
    }
  }, [search, category, dateFrom, dateTo])

  useEffect(() => {
    void loadReports()
  }, [loadReports])

  useEffect(() => {
    return () => {
      if (preview?.url) URL.revokeObjectURL(preview.url)
    }
  }, [preview])

  async function openPreview(item: MedicalDocumentItem) {
    try {
      const res = await fetch(
        `${API}/api/medical-documents/${encodeURIComponent(item.document_id)}/download?disposition=inline`,
        { credentials: 'include' },
      )
      if (!res.ok) throw new Error('Unable to load report preview')
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      setPreview({ item, url })
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Preview failed.')
    }
  }

  async function downloadOriginal(item: MedicalDocumentItem) {
    try {
      const res = await fetch(
        `${API}/api/medical-documents/${encodeURIComponent(item.document_id)}/download?disposition=attachment`,
        { credentials: 'include' },
      )
      if (!res.ok) throw new Error('Unable to download report')
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = item.original_filename || `${item.title}.pdf`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Download failed.')
    }
  }

  return (
    <>
      <DocumentPreviewModal
        doc={preview}
        onClose={() => {
          if (preview?.url) URL.revokeObjectURL(preview.url)
          setPreview(null)
        }}
        onDownload={(item) => void downloadOriginal(item)}
      />

      <div className="page-heading">
        <div>
          <div className="eyebrow">PATIENT SELF-SERVICE PORTAL{patientId ? ` · ${patientId}` : ''}</div>
          <h1>{patientName ? `${patientName} — My Medical Reports` : 'My Medical Reports'}</h1>
          <p>View and download medical reports published by your healthcare team.</p>
        </div>
      </div>

      {notifications.length > 0 && (
        <div className="notice-callout" style={{ marginBottom: '16px' }}>
          <Bell size={18} />
          <span>
            <b>{notifications[0].message}</b> ({formatDate(notifications[0].created_at)})
          </span>
        </div>
      )}

      {myHistory && (
        <section className="surface-card full-card" style={{ marginBottom: '16px' }}>
          <div className="section-heading">
            <div>
              <div className="eyebrow">MY HEALTH &amp; VISIT SUMMARY</div>
              <h2>Visit Count &amp; Medical History</h2>
              <p>Showing only your own authorized medical records.</p>
            </div>
          </div>
          <div className="metric-grid four-metrics" style={{ marginBottom: '14px' }}>
            <article className="metric-card">
              <div className="metric-top"><span>Total Visits</span></div>
              <div className="metric-value tabular">{myHistory.visit_summary?.total_visits ?? 0}</div>
              <div className="metric-bottom"><span>Last visit: {formatDate(myHistory.visit_summary?.latest_visit_date)}</span></div>
            </article>
            <article className="metric-card">
              <div className="metric-top"><span>Total Admissions</span></div>
              <div className="metric-value tabular">{myHistory.visit_summary?.total_admissions ?? 0}</div>
              <div className="metric-bottom"><span>Last discharge: {formatDate(myHistory.visit_summary?.latest_discharge_date)}</span></div>
            </article>
            <article className="metric-card">
              <div className="metric-top"><span>Allergies</span></div>
              <div className="metric-value" style={{ fontSize: '15px' }}>{(myHistory.medical_history?.allergies || []).join(', ') || 'None recorded'}</div>
            </article>
            <article className="metric-card">
              <div className="metric-top"><span>Ongoing Treatments</span></div>
              <div className="metric-value" style={{ fontSize: '15px' }}>{(myHistory.medical_history?.ongoing_treatments || []).join(', ') || 'None recorded'}</div>
            </article>
          </div>
          {(myHistory.medical_history?.chronological_records || []).length > 0 && (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Date</th><th>Category</th><th>Record</th><th>Details</th></tr></thead>
                <tbody>
                  {(myHistory.medical_history.chronological_records as any[]).slice(0, 15).map((rec: any) => (
                    <tr key={rec.record_id}>
                      <td>{formatDate(rec.date)}</td>
                      <td><span className="status-pill status-pending">{rec.category}</span></td>
                      <td><b>{rec.title}</b></td>
                      <td style={{ maxWidth: '380px', whiteSpace: 'normal' }}>{rec.details}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <section className="surface-card full-card" style={{ marginBottom: '16px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '12px', alignItems: 'end' }}>
          <div>
            <label htmlFor="my-rep-search">Search reports</label>
            <div style={{ position: 'relative' }}>
              <input
                id="my-rep-search"
                type="text"
                placeholder="Search title or hospital..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
          </div>
          <div>
            <label htmlFor="my-rep-cat">Category</label>
            <select id="my-rep-cat" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">All categories</option>
              {DOCUMENT_CATEGORIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="my-rep-from">From date</label>
            <input id="my-rep-from" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          </div>
          <div>
            <label htmlFor="my-rep-to">To date</label>
            <input id="my-rep-to" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          </div>
        </div>
      </section>

      <section className="surface-card full-card">
        <div className="section-heading">
          <div>
            <div className="eyebrow">PUBLISHED REPORTS ({docs.length})</div>
            <h2>Available Documents</h2>
          </div>
          <div className="notice-pill"><ShieldCheck size={15} /> Verified patient-only access</div>
        </div>

        {error && (
          <div className="error-banner" role="alert">
            <AlertCircle size={16} /> <span>{error}</span>
          </div>
        )}

        {loading ? (
          <div className="table-loading"><div /><div /><div /></div>
        ) : docs.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon"><Search /></span>
            <b>No published medical reports found</b>
            <p>Reports uploaded and published by your care team will appear here.</p>
          </div>
        ) : (
          <div className="table-wrap" style={{ marginTop: '12px' }}>
            <table>
              <thead>
                <tr>
                  <th>Report Title</th>
                  <th>Category</th>
                  <th>Report Date</th>
                  <th>Uploaded By</th>
                  <th>Upload Date</th>
                  <th>Verification</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((doc) => (
                  <tr key={doc.document_id}>
                    <td>
                      <b>{doc.title}</b>
                      <div className="table-sub">{doc.hospital_lab_name || '—'} · {formatBytes(doc.file_size)}</div>
                    </td>
                    <td>{doc.category}</td>
                    <td>{formatDate(doc.report_date)}</td>
                    <td>{doc.uploaded_by_name || doc.uploaded_by}</td>
                    <td>{formatDate(doc.uploaded_at)}</td>
                    <td>
                      <span className={`status-pill status-${doc.verification_status === 'verified' ? 'completed' : 'pending'}`}>
                        {doc.verification_status}
                      </span>
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: '8px' }}>
                        <button type="button" className="secondary-button" onClick={() => void openPreview(doc)}>
                          <Eye size={15} /> View Report
                        </button>
                        <button type="button" className="primary-button" onClick={() => void downloadOriginal(doc)}>
                          <Download size={15} /> Download Report
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  )
}
