'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import { Activity, AlertCircle, ArrowLeft, CalendarDays, Check, ClipboardList, Download, FileChartColumn, RefreshCw, Search, ShieldCheck, Sparkles, Users } from 'lucide-react'
import { BookAppointmentModal } from './appointments-view'

type Role = 'admin' | 'clinician' | 'care_team' | 'pharmacist'

export function CompetitionH3View({
  api,
  role,
  onToast,
}: {
  api: <T>(path: string, init?: RequestInit) => Promise<T>
  role: Role
  onToast: (msg: string) => void
}) {
  const [tab, setTab] = useState<'overview' | 'audit' | 'models' | 'weekly' | 'explorer' | 'fairness' | 'interventions'>('overview')
  const [busy, setBusy] = useState(false)
  const [bookOpen, setBookOpen] = useState(false)
  const [error, setError] = useState('')
  const [auditData, setAuditData] = useState<any>(null)
  const [metricsData, setMetricsData] = useState<any>(null)
  const [fairnessData, setFairnessData] = useState<any>(null)
  const [subVal, setSubVal] = useState<any>(null)
  const [weeklyData, setWeeklyData] = useState<any>(null)
  const [selectedWeek, setSelectedWeek] = useState('')
  const [staffFilter, setStaffFilter] = useState('')
  const [predsData, setPredsData] = useState<any>(null)
  const [predQuery, setPredQuery] = useState('')
  const [selectedExp, setSelectedExp] = useState<any>(null)
  const [bookPatientId, setBookPatientId] = useState<string | null>(null)
  const [interventions, setInterventions] = useState<any[]>([])

  const canSync = role === 'admin' || role === 'clinician'

  const loadAll = useCallback(async () => {
    setError('')
    try {
      const [aud, met, fair, sub, wk, pr, ints] = await Promise.all([
        api<any>('/api/v1/competition/h3/dataset/audit'),
        api<any>('/api/v1/competition/h3/models/metrics'),
        api<any>('/api/v1/competition/h3/fairness/summary'),
        api<any>('/api/v1/competition/h3/submission/validate').catch(() => null),
        api<any>(`/api/v1/competition/h3/prioritization/weekly${selectedWeek ? `?week_start=${encodeURIComponent(selectedWeek)}` : ''}${staffFilter ? `${selectedWeek ? '&' : '?'}assigned_staff=${encodeURIComponent(staffFilter)}` : ''}`),
        api<any>(`/api/v1/competition/h3/predictions?limit=50${predQuery.trim() ? `&q=${encodeURIComponent(predQuery.trim())}` : ''}`),
        api<any[]>('/api/v1/competition/h3/interventions'),
      ])
      setAuditData(aud)
      setMetricsData(met)
      setFairnessData(fair)
      setSubVal(sub)
      setWeeklyData(wk)
      if (!selectedWeek && wk?.selected_week) setSelectedWeek(wk.selected_week)
      setPredsData(pr)
      setInterventions(Array.isArray(ints) ? ints : [])
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load Zenith H3 competition data.')
    }
  }, [api, selectedWeek, staffFilter, predQuery])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  async function syncToMongo() {
    setBusy(true)
    try {
      const res = await api<any>('/api/v1/competition/h3/sync', { method: 'POST' })
      onToast(`Synced H3 (${res.predictions_synced} predictions, ${res.prioritization_rows_synced} weekly call rows) to MongoDB!`)
      await loadAll()
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Sync failed.')
    } finally {
      setBusy(false)
    }
  }

  async function inspectExplain(encounterId: string) {
    setBusy(true)
    try {
      const res = await api<any>(`/api/v1/competition/h3/predictions/${encodeURIComponent(encounterId)}/explanation`)
      setSelectedExp(res)
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Could not load SHAP explanation.')
    } finally {
      setBusy(false)
    }
  }

  async function updateCallRow(weekStart: string, encounterId: string, body: Record<string, unknown>) {
    setBusy(true)
    try {
      await api(`/api/v1/competition/h3/prioritization/${encodeURIComponent(weekStart)}/${encodeURIComponent(encounterId)}`, {
        method: 'PATCH',
        body: JSON.stringify(body),
      })
      onToast(`Updated ${encounterId}.`)
      await loadAll()
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Update failed.')
    } finally {
      setBusy(false)
    }
  }

  async function createH3Intervention(item: any) {
    setBusy(true)
    try {
      await api('/api/v1/competition/h3/interventions', {
        method: 'POST',
        body: JSON.stringify({
          encounter_id: item.encounter_id,
          week_start: item.week_start,
          assigned_staff: item.assigned_staff,
          intervention_type: item.suggested_intervention,
          priority: item.risk_category === 'critical' ? 'critical' : item.risk_category === 'high' ? 'high' : 'moderate',
        }),
      })
      onToast(`Created H3 intervention for ${item.encounter_id}.`)
      await loadAll()
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Could not create intervention.')
    } finally {
      setBusy(false)
    }
  }

  const sel = metricsData?.selected_model || {}
  const temp = metricsData?.temporal_validation || {}
  const shapTop: any[] = metricsData?.shap_summary?.top_features || []
  const weeklyItems: any[] = weeklyData?.items || []
  const weeks: string[] = weeklyData?.weeks || []

  return (
    <div className="dashboard-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">ZENITH ’26 · HC-03 · H3 COMPETITION</div>
          <h1>30-Day Unplanned Readmission &amp; Monday Care Coordination</h1>
          <p>Calibrated `unplanned_30d` predictions, weekly Top-50 prioritization (2 Nurses + 1 Pharmacist), SHAP explainability, and subgroup fairness audit.</p>
        </div>
        <div className="heading-action" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {canSync && (
            <button className="primary-button" disabled={busy} onClick={() => void syncToMongo()}>
              <RefreshCw /> {busy ? 'Syncing…' : 'Sync H3 to MongoDB'}
            </button>
          )}
          <button className="secondary-button" type="button" onClick={() => void loadAll()}>
            Refresh
          </button>
        </div>
      </div>

      <div className="notice-banner" style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
        <ShieldCheck style={{ flexShrink: 0 }} />
        <span>
          Synthetic competition dataset only (<code>train.csv</code>: 20,044 · <code>test.csv</code>: 5,486). Predictions are clinician-assisting decision-support signals, never autonomous clinical decisions.
        </span>
      </div>

      {error && <div className="error-banner"><AlertCircle /><span>{error}</span></div>}

      <div className="tab-list" role="tablist">
        {[
          ['overview', 'Overview & Submission'],
          ['weekly', `Weekly Top-50 & Monday Report (${weeklyItems.length})`],
          ['models', 'Model Comparison & SHAP'],
          ['fairness', 'Fairness Audit'],
          ['explorer', `Prediction Explorer (${predsData?.total ?? 0})`],
          ['audit', 'Dataset Audit'],
          ['interventions', `H3 Interventions (${interventions.length})`],
        ].map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'tab-active' : ''} onClick={() => setTab(k as any)}>
            {label}
          </button>
        ))}
      </div>

      {tab === 'overview' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
          <div className="clinic-bento-grid">
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>SCORE</span></div>
              <h3>{sel.primary_score !== undefined ? Number(sel.primary_score).toFixed(4) : '—'}</h3>
              <p>0.4×AUC-PR + 0.4×Recall@50 + 0.2×Cal ({sel.model_name || '—'} / {sel.calibration || '—'})</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>AUC-PR</span></div>
              <h3>{sel.auc_pr !== undefined ? Number(sel.auc_pr).toFixed(4) : '—'}</h3>
              <p>ROC-AUC: {sel.auc_roc !== undefined ? Number(sel.auc_roc).toFixed(4) : '—'} · Brier: {sel.brier !== undefined ? Number(sel.brier).toFixed(4) : '—'}</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>RECALL@50</span></div>
              <h3>{sel.recall_at_50 !== undefined ? `${(Number(sel.recall_at_50) * 100).toFixed(1)}%` : '—'}</h3>
              <p>Temporal Val Recall@50: {temp.recall_at_50 !== undefined ? `${(Number(temp.recall_at_50) * 100).toFixed(1)}%` : '—'} (50 calls/week)</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>ECE</span></div>
              <h3>{sel.ece_10bin !== undefined ? Number(sel.ece_10bin).toFixed(4) : '—'}</h3>
              <p>10 equal-mass bins · Cal score: {sel.calibration_component !== undefined ? Number(sel.calibration_component).toFixed(4) : '—'}</p>
            </div>
          </div>

          <div className="overview-grid">
            <section className="surface-card call-card">
              <div className="section-heading"><div><div className="eyebrow">SUBMISSION CHECK</div><h2>H3_predictions.csv Validation</h2></div></div>
              {subVal ? (
                <div>
                  <p><span className={`status-pill ${subVal.valid ? 'status-completed' : 'status-high'}`}>{subVal.valid ? 'VALID SUBMISSION' : 'INVALID'}</span></p>
                  <p>Rows: <b>{subVal.rows} / {subVal.expected_rows}</b> · Order matches sample: <b>{subVal.order_matches_sample_submission ? 'Yes' : 'No'}</b></p>
                  <p>Score range: <b>{subVal.score_min}</b> to <b>{subVal.score_max}</b> (mean: <b>{subVal.score_mean}</b>)</p>
                </div>
              ) : (
                <p>Click <b>Sync H3 to MongoDB</b> to load submission validation.</p>
              )}
            </section>
            <section className="surface-card actions-card">
              <div className="section-heading"><div><div className="eyebrow">TEMPORAL VALIDATION</div><h2>Chronological Holdout (&ge; 2025-02-01)</h2></div></div>
              <p>Train rows: <b>{temp.train_rows ?? '—'}</b> · Holdout rows: <b>{temp.val_rows ?? '—'}</b></p>
              <p>Temporal Primary Score: <b>{temp.primary_score ?? '—'}</b> · AUC-PR: <b>{temp.auc_pr ?? '—'}</b> · ECE: <b>{temp.ece_10bin ?? '—'}</b></p>
            </section>
          </div>
        </div>
      )}

      {tab === 'weekly' && (
        <section className="surface-card full-card">
          <div className="list-toolbar">
            <div>
              <h2>Monday Morning Call List (Max 50 / Week)</h2>
              <p>Capacity: 2 Nurses + 1 Pharmacist. Click Explain to inspect patient-level SHAP drivers.</p>
            </div>
            <div className="filter-controls">
              <select className="filter-select" value={selectedWeek} onChange={(e) => setSelectedWeek(e.target.value)}>
                {weeks.map((w) => <option key={w} value={w}>Week of {w}</option>)}
              </select>
              <select className="filter-select" value={staffFilter} onChange={(e) => setStaffFilter(e.target.value)}>
                <option value="">All staff (50)</option>
                <option value="Nurse 1">Nurse 1</option>
                <option value="Nurse 2">Nurse 2</option>
                <option value="Pharmacist">Pharmacist</option>
              </select>
              {selectedWeek && (
                <a className="secondary-button" href={`/api/v1/competition/h3/reports/weekly/export?week_start=${encodeURIComponent(selectedWeek)}`} target="_blank" rel="noopener noreferrer">
                  <Download /> Export CSV
                </a>
              )}
              <button className="secondary-button" type="button" onClick={() => window.print()}>Print Report</button>
              <Link className="primary-button" href="/ai-prioritization"><Sparkles /> Open in AI Risk &amp; Priority</Link>
            </div>
          </div>

          {!weeklyItems.length ? (
            <div className="empty-state"><ClipboardList /><b>No H3 weekly call list synced yet</b><p>Click “Sync H3 to MongoDB” above to populate all 26 weeks.</p></div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Rank</th><th>Encounter / Patient</th><th>Dept / Primary Dx</th><th>Risk</th><th>Scheduled Call</th><th>Staff</th><th>CareGaps &amp; Suggested Action</th><th>Status</th><th>Actions</th></tr>
                </thead>
                <tbody>
                  {weeklyItems.map((it) => (
                    <tr key={it.encounter_id}>
                      <td><b>#{it.rank}</b></td>
                      <td><b>{it.patient_name || it.encounter_id}</b><div><small><code>{it.encounter_id}</code>{it.patient_name ? '' : ` · ${it.patient_id}`} · {it.discharge_date}</small></div></td>
                      <td>{it.department}<div><small>{it.primary_dx_code} · {it.n_discharge_medications} meds</small></div></td>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <div style={{ width: '58px', height: '7px', borderRadius: '999px', background: '#e2e8f0', overflow: 'hidden' }}>
                            <div style={{
                              width: `${Math.min(100, Math.max(4, Math.round(Number(it.risk_score) * 100)))}%`,
                              height: '100%',
                              borderRadius: '999px',
                              background: Number(it.risk_score) < 0.30 ? '#16a34a' : (it.risk_category === 'critical' || it.risk_category === 'high' ? '#dc2626' : '#d97706'),
                            }} />
                          </div>
                          <b style={{ color: Number(it.risk_score) < 0.30 ? '#15803d' : (it.risk_category === 'critical' || it.risk_category === 'high' ? '#b91c1c' : '#b45309') }}>{(Number(it.risk_score) * 100).toFixed(1)}%</b>
                        </div>
                        <div style={{ marginTop: '4px' }}>
                          <span className="status-pill" style={
                            Number(it.risk_score) < 0.30
                              ? { background: '#dcfce7', color: '#15803d', border: '1px solid #bbf7d0' }
                              : it.risk_category === 'critical' || it.risk_category === 'high'
                                ? { background: '#fef2f2', color: '#b91c1c', border: '1px solid #fecaca' }
                                : { background: '#fffbeb', color: '#b45309', border: '1px solid #fde68a' }
                          }>{it.risk_category}</span>
                        </div>
                      </td>
                      <td><b>{it.call_schedule_label || 'Next-day urgent call'}</b><div><small>{it.scheduled_call_date || it.discharge_date}</small></div></td>
                      <td>
                        <select value={it.assigned_staff} onChange={(e) => void updateCallRow(it.week_start, it.encounter_id, { assigned_staff: e.target.value })}>
                          <option value="Nurse 1">Nurse 1</option>
                          <option value="Nurse 2">Nurse 2</option>
                          <option value="Pharmacist">Pharmacist</option>
                        </select>
                      </td>
                      <td><b>{it.suggested_intervention}</b><div><small>{(it.care_gaps || []).slice(0, 2).join(' · ') || 'No flags'}</small></div></td>
                      <td>
                        <select value={it.call_status} onChange={(e) => void updateCallRow(it.week_start, it.encounter_id, { call_status: e.target.value, increment_attempt: true })}>
                          {['pending', 'attempted', 'contacted', 'completed', 'escalated', 'unreachable'].map((s) => <option key={s} value={s}>{s}</option>)}
                        </select>
                      </td>
                      <td>
                        <div className="admin-row-actions">
                          <Link className="small-action" href={`/ai-prioritization?patient=${encodeURIComponent(it.encounter_id)}`}><Sparkles />AI Priority</Link>
                          <Link className="small-action" href={`/patients/${encodeURIComponent(it.encounter_id)}`}>360° Profile</Link>
                          <button className="small-action" disabled={busy} onClick={() => setBookPatientId(it.encounter_id)}><CalendarDays />Book Appointment</button>
                          <button className="small-action" disabled={busy} onClick={() => void inspectExplain(it.encounter_id)}><Sparkles />Explain</button>
                          <button className="small-action" disabled={busy} onClick={() => void createH3Intervention(it)}><Check />Assign</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {tab === 'models' && (
        <div className="overview-grid">
          <section className="surface-card call-card">
            <div className="section-heading"><div><div className="eyebrow">5-FOLD GROUPED CV</div><h2>Model &amp; Calibration Comparison</h2></div></div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Model</th><th>Cal</th><th>Primary</th><th>AUC-PR</th><th>Rec@50</th><th>ECE</th></tr></thead>
                <tbody>
                  {(metricsData?.comparison || []).map((r: any) => (
                    <tr key={r.model_key}>
                      <td><b>{r.model_name}</b></td>
                      <td>{r.calibration}</td>
                      <td><b>{Number(r.primary_score).toFixed(4)}</b></td>
                      <td>{Number(r.auc_pr).toFixed(4)}</td>
                      <td>{Number(r.recall_at_50).toFixed(4)}</td>
                      <td>{Number(r.ece_10bin).toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="surface-card actions-card">
            <div className="section-heading"><div><div className="eyebrow">SHAP GLOBAL IMPORTANCE</div><h2>Top Features ({metricsData?.shap_summary?.explainer_method || 'SHAP'})</h2></div></div>
            <p style={{ fontSize: '12px', color: 'var(--muted)' }}>{metricsData?.shap_summary?.note}</p>
            <div className="outcome-bars">
              {shapTop.slice(0, 12).map((f: any) => (
                <div key={f.feature} className="breakdown-row">
                  <span>{f.label}</span>
                  <b>{Number(f.mean_abs_shap).toFixed(4)}</b>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {tab === 'fairness' && (
        <section className="surface-card full-card">
          <div className="section-heading"><div><div className="eyebrow">RESPONSIBLE AI</div><h2>Subgroup Fairness Audit (Age Band, Sex, Payer Type)</h2><p>{fairnessData?.responsibility_statement}</p></div></div>
          {(fairnessData?.warnings || []).length > 0 && (
            <div className="notice-banner" style={{ marginBottom: '14px' }}>
              <AlertCircle />
              <span>{(fairnessData.warnings as string[]).join(' · ')}</span>
            </div>
          )}
          {Object.entries(fairnessData?.subgroups || {}).map(([col, groups]: [string, any]) => (
            <div key={col} style={{ marginBottom: '18px' }}>
              <h3 style={{ textTransform: 'capitalize', marginBottom: '8px' }}>{col.replace('_', ' ')}</h3>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Subgroup</th><th>n</th><th>Observed</th><th>Mean Pred</th><th>AUC-PR</th><th>ROC-AUC</th><th>Rec@50</th><th>ECE</th><th>Call Share</th></tr></thead>
                  <tbody>
                    {Object.entries(groups).map(([lv, v]: [string, any]) => (
                      <tr key={lv}>
                        <td><b>{lv}</b> {v.sample_size_warning ? <small style={{ color: '#b45309' }}>(small n)</small> : null}</td>
                        <td>{v.n}</td>
                        <td>{(Number(v.observed_rate) * 100).toFixed(1)}%</td>
                        <td>{(Number(v.mean_predicted) * 100).toFixed(1)}%</td>
                        <td>{v.auc_pr ?? 'n/a'}</td>
                        <td>{v.auc_roc ?? 'n/a'}</td>
                        <td>{v.recall_at_50_pooled ?? 'n/a'}</td>
                        <td>{v.ece}</td>
                        <td>{(Number(v.share_of_call_list) * 100).toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
        </section>
      )}

      {tab === 'explorer' && (
        <section className="surface-card full-card">
          <div className="list-toolbar">
            <div><h2>H3 Test Predictions ({predsData?.total ?? 0})</h2><p>Search any test encounter by Encounter ID, Patient ID, Department, or ICD-10 code.</p></div>
            <label className="search-box"><Search /><input placeholder="Search IPD-... or department…" value={predQuery} onChange={(e) => setPredQuery(e.target.value)} /></label>
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Encounter</th><th>Patient</th><th>Discharge</th><th>Dept / Dx</th><th>Risk</th><th>Monday Call Analysis</th><th>Action</th></tr></thead>
              <tbody>
                {(predsData?.items || []).map((p: any) => {
                  const isHigh = Number(p.risk_score) >= 0.45 || p.risk_category === 'critical' || p.risk_category === 'high';
                  const callStaff = Number(p.n_discharge_medications || 0) >= 5 ? 'Pharmacist' : 'Nurse 1 / Nurse 2';
                  return (
                    <tr key={p.encounter_id}>
                      <td><code>{p.encounter_id}</code></td>
                      <td>{p.patient_id}</td>
                      <td>{p.discharge_date}<div><small>Week of {p.discharge_week_start}</small></div></td>
                      <td>{p.department} · {p.primary_dx_code}</td>
                      <td><b style={{ color: isHigh ? '#b91c1c' : '#b45309' }}>{(Number(p.risk_score) * 100).toFixed(1)}%</b> ({p.risk_category})</td>
                      <td><b>{isHigh ? `Call on Monday (${callStaff})` : 'Standard follow-up'}</b></td>
                      <td><div className="admin-row-actions"><Link className="small-action" href={`/patients/${encodeURIComponent(p.encounter_id)}`}>360° Profile</Link><button className="small-action" onClick={() => void inspectExplain(p.encounter_id)}><Sparkles />Explain</button></div></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === 'audit' && auditData && (
        <section className="surface-card full-card">
          <div className="section-heading"><div><div className="eyebrow">DATA QUALITY AUDIT</div><h2>H3 Dataset Profiling</h2></div></div>
          <div className="clinic-bento-grid">
            <div className="clinic-num-card"><h3>{auditData.train_profile?.rows}</h3><p>Train rows (0 patient overlap with test)</p></div>
            <div className="clinic-num-card"><h3>{auditData.test_profile?.rows}</h3><p>Test rows (26 discharge weeks)</p></div>
            <div className="clinic-num-card"><h3>{((auditData.label_alignment?.unplanned_30d_rate || 0) * 100).toFixed(2)}%</h3><p>Unplanned 30d rate ({auditData.label_alignment?.planned_readmissions_count} planned excluded)</p></div>
            <div className="clinic-num-card"><h3>{auditData.icd10_coverage?.train?.nodot_normalized_match}/{auditData.train_profile?.rows}</h3><p>ICD-10 normalized matches in train</p></div>
          </div>
        </section>
      )}

      {tab === 'interventions' && (
        <section className="surface-card full-card">
          <div className="section-heading"><div><div className="eyebrow">CARE COORDINATION</div><h2>H3 Interventions ({interventions.length})</h2></div></div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Encounter</th><th>Week</th><th>Staff</th><th>Intervention</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {interventions.map((iv: any) => (
                  <tr key={iv.intervention_id}>
                    <td><code>{iv.intervention_id}</code></td>
                    <td>{iv.encounter_id}</td>
                    <td>{iv.week_start}</td>
                    <td>{iv.assigned_staff}</td>
                    <td>{iv.intervention_type}</td>
                    <td><span className="status-pill">{iv.status}</span></td>
                    <td>
                      <button className="small-action" onClick={async () => {
                        await api(`/api/v1/competition/h3/interventions/${encodeURIComponent(iv.intervention_id)}`, {
                          method: 'PATCH',
                          body: JSON.stringify({ status: 'completed', attempt_count_delta: 1, outcome: 'Care call completed' }),
                        })
                        onToast(`Completed ${iv.intervention_id}`)
                        await loadAll()
                      }}>Mark Completed</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {selectedExp && (
        <div className="modal-backdrop" onClick={() => setSelectedExp(null)}>
          <section className="edit-modal" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head">
              <div>
                <div className="eyebrow">PATIENT-LEVEL SHAP EXPLANATION</div>
                <h2>{selectedExp.explanation?.encounter_id}</h2>
              </div>
              <button className="secondary-button" onClick={() => setSelectedExp(null)}>Close</button>
            </div>
            <p>{selectedExp.explanation?.plain_language_summary}</p>
            <h4>Top Risk-Increasing Factors (Model Association)</h4>
            {(selectedExp.explanation?.top_positive_contributors || []).map((f: any) => (
              <div key={f.feature} className="breakdown-row"><span>{f.label}</span><b>+{Number(f.shap_value).toFixed(4)}</b></div>
            ))}
            <h4 style={{ marginTop: '12px' }}>Factors Associated with Lower Risk</h4>
            {(selectedExp.explanation?.top_lower_risk_factors || []).map((f: any) => (
              <div key={f.feature} className="breakdown-row"><span>{f.label}</span><b>{Number(f.shap_value).toFixed(4)}</b></div>
            ))}
            <p style={{ marginTop: '12px', fontSize: '12px', color: 'var(--muted)' }}>
              Missing clinical fields: {(selectedExp.explanation?.missing_clinical_fields || []).join(', ') || 'None'}
            </p>
          </section>
        </div>
      )}
      {bookPatientId && (
        <BookAppointmentModal
          patientId={bookPatientId}
          sourceModule="weekly_top50"
          api={api}
          onClose={() => setBookPatientId(null)}
          onToast={onToast}
        />
      )}
    </div>
  )
}

export function H3Patient360View({
  encounterId,
  api,
  onToast,
}: {
  encounterId: string
  api: <T>(path: string, init?: RequestInit) => Promise<T>
  onToast: (msg: string) => void
}) {
  const [data, setData] = useState<any>(null)
  const [interventions, setInterventions] = useState<any[]>([])
  const [busy, setBusy] = useState(false)
  const [bookOpen, setBookOpen] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const [expRes, intRes] = await Promise.all([
        api<any>(`/api/v1/competition/h3/predictions/${encodeURIComponent(encounterId)}/explanation`),
        api<any[]>(`/api/v1/competition/h3/interventions?encounter_id=${encodeURIComponent(encounterId)}`),
      ])
      setData(expRes)
      setInterventions(Array.isArray(intRes) ? intRes : [])
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load H3 Patient 360° profile.')
    }
  }, [api, encounterId])

  useEffect(() => {
    void load()
  }, [load])

  const pred = data?.prediction || {}
  const exp = data?.explanation || {}

  async function assignStaff(staffRole: 'Nurse 1' | 'Nurse 2' | 'Pharmacist') {
    if (!pred?.discharge_week_start) return
    setBusy(true)
    try {
      await Promise.all([
        api('/api/v1/competition/h3/interventions', {
          method: 'POST',
          body: JSON.stringify({
            encounter_id: encounterId,
            week_start: pred.discharge_week_start,
            assigned_staff: staffRole,
            intervention_type: staffRole === 'Pharmacist' ? 'Pharmacist medication reconciliation review' : 'Post-discharge nurse follow-up call',
            priority: pred.risk_category === 'critical' ? 'critical' : 'high',
          }),
        }),
        api(`/api/v1/competition/h3/prioritization/${encodeURIComponent(pred.discharge_week_start)}/${encodeURIComponent(encounterId)}`, {
          method: 'PATCH',
          body: JSON.stringify({ assigned_staff: staffRole }),
        }).catch(() => null),
      ])
      onToast(`Assigned ${staffRole} to ${encounterId} (synced to H3 Competition).`)
      await load()
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Assignment failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="dashboard-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">H3 PATIENT 360° PROFILE</div>
          <h1>{pred.patient_id || encounterId}</h1>
          <p>Encounter: <code>{encounterId}</code> · {pred.department || '—'} · Discharged {pred.discharge_date || '—'} · Week of {pred.discharge_week_start || '—'}</p>
        </div>
        <div className="heading-action" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button className="primary-button" type="button" onClick={() => setBookOpen(true)}><CalendarDays /> Book Appointment</button>
          <Link href="/patients" className="secondary-button"><ArrowLeft /> All patients</Link>
        </div>
      </div>

      {error && <div className="error-banner"><AlertCircle /><span>{error}</span></div>}

      <div className="clinic-bento-grid">
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>RISK</span></div>
          <h3>{pred.risk_score !== undefined ? `${(Number(pred.risk_score) * 100).toFixed(1)}%` : '—'}</h3>
          <p>Tier: <b>{pred.risk_category || '—'}</b> · Model: {pred.model_version || 'h3-v1.0.0'}</p>
        </div>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>DEMOGRAPHICS</span></div>
          <h3>{pred.age ?? '—'} yrs · {pred.sex || '—'}</h3>
          <p>Payer: {pred.payer_type || '—'}</p>
        </div>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>DIAGNOSIS</span></div>
          <h3>{pred.primary_dx_code || '—'}</h3>
          <p>{pred.primary_dx_desc || 'Not recorded'}</p>
        </div>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>DISCHARGE</span></div>
          <h3>{pred.n_discharge_medications ?? 0} Meds</h3>
          <p>Follow-up scheduled: <b>{pred.followup_scheduled || 'Not recorded'}</b></p>
        </div>
      </div>

      <div className="overview-grid">
        <section className="surface-card call-card">
          <div className="section-heading"><div><div className="eyebrow">SHAP EXPLAINABILITY</div><h2>Why This Patient Is Ranked High</h2></div></div>
          <p style={{ fontSize: '13px', color: '#475569', lineHeight: 1.5 }}>{exp.plain_language_summary || 'Loading explanation…'}</p>
          <h4 style={{ marginTop: '12px' }}>Top Risk-Increasing Factors</h4>
          {(exp.top_positive_contributors || []).length ? (exp.top_positive_contributors || []).map((f: any) => (
            <div key={f.feature} className="breakdown-row"><span>{f.label}</span><b>+{Number(f.shap_value).toFixed(4)}</b></div>
          )) : <p style={{ fontSize: '12px', color: '#475569' }}>No positive risk factors above threshold.</p>}
          <h4 style={{ marginTop: '12px' }}>Factors Associated with Lower Risk</h4>
          {(exp.top_lower_risk_factors || []).length ? (exp.top_lower_risk_factors || []).map((f: any) => (
            <div key={f.feature} className="breakdown-row"><span>{f.label}</span><b>{Number(f.shap_value).toFixed(4)}</b></div>
          )) : <p style={{ fontSize: '12px', color: '#475569' }}>None.</p>}
          <p style={{ marginTop: '12px', fontSize: '12px', color: '#475569' }}>Missing clinical fields: {(exp.missing_clinical_fields || []).join(', ') || 'None'}</p>
        </section>

        <section className="surface-card actions-card">
          <div className="section-heading"><div><div className="eyebrow">CARE COORDINATION</div><h2>Assign &amp; Track Interventions ({interventions.length})</h2></div></div>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '12px' }}>
            <button className="secondary-button" disabled={busy} onClick={() => void assignStaff('Nurse 1')}>Assign Nurse 1</button>
            <button className="secondary-button" disabled={busy} onClick={() => void assignStaff('Nurse 2')}>Assign Nurse 2</button>
            <button className="primary-button" disabled={busy} onClick={() => void assignStaff('Pharmacist')}>Assign Pharmacist</button>
          </div>
          {interventions.length ? (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Staff</th><th>Intervention</th><th>Status</th><th>Action</th></tr></thead>
                <tbody>
                  {interventions.map((iv: any) => (
                    <tr key={iv.intervention_id}>
                      <td>{iv.assigned_staff}</td>
                      <td>{iv.intervention_type}</td>
                      <td><span className="status-pill">{iv.status}</span></td>
                      <td>
                        {iv.status !== 'completed' && (
                          <button className="small-action" disabled={busy} onClick={async () => {
                            await api(`/api/v1/competition/h3/interventions/${encodeURIComponent(iv.intervention_id)}`, {
                              method: 'PATCH',
                              body: JSON.stringify({ status: 'completed', attempt_count_delta: 1, outcome: 'Completed from 360° profile' }),
                            })
                            onToast('Intervention marked completed.')
                            await load()
                          }}>Complete</button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p style={{ fontSize: '13px', color: '#475569' }}>No H3 interventions recorded for this encounter yet.</p>}
        </section>
      </div>
      {bookOpen && (
        <BookAppointmentModal
          patientId={encounterId}
          sourceModule="patient_360"
          api={api}
          onClose={() => setBookOpen(false)}
          onToast={onToast}
        />
      )}
    </div>
  )
}
