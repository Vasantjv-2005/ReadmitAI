'use client'

import { useCallback, useEffect, useState } from 'react'
import useSWR, { mutate } from 'swr'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { Activity, AlertCircle, ArrowDownRight, ArrowRight, ArrowUpRight, Bell, CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, ClipboardList, FileChartColumn, FileText, Gauge, HeartPulse, LayoutDashboard, LogOut, Menu, MessageSquareText, PanelLeftClose, PanelLeftOpen, Plus, Search, ShieldCheck, Sparkles, Stethoscope, Upload, Users, X } from 'lucide-react'
import { CompetitionH3View, H3Patient360View } from './competition-h3-view'
import { PatientMedicalReportsPage, StaffMedicalReportsSection } from './medical-reports-view'
import { AiPrioritizationView } from './ai-prioritization-view'
import { EmergencyQueueView } from './emergency-queue-view'
import { PatientContactCard } from './patient-contact-card'
import { HomeLandingPage } from './home-landing-page'
import { RiskMeterBar } from './ui/risk-meter'

type Role = 'admin' | 'clinician' | 'care_team' | 'nurse' | 'pharmacist' | 'patient'
type Staff = { id?: string; name?: string; full_name?: string; email?: string; email_normalized?: string; role: Role; hospital_name?: string | null; patient_id?: string | null }
const PERSONAL_EMAIL_DOMAINS = new Set(['gmail.com', 'googlemail.com', 'yahoo.com', 'yahoo.co.in', 'hotmail.com', 'outlook.com', 'live.com', 'msn.com', 'icloud.com', 'me.com', 'aol.com', 'protonmail.com', 'proton.me', 'rediffmail.com'])
function isPersonalEmail(email: string) {
  const parts = email.trim().toLowerCase().split('@')
  return parts.length === 2 && PERSONAL_EMAIL_DOMAINS.has(parts[1])
}
type Patient = { patient_id: string; patient_name?: string; disease_type?: string; rank?: number; discharge_date?: string; probability?: number; readmission_probability?: number; risk_probability?: number; risk_score?: number }
const modelTransitions: Record<string, string[]> = { draft: ['active', 'archived'], active: ['deprecated', 'archived'], deprecated: ['active', 'archived'], archived: [] }
const API = (process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')
const roleLabel: Record<Role, string> = { admin: 'Administrator', clinician: 'Clinician', care_team: 'Care team', nurse: 'Nurse', pharmacist: 'Pharmacist', patient: 'Patient' }
const navItems: { label: string; href: string; icon: React.ElementType; roles: readonly Role[] }[] = [
  { label: 'Overview', href: '/', icon: LayoutDashboard, roles: ['admin', 'clinician', 'care_team', 'nurse', 'pharmacist'] },
  { label: 'Risk & explainability', href: '/predict', icon: Activity, roles: ['admin', 'clinician'] },
  { label: 'Patients', href: '/patients', icon: Users, roles: ['admin', 'clinician', 'care_team', 'nurse', 'pharmacist'] },
  { label: 'H3 Competition', href: '/competition-h3', icon: Sparkles, roles: ['admin', 'clinician', 'care_team'] },
  { label: 'Emergency Queue', href: '/emergencies', icon: AlertCircle, roles: ['admin', 'clinician', 'care_team', 'nurse'] },
  { label: 'AI Risk & Priority', href: '/ai-prioritization', icon: Sparkles, roles: ['admin', 'clinician', 'care_team', 'nurse'] },
  { label: 'Repeat-Visit Intelligence', href: '/repeat-visits', icon: Activity, roles: ['admin', 'clinician'] },
  { label: 'CareGap AI', href: '/caregap', icon: Bell, roles: ['admin', 'clinician', 'care_team', 'nurse'] },
  { label: 'Pharmacy & Tablets', href: '/pharmacy', icon: HeartPulse, roles: ['admin', 'pharmacist', 'clinician'] },
  { label: 'Weekly call list', href: '/call-list', icon: ClipboardList, roles: ['admin', 'clinician', 'care_team', 'nurse'] },
  { label: 'Interventions & outcomes', href: '/interventions', icon: HeartPulse, roles: ['admin', 'clinician', 'care_team', 'nurse'] },
  { label: 'My Medical Reports', href: '/my-reports', icon: FileText, roles: ['patient'] },
  { label: 'Monitoring & reports', href: '/monitoring', icon: FileChartColumn, roles: ['admin', 'clinician'] },
  { label: 'Admin console', href: '/admin', icon: ShieldCheck, roles: ['admin'] },
]

function getCsrf() {
  if (typeof document === 'undefined') return ''
  return document.cookie.split('; ').find((part) => part.startsWith('readmit_csrf_token='))?.split('=').slice(1).join('=') || ''
}
async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (['POST', 'PATCH', 'PUT', 'DELETE'].includes(method)) {
    const csrf = getCsrf()
    if (csrf) { try { headers.set('X-CSRF-Token', decodeURIComponent(csrf)) } catch { headers.set('X-CSRF-Token', csrf) } }
  }
  let response: Response
  try { response = await fetch(`${API}${path}`, { ...init, method, headers, credentials: 'include' }) }
  catch { throw new Error('The ReadmitAI service is unavailable. Check your connection and try again.') }
  if (response.status === 401) {
    if (path === '/api/auth/login') throw new Error('We couldn’t sign you in. Check your email and password.')
    const publicPaths = ['/', '/home', '/login', '/register']
    if (typeof window !== 'undefined' && !publicPaths.includes(window.location.pathname)) {
      window.dispatchEvent(new Event('readmit:session-expired'))
    }
    throw new Error('Your session has expired. Please sign in again.')
  }
  if (response.status === 403) throw new Error('Your account does not have permission to perform this action.')
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const detailMsg = typeof payload?.detail === 'string'
      ? payload.detail
      : Array.isArray(payload?.detail)
        ? payload.detail.map((d: any) => String(d?.msg || '').replace(/^Value error,\s*/i, '')).filter(Boolean).join(' ')
        : typeof payload?.message === 'string'
          ? payload.message
          : ''
    throw new Error(detailMsg || `Request failed (${response.status}).`)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}
function number(value: unknown, digits = 0) { return typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString('en-US', { maximumFractionDigits: digits, minimumFractionDigits: digits }) : '—' }
function percent(value: unknown) { return typeof value === 'number' ? `${Math.round(value * (value <= 1 ? 100 : 1))}%` : '—' }
function asList<T>(data: unknown): T[] { if (Array.isArray(data)) return data as T[]; if (data && typeof data === 'object') { const o = data as Record<string, unknown>; for (const key of ['items', 'results', 'data', 'predictions', 'patients', 'interventions', 'logs', 'users', 'jobs', 'events', 'versions']) if (Array.isArray(o[key])) return o[key] as T[] }; return [] }
function pathTitle(path: string) { return navItems.find((item) => item.href === path)?.label || 'ReadmitAI' }
function dateLabel(value?: string) { if (!value) return '—'; const date = new Date(value); return Number.isNaN(+date) ? value : date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) }
async function readPhotoAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const img = new Image()
      img.onload = () => {
        const maxSide = 256
        const scale = Math.min(1, maxSide / Math.max(img.width || 1, img.height || 1))
        const canvas = document.createElement('canvas')
        canvas.width = Math.max(1, Math.round(img.width * scale))
        canvas.height = Math.max(1, Math.round(img.height * scale))
        const ctx = canvas.getContext('2d')
        if (!ctx) { resolve(String(reader.result || '')); return }
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
        resolve(canvas.toDataURL('image/jpeg', 0.82))
      }
      img.onerror = () => reject(new Error('Could not load selected image.'))
      img.src = String(reader.result || '')
    }
    reader.onerror = () => reject(new Error('Could not read image file.'))
    reader.readAsDataURL(file)
  })
}
function PatientAvatar({ name, photo, size = 36 }: { name?: string; photo?: string | null; size?: number }) {
  const initials = (name || 'PT').trim().split(/\s+/).map(p => p[0]).join('').slice(0, 2).toUpperCase() || 'PT'
  return <span className="patient-avatar" style={{ width: size, height: size, fontSize: Math.max(11, Math.round(size * 0.36)) }}>{photo ? <img src={photo} alt={name || 'Patient'} /> : initials}</span>
}

function formatInrFromPaise(paise: unknown) {
  const n = typeof paise === 'number' && Number.isFinite(paise) ? paise : 0
  return `₹${(n / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}
function loadRazorpayScript(): Promise<boolean> {
  return new Promise((resolve) => {
    if (typeof window === 'undefined') { resolve(false); return }
    if ((window as any).Razorpay) { resolve(true); return }
    const s = document.createElement('script')
    s.src = 'https://checkout.razorpay.com/v1/checkout.js'
    s.onload = () => resolve(true)
    s.onerror = () => resolve(false)
    document.body.appendChild(s)
  })
}

export default function ReadmitApp() {
  const pathname = usePathname()
  const router = useRouter()
  const isLogin = pathname === '/login'
  const isRegister = pathname === '/register'
  const isHomeRoute = pathname === '/home'
  const isAuthPage = isLogin || isRegister || isHomeRoute
  const { data: staff, isLoading: authLoading, error: authError } = useSWR<Staff>(isAuthPage ? null : '/api/auth/me', (url: string) => api<Staff>(url), { revalidateOnFocus: false, shouldRetryOnError: false })
  // Poll CareGap and emergency alerts every 15s and on window focus so the bell badge stays current
  const { data: notifications, mutate: mutateNotifs } = useSWR<any[]>(!isAuthPage && staff ? '/api/notifications?limit=25' : null, (url: string) => api<any[]>(url), { refreshInterval: 15000, revalidateOnFocus: true, shouldRetryOnError: false })
  const [notifOpen, setNotifOpen] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [mobileMenu, setMobileMenu] = useState(false)
  const [toast, setToast] = useState('')
  const [loginEmail, setLoginEmail] = useState('')
  const [loginPassword, setLoginPassword] = useState('')
  const [loginHospital, setLoginHospital] = useState('')
  const [loginBusy, setLoginBusy] = useState(false)
  const [loginError, setLoginError] = useState('')
  const [regName, setRegName] = useState('')
  const [regEmail, setRegEmail] = useState('')
  const [regPassword, setRegPassword] = useState('')
  const [regRole, setRegRole] = useState<Role>('clinician')
  const [regHospital, setRegHospital] = useState('')
  const [regPatientId, setRegPatientId] = useState('')
  const [patientLoginMode, setPatientLoginMode] = useState(false)
  const [patientLoginId, setPatientLoginId] = useState('')
  const [regBusy, setRegBusy] = useState(false)
  const [regError, setRegError] = useState('')

  useEffect(() => { if (!toast) return; const id = window.setTimeout(() => setToast(''), 3600); return () => window.clearTimeout(id) }, [toast])
  const role: Role = staff?.role === 'admin' || staff?.role === 'clinician' || staff?.role === 'care_team' || staff?.role === 'nurse' || staff?.role === 'pharmacist' || staff?.role === 'patient' ? staff.role : 'care_team'
  const apiError = authError instanceof Error ? authError.message : ''
  useEffect(() => { const handleSessionExpired = () => router.replace('/login?reason=session'); window.addEventListener('readmit:session-expired', handleSessionExpired); return () => window.removeEventListener('readmit:session-expired', handleSessionExpired) }, [router])
  const isProtectedRoute = !isAuthPage && pathname !== '/'
  const isCredentialPage = isLogin || isRegister
  useEffect(() => { if (!authLoading && !staff && isProtectedRoute) router.replace('/login') }, [authLoading, staff, isProtectedRoute, router])
  useEffect(() => { if (staff && isCredentialPage) router.replace(staff.role === 'patient' ? '/my-reports' : '/') }, [staff, isCredentialPage, router])
  useEffect(() => { if (staff && staff.role === 'patient' && pathname === '/') router.replace('/my-reports') }, [staff, pathname, router])

  async function submitLogin(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setLoginError('')
    const ident = loginEmail.trim()
    if (!ident) { setLoginError('Enter your email address or Patient ID.'); return }
    if (ident.includes('@') && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(ident)) { setLoginError('Enter a valid clinic or work email address.'); return }
    if (loginHospital.trim() && isPersonalEmail(ident)) { setLoginError('Personal email addresses (@gmail.com, @yahoo.com, @hotmail.com, @outlook.com) are not allowed for Clinician/Clinic accounts. Use your official clinic or hospital email.'); return }
    if (loginPassword.length < 1) { setLoginError('Enter your password.'); return }
    setLoginBusy(true)
    try { const data = await api<{ user?: Staff } | Staff>('/api/auth/login', { method: 'POST', body: JSON.stringify({ email: loginEmail.trim(), password: loginPassword, ...(loginHospital.trim() ? { hospital_name: loginHospital.trim() } : {}) }) }); const user = ('user' in data ? data.user : data) as Staff | undefined; const signedIn = user || await api<Staff>('/api/auth/me'); await mutate('/api/auth/me', signedIn, { revalidate: false }); setLoginPassword(''); router.replace(signedIn.role === 'patient' ? '/my-reports' : '/') }
    catch (error) { setLoginError(error instanceof Error ? error.message : 'Unable to sign in. Check your details and try again.') }
    finally { setLoginBusy(false) }
  }
  async function submitPatientLogin(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setLoginError('')
    const pid = patientLoginId.trim()
    if (!pid) { setLoginError('Enter your Patient ID.'); return }
    setLoginBusy(true)
    try {
      const data = await api<{ user?: Staff } | Staff>('/api/auth/patient-login', {
        method: 'POST',
        body: JSON.stringify({ patient_id: pid }),
      })
      const user = ('user' in data ? data.user : data) as Staff | undefined
      const signedIn = user || await api<Staff>('/api/auth/me')
      await mutate('/api/auth/me', signedIn, { revalidate: false })
      setPatientLoginId('')
      router.replace('/my-reports')
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : 'Unable to sign in with that Patient ID.')
    } finally {
      setLoginBusy(false)
    }
  }
  async function submitRegister(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setRegError('')
    if (!regName.trim()) { setRegError('Enter your full name.'); return }
    if (regRole === 'clinician' && regHospital.trim().length < 2) { setRegError('Enter your hospital or clinic name.'); return }
    if (regRole === 'patient' && !regPatientId.trim()) { setRegError('Enter your Patient ID.'); return }
    if (!regEmail.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(regEmail)) { setRegError('Enter a valid email address.'); return }
    if (regRole === 'clinician' && isPersonalEmail(regEmail)) { setRegError('Personal email addresses (@gmail.com, @yahoo.com, @hotmail.com, @outlook.com) are not allowed for Clinician accounts. Please use your official clinic or hospital email.'); return }
    if (regPassword.length < 8) { setRegError('Password must be at least 8 characters.'); return }
    setRegBusy(true)
    try { const data = await api<{ user?: Staff } | Staff>('/api/auth/register', { method: 'POST', body: JSON.stringify({ name: regName.trim(), email: regEmail.trim(), password: regPassword, role: regRole, ...(regRole === 'clinician' ? { hospital_name: regHospital.trim() } : {}), ...(regRole === 'patient' ? { patient_id: regPatientId.trim() } : {}) }) }); const user = ('user' in data ? data.user : data) as Staff | undefined; const signedIn = user || await api<Staff>('/api/auth/me'); await mutate('/api/auth/me', signedIn, { revalidate: false }); setRegPassword(''); router.replace(signedIn.role === 'patient' ? '/my-reports' : '/') }
    catch (error) { setRegError(error instanceof Error ? error.message : 'Unable to create account. Check your details and try again.') }
    finally { setRegBusy(false) }
  }
  async function signOut() { try { await api('/api/auth/logout', { method: 'POST', body: JSON.stringify({}) }) } catch { /* Clear local view even if the session already ended. */ } await mutate('/api/auth/me', undefined, { revalidate: false }); router.replace('/') }

  if (isHomeRoute) return <HomeLandingPage />
  if (isLogin) return <LoginPage email={loginEmail} password={loginPassword} hospitalName={loginHospital} patientMode={patientLoginMode} patientId={patientLoginId} setEmail={setLoginEmail} setPassword={setLoginPassword} setHospitalName={setLoginHospital} setPatientMode={(v) => { setLoginError(''); setPatientLoginMode(v) }} setPatientId={setPatientLoginId} onSubmit={submitLogin} onPatientSubmit={submitPatientLogin} busy={loginBusy} error={loginError || (authError instanceof Error ? authError.message : '')} />
  if (isRegister) return <RegisterPage name={regName} email={regEmail} password={regPassword} role={regRole} hospitalName={regHospital} patientId={regPatientId} setName={setRegName} setEmail={setRegEmail} setPassword={setRegPassword} setRole={setRegRole} setHospitalName={setRegHospital} setPatientId={setRegPatientId} onSubmit={submitRegister} busy={regBusy} error={regError} />
  if (!authLoading && !staff && pathname === '/') return <HomeLandingPage />
  if (authLoading || !staff) return <div className="loading-screen"><div className="loading-mark"><img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" /></div><span>Preparing your workspace…</span></div>
  const staffEmail = staff.email || staff.email_normalized || ''
  const visibleItems = navItems.filter((item) => item.roles.includes(role))
  const isPatient360 = pathname.startsWith('/patients/') && pathname.length > '/patients/'.length
  const current = visibleItems.find((item) => item.href === pathname) || (isPatient360 ? visibleItems.find((item) => item.href === '/patients') : undefined)
  const forbidden = !current && !isAuthPage
  return <div className="app-shell helix-shell">
    {mobileMenu && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileMenu(false)} />}
    <header className="helix-topbar">
      <div className="helix-topbar-inner">
        <div className="helix-brand-group">
          <button className="icon-button mobile-menu-button" aria-label="Open navigation" onClick={() => setMobileMenu(true)}><Menu /></button>
          <Link href="/" className="brand-lockup"><span className="brand-symbol"><img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" /></span><span className="brand-type"><span style={{ color: '#dc2626' }}>re</span>admit<span style={{ color: '#0f172a' }}>AI</span></span></Link>
        </div>
        <nav className={`helix-nav ${mobileMenu ? 'helix-nav-open' : ''}`} aria-label="Main navigation">
          {visibleItems.map(({ label, href }) => <Link key={href} href={href} aria-current={pathname === href ? 'page' : undefined} className={`helix-nav-link ${pathname === href ? 'helix-nav-active' : ''}`} onClick={() => setMobileMenu(false)}>{label}</Link>)}
        </nav>
        <div className="helix-actions">
          <span className="live-status"><i /> Connected</span>
          <div className="notif-wrap">
            <button type="button" className="notif-btn" aria-label="CareGap notifications" onClick={() => setNotifOpen(v => !v)}>
              <Bell size={18} />
              {asList<any>(notifications).filter(n => !n.is_read).length > 0 && <span className="notif-badge">{asList<any>(notifications).filter(n => !n.is_read).length}</span>}
            </button>
            {notifOpen && <div className="notif-popover">
              <div className="notif-head">
                <b>CareGap Alerts</b>
                <button type="button" className="small-action" onClick={async () => { try { await api('/api/notifications/read-all', { method: 'POST' }); await mutateNotifs() } catch { } }}>Mark all read</button>
              </div>
              {asList<any>(notifications).length ? asList<any>(notifications).map((n: any) => (
                <div
                  key={n.notification_id}
                  className={`notif-item ${n.is_read ? '' : 'unread'}`}
                  style={{ cursor: 'pointer' }}
                  onClick={async () => {
                    if (!n.is_read) {
                      try { await api(`/api/notifications/${encodeURIComponent(n.notification_id)}/read`, { method: 'POST' }); await mutateNotifs() } catch { }
                    }
                    setNotifOpen(false)
                    if (String(n.category || '').startsWith('emergency')) router.push('/emergencies')
                    else if (n.patient_id) router.push(`/patients/${encodeURIComponent(n.patient_id)}`)
                    else router.push('/caregap')
                  }}
                >
                  <p>{n.message}</p>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <small>{dateLabel(n.created_at)}</small>
                    {!n.is_read && <button type="button" className="small-action" onClick={async (e) => { e.stopPropagation(); try { await api(`/api/notifications/${encodeURIComponent(n.notification_id)}/read`, { method: 'POST' }); await mutateNotifs() } catch { } }}>Mark read</button>}
                  </div>
                </div>
              )) : <p style={{ fontSize: '13px', color: 'var(--muted)' }}>No CareGap alerts right now.</p>}
            </div>}
          </div>
          <span className="header-user"><span className="header-avatar">{(staff.name || staff.full_name || staffEmail).slice(0, 1).toUpperCase()}</span><span><b>{staff.name || staff.full_name || staffEmail.split('@')[0]}</b><small>{roleLabel[role]}{staff.hospital_name ? ` · ${staff.hospital_name}` : ''}</small></span></span>
          <button className="secondary-button helix-logout-btn" onClick={signOut} title="Sign out"><LogOut /><span>Sign out</span></button>
        </div>
      </div>
    </header>
    <div className="prototype-notice"><span className="notice-icon"><AlertCircle /></span><span><b>Synthetic prototype</b><span className="notice-separator">·</span> Not for clinical use</span><span className="notice-right">No real patient data</span></div>
    <main className="helix-main">
      <div className="page-content">{forbidden ? <AccessDenied /> : <PageContent path={pathname} role={role} staff={staff} onToast={setToast} apiError={apiError} />}</div>
    </main>
    {toast && <div className="toast-message" role="status"><Check />{toast}<button aria-label="Dismiss notification" onClick={() => setToast('')}><X /></button></div>}
  </div>
}

function HelixAuthShell({ mode, children }: { mode: 'login' | 'register'; children: React.ReactNode }) {
  return <div className="helix-auth-shell">
    <header className="helix-topbar">
      <div className="helix-topbar-inner">
        <Link href="/login" className="brand-lockup"><span className="brand-symbol"><img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" /></span><span className="brand-type"><span style={{ color: '#dc2626' }}>re</span>admit<span style={{ color: '#0f172a' }}>AI</span></span></Link>
        <div className="helix-actions">
          <Link href="/login" className={mode === 'login' ? 'primary-button helix-auth-nav-btn' : 'secondary-button helix-auth-nav-btn'}>Sign in</Link>
          <Link href="/register" className={mode === 'register' ? 'primary-button helix-auth-nav-btn' : 'secondary-button helix-auth-nav-btn'}>Create account <ArrowRight /></Link>
        </div>
      </div>
    </header>
    <main className="helix-auth-main">
      <div className="helix-auth-grid">
        <section className="helix-auth-hero">
          <span className="helix-pill-badge"><Activity /> Better Follow-Up, Brighter Outcomes</span>
          <h1>Advanced Care<br />for <span>Healthier</span><br />Recovery</h1>
          <p>Bring 30-day readmission risk insights, prioritized follow-up lists, and care team coordination into one thoughtful workspace.</p>
          <div className="helix-auth-mini-grid">
            <div className="helix-auth-mini mint"><ClipboardList /><div><b>Weekly Call List</b><span>Top-50 prioritized</span></div></div>
            <div className="helix-auth-mini sky"><Activity /><div><b>Risk &amp; Explainability</b><span>Calibrated estimates</span></div></div>
            <div className="helix-auth-mini sage"><HeartPulse /><div><b>Interventions</b><span>Outcome tracking</span></div></div>
            <div className="helix-auth-mini cream"><ShieldCheck /><div><b>Staff RBAC</b><span>MongoDB backed</span></div></div>
          </div>
        </section>
        <section className="helix-auth-card">
          {children}
        </section>
      </div>
      <section className="helix-footer-banner helix-auth-banner">
        <div className="helix-banner-brand"><span className="brand-symbol"><img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" /></span><div><b>Your Care<br />Our Mission</b></div></div>
        <p>Synthetic-data prototype for care coordination workflows · Not for clinical use.</p>
        <Link href={mode === 'login' ? '/register' : '/login'} className="helix-banner-btn">{mode === 'login' ? 'Create an Account' : 'Sign in Instead'} <ArrowRight /></Link>
      </section>
    </main>
  </div>
}

function LoginPage({ email, password, hospitalName, patientMode, patientId, setEmail, setPassword, setHospitalName, setPatientMode, setPatientId, onSubmit, onPatientSubmit, busy, error }: { email: string; password: string; hospitalName: string; patientMode: boolean; patientId: string; setEmail: (v: string) => void; setPassword: (v: string) => void; setHospitalName: (v: string) => void; setPatientMode: (v: boolean) => void; setPatientId: (v: string) => void; onSubmit: (e: React.FormEvent<HTMLFormElement>) => void; onPatientSubmit: (e: React.FormEvent<HTMLFormElement>) => void; busy: boolean; error: string }) {
  const [expired, setExpired] = useState(false)
  useEffect(() => { setExpired(new URLSearchParams(window.location.search).has('reason')) }, [])
  return <HelixAuthShell mode="login">
    <div className="login-heading"><div className="login-welcome-icon">{patientMode ? <FileText /> : <Stethoscope />}</div><div className="eyebrow">{patientMode ? 'PATIENT PORTAL' : 'STAFF PORTAL'}</div><h2>{patientMode ? 'Patient Login' : 'Welcome back'}</h2><p>{patientMode ? 'Enter your Patient ID to view and download your medical reports.' : 'Sign in with your hospital/clinic name and official clinic email.'}</p></div>
    {expired && <div className="form-alert"><AlertCircle />Your session has expired. Please sign in again.</div>}
    {error && <div className="form-alert"><AlertCircle />{error}</div>}
    {patientMode ? (
      <form className="login-form" onSubmit={onPatientSubmit} noValidate>
        <label htmlFor="patient-login-id">Patient ID</label>
        <input id="patient-login-id" type="text" placeholder="e.g. SYN-EST-EDCB84" value={patientId} onChange={(e) => setPatientId(e.target.value)} required />
        <button className="primary-button login-submit" type="submit" disabled={busy}>{busy ? 'Opening dashboard…' : 'Login with Patient ID'}<ArrowRight /></button>
      </form>
    ) : (
      <form className="login-form" onSubmit={onSubmit} noValidate>
        <label htmlFor="hospital">Hospital / Clinic name (required for Clinician)</label>
        <input id="hospital" type="text" placeholder="e.g. Apollo Heart Clinic" value={hospitalName} onChange={(e) => setHospitalName(e.target.value)} />
        <label htmlFor="email">Clinic / Work email</label>
        <input id="email" type="email" autoComplete="username" placeholder="doctor@cityhospital.org" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <label htmlFor="password">Password</label>
        <input id="password" type="password" autoComplete="current-password" placeholder="Enter your password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        <button className="primary-button login-submit" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}<ArrowRight /></button>
      </form>
    )}
    <div className="login-no-signup" style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '10px' }}>
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}><ShieldCheck /> New staff member? <Link href="/register" className="text-link">Create an account</Link></span>
      <button type="button" className="secondary-button" onClick={() => setPatientMode(!patientMode)}>
        {patientMode ? 'Staff Login' : 'Patient Login'}
      </button>
    </div>
  </HelixAuthShell>
}

function RegisterPage({ name, email, password, role, hospitalName, patientId, setName, setEmail, setPassword, setRole, setHospitalName, setPatientId, onSubmit, busy, error }: { name: string; email: string; password: string; role: Role; hospitalName: string; patientId: string; setName: (v: string) => void; setEmail: (v: string) => void; setPassword: (v: string) => void; setRole: (v: Role) => void; setHospitalName: (v: string) => void; setPatientId: (v: string) => void; onSubmit: (e: React.FormEvent<HTMLFormElement>) => void; busy: boolean; error: string }) {
  return <HelixAuthShell mode="register">
    <div className="login-heading"><div className="login-welcome-icon"><Users /></div><div className="eyebrow">STAFF &amp; PATIENT PORTAL</div><h2>Create account</h2><p>Register your workspace account to open the dashboard.</p></div>
    {error && <div className="form-alert"><AlertCircle />{error}</div>}
    <form className="login-form" onSubmit={onSubmit} noValidate>
      <label htmlFor="reg-name">Full name</label>
      <input id="reg-name" type="text" autoComplete="name" placeholder="Nurse Alex Rivera" value={name} onChange={(e) => setName(e.target.value)} required />
      <label htmlFor="reg-role">Role</label>
      <select id="reg-role" value={role} onChange={(e) => setRole(e.target.value as Role)}><option value="clinician">Clinician / Clinic</option><option value="nurse">Nurse</option><option value="pharmacist">Pharmacist</option><option value="care_team">Care team</option><option value="patient">Patient</option><option value="admin">Administrator</option></select>
      {role === 'clinician' && <>
        <label htmlFor="reg-hospital">Hospital / Clinic name</label>
        <input id="reg-hospital" type="text" placeholder="e.g. City Heart Clinic" value={hospitalName} onChange={(e) => setHospitalName(e.target.value)} required />
      </>}
      {role === 'patient' && <>
        <label htmlFor="reg-patient-id">Patient ID</label>
        <input id="reg-patient-id" type="text" placeholder="e.g. SYN-EST-74A083" value={patientId} onChange={(e) => setPatientId(e.target.value)} required />
      </>}
      <label htmlFor="reg-email">{role === 'clinician' ? 'Clinic / Hospital email (no personal @gmail.com)' : role === 'patient' ? 'Email address' : 'Work email'}</label>
      <input id="reg-email" type="email" autoComplete="email" placeholder={role === 'clinician' ? 'doctor@cityclinic.org' : role === 'patient' ? 'patient@example.com' : 'name@organization.org'} value={email} onChange={(e) => setEmail(e.target.value)} required />
      <label htmlFor="reg-password">Password (min 8 chars)</label>
      <input id="reg-password" type="password" autoComplete="new-password" placeholder="Create a strong password" value={password} onChange={(e) => setPassword(e.target.value)} minLength={8} required />
      <button className="primary-button login-submit" type="submit" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}<ArrowRight /></button>
    </form>
    <div className="login-no-signup"><ShieldCheck /> Already have an account? <Link href="/login" className="text-link">Sign in</Link></div>
  </HelixAuthShell>
}

    function PageContent({ path, role, staff, onToast, apiError }: { path: string; role: Role; staff: Staff; onToast: (v: string) => void; apiError: string }) {
      if (path === '/emergencies') return ['admin', 'clinician', 'care_team', 'nurse'].includes(role) ? <EmergencyQueueView api={api} role={role} onToast={onToast} onNotificationsChanged={() => void mutate('/api/notifications?limit=25')} /> : <AccessDenied />
      if (path === '/ai-prioritization') return ['admin', 'clinician', 'care_team', 'nurse'].includes(role) ? <AiPrioritizationView api={api} onToast={onToast} /> : <AccessDenied />
      if (path === '/predict') return <PredictionPage onToast={onToast} />
      if (path === '/patients') return <PatientsPage role={role} onToast={onToast} />
      if (path === '/repeat-visits') return ['admin', 'clinician'].includes(role) ? <RepeatVisitAnalyticsPage /> : <AccessDenied />
      if (path === '/caregap') return <CareGapPage role={role} staff={staff} onToast={onToast} />
      if (path === '/pharmacy') return ['admin', 'pharmacist', 'clinician'].includes(role) ? <PharmacyPage role={role} staff={staff} onToast={onToast} /> : <AccessDenied />
      if (path.startsWith('/patients/') && path.length > '/patients/'.length) {
        const pid = decodeURIComponent(path.slice('/patients/'.length))
        if (pid.toUpperCase().startsWith('IPD-')) return <H3Patient360View encounterId={pid} api={api} onToast={onToast} />
        return <Patient360Page patientId={pid} role={role} staff={staff} onToast={onToast} />
      }
      if (path === '/call-list') return <CallListPage role={role} onToast={onToast} />
      if (path === '/interventions') return <InterventionsPage role={role} onToast={onToast} />
      if (path === '/my-reports') return role === 'patient' ? <PatientMedicalReportsPage onToast={onToast} patientName={staff.name || staff.full_name} patientId={staff.patient_id} /> : <AccessDenied />
      if (path === '/monitoring') return <MonitoringPage role={role} onToast={onToast} />
      if (path === '/competition-h3') return ['admin', 'clinician', 'care_team'].includes(role) ? <CompetitionH3View api={api} role={role as 'admin' | 'clinician' | 'care_team'} onToast={onToast} /> : <AccessDenied />
      if (path === '/admin') return <AdminPage onToast={onToast} />
      return <OverviewPage role={role} staff={staff} apiError={apiError} />
    }

    function PageHeading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) { return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action && <div className="heading-action">{action}</div>}</div> }
    function MetricCard({ label, value, detail, icon: Icon, tint = 'teal', trend }: { label: string; value: string; detail: string; icon: React.ElementType; tint?: string; trend?: string }) { return <article className="metric-card"><div className="metric-top"><span>{label}</span><span className={`metric-icon ${tint}`}><Icon /></span></div><div className="metric-value tabular">{value}</div><div className="metric-bottom"><span>{detail}</span>{trend && <span className="metric-trend"><ArrowUpRight />{trend}</span>}</div></article> }
    function EmptyState({ title, detail, icon: Icon = ClipboardList }: { title: string; detail: string; icon?: React.ElementType }) { return <div className="empty-state"><span className="empty-icon"><Icon /></span><b>{title}</b><p>{detail}</p></div> }
    function ErrorBanner({ error, retry }: { error: string; retry?: () => void }) { if (!error) return null; return <div className="error-banner" role="alert"><AlertCircle /><span>{error}</span>{retry && <button onClick={retry}>Try again</button>}</div> }
    function useApiData<T>(path: string, refreshKey = 0, enabled = true) { const key = enabled ? [path, refreshKey] as const : null; const { data, error, isLoading, mutate: revalidate } = useSWR<T>(key, ([url]) => api<T>(url), { revalidateOnFocus: false, shouldRetryOnError: false }); const reload = useCallback(() => { void revalidate() }, [revalidate]); return { data: data ?? null, loading: isLoading, error: error instanceof Error ? error.message : '', reload } }

    function OverviewPage({ role, staff, apiError }: { role: Role; staff: Staff; apiError: string }) {
      const { data: callData, loading: callLoading, error: callError } = useApiData<unknown>('/api/prioritization/weekly-call-list')
      const { data: monitorData, loading: monitorLoading, error: monitorError } = useApiData<Record<string, unknown>>(role === 'care_team' ? '/api/interventions/outcomes/summary' : '/api/monitoring/summary')
      const { data: outcomeData, loading: outcomeLoading, error: outcomeError } = useApiData<Record<string, any>>('/api/interventions/outcomes/summary')
      const { data: visitSummary, loading: visitSummaryLoading } = useApiData<Record<string, any>>('/api/visits/summary')
      const [rviStart, setRviStart] = useState('')
      const [rviEnd, setRviEnd] = useState('')
      const [rviCond, setRviCond] = useState('')
      const [rviMinVisits, setRviMinVisits] = useState('1')
      const [rviWindow, setRviWindow] = useState('30')
      const [rviIntStatus, setRviIntStatus] = useState('')
      const rviQs = new URLSearchParams({ min_visits: rviMinVisits || '1', readmission_window_days: rviWindow || '30', limit: '10' })
      if (rviStart) rviQs.set('start_date', rviStart)
      if (rviEnd) rviQs.set('end_date', rviEnd)
      if (rviCond.trim()) rviQs.set('condition', rviCond.trim())
      if (rviIntStatus) rviQs.set('intervention_status', rviIntStatus)
      const { data: rviOverview, loading: rviLoading } = useApiData<Record<string, any>>(`/api/analytics/repeat-visit-overview?${rviQs.toString()}`, 0, role !== 'care_team')
      const { data: careGapOverview, loading: cgLoading } = useApiData<Record<string, any>>('/api/analytics/care-gap-overview')
      const { data: emgDash } = useApiData<Record<string, any>>('/api/v1/emergencies/dashboard', 0, ['admin', 'clinician', 'care_team', 'nurse'].includes(role))
      const callCount = asList(callData).length
      const name = staff.name || staff.full_name || (staff.email || staff.email_normalized || 'User').split('@')[0]
      const outcomeByStatus = (outcomeData?.by_status as Record<string, number> | undefined) || {}
      const callRows = asList<Patient>(callData).slice(0, 5)
      const quickLinks = navItems.filter((item) => item.href !== '/' && item.roles.includes(role)).slice(0, 4)
      // Normalize staff name so "Dr." is not duplicated or truncated on space-split
      const cleanName = name.replace(/^(dr\.?\s*)+/i, '').trim() || 'Clinician'
      const greeting = `Good Morning, Dr. ${cleanName}`
      return <>
        <ErrorBanner error={apiError} />
        <section className="clinic-hero">
          <div className="clinic-hero-left">
            <span className="helix-pill-badge"><Activity /> Care Intelligence · {greeting}</span>
            <h1>ReadmitAI<br /><span>Precision</span><br />Follow-Up</h1>
            <p>Live 30-day readmission risk estimates, prioritized weekly follow-ups, and care team interventions in one unified workspace.</p>
            <div className="helix-hero-cta">
              <Link className="primary-button" href="/call-list">Explore Weekly List <ArrowRight /></Link>
              <Link className="secondary-button" href={role === 'care_team' ? '/interventions' : '/predict'}>{role === 'care_team' ? 'View Interventions' : 'Generate Risk Estimate'}</Link>
            </div>
            <div className="clinic-hero-metrics">
              <div>
                <strong>{callLoading ? '—' : String(callCount)}</strong>
                <span>Priority Follow-ups</span>
              </div>
              <div>
                <strong>{monitorLoading ? '—' : percent((monitorData?.score_summary as Record<string, unknown> | undefined)?.mean_probability ?? monitorData?.mean_score)}</strong>
                <span>Mean Risk</span>
              </div>
              <div>
                <strong>{monitorLoading ? '—' : number(monitorData?.total_predictions ?? monitorData?.prediction_count)}</strong>
                <span>Predictions</span>
              </div>
            </div>
          </div>
          <div className="clinic-hero-right" style={{ background: '#ffffff' }}>
            <div className="clinic-hero-img-wrap" style={{ background: '#ffffff', display: 'grid', placeItems: 'center', padding: '24px', height: '100%' }}>
              <img className="clinic-hero-img" src="/images/hero-logo.png" alt="ReadmitAI logo" style={{ objectFit: 'contain', maxWidth: '86%', maxHeight: '86%' }} />
            </div>
          </div>
        </section>

        <div className="clinic-bento-grid">
          <Link href="/call-list" className="clinic-num-card">
            <div className="clinic-num-top">
              <span className="clinic-num-index">01</span>
              <span className="clinic-arrow-circle"><ArrowRight /></span>
            </div>
            <h3>{callLoading ? '—' : String(callCount)} Priority</h3>
            <p>{callError ? 'Call list unavailable' : 'Ranked patients on this week’s follow-up list.'}</p>
            <div className="clinic-card-foot"><ClipboardList /><span>Weekly Call List</span></div>
          </Link>
          <Link href={role === 'care_team' ? '/interventions' : '/monitoring'} className="clinic-num-card clinic-blue-tile">
            <div className="clinic-num-top">
              <span className="clinic-num-index">02</span>
              <span className="clinic-arrow-circle"><ArrowRight /></span>
            </div>
            <h3>{role === 'care_team' ? (outcomeLoading ? '—' : number(outcomeByStatus.in_progress)) : (monitorLoading ? '—' : number(monitorData?.total_predictions ?? monitorData?.prediction_count))} {role === 'care_team' ? 'In Progress' : 'Monitored'}</h3>
            <p>{role === 'care_team' ? 'Active care coordination tasks.' : 'Predictions tracked across the selected window.'}</p>
            <div className="clinic-card-foot"><Activity /><span>{role === 'care_team' ? 'Care Coordination' : 'Model Monitoring'}</span></div>
          </Link>
          <Link href={role === 'care_team' ? '/call-list' : '/predict'} className="clinic-num-card">
            <div className="clinic-num-top">
              <span className="clinic-num-index">03</span>
              <span className="clinic-arrow-circle"><ArrowRight /></span>
            </div>
            <h3>{monitorLoading ? '—' : percent((monitorData?.score_summary as Record<string, unknown> | undefined)?.mean_probability ?? monitorData?.mean_score)} Mean Risk</h3>
            <p>Average 30-day model probability estimate.</p>
            <div className="clinic-card-foot"><Gauge /><span>Risk &amp; Explainability</span></div>
          </Link>
          <Link href="/interventions" className="clinic-num-card">
            <div className="clinic-num-top">
              <span className="clinic-num-index">04</span>
              <span className="clinic-arrow-circle"><ArrowRight /></span>
            </div>
            <h3>{outcomeLoading ? '—' : number(outcomeByStatus.completed)} Completed</h3>
            <p>{outcomeError ? 'Outcome data unavailable' : `${number(outcomeByStatus.in_progress)} currently in progress.`}</p>
            <div className="clinic-card-foot"><Check /><span>Interventions &amp; Outcomes</span></div>
          </Link>
        </div>

        <div className="overview-grid" style={{ marginBottom: '16px' }}>
          <section className="surface-card call-card">
            <div className="section-heading">
              <div><div className="eyebrow">WEEKLY ROUTINE FOLLOW-UP</div><h2>{Math.min(callCount, 50)} / 50 Patients Selected</h2><p>{callCount >= 50 ? 'Capacity Full — Emergency overflow remains open.' : 'Routine weekly follow-up queue (max 50/week).'}</p></div>
              <Link href="/call-list" className="text-link">Weekly list <ArrowRight /></Link>
            </div>
          </section>
          {['admin', 'clinician', 'care_team', 'nurse'].includes(role) && (
            <section className="surface-card actions-card" style={{ borderColor: '#fecaca' }}>
              <div className="section-heading">
                <div><div className="eyebrow" style={{ color: '#dc2626' }}>EMERGENCY CASES (UNLIMITED OVERFLOW)</div><h2 style={{ color: '#991b1b' }}>{emgDash?.emergency_queue_active ?? 0} Active Emergency Cases</h2><p>{emgDash?.awaiting_clinical_assessment ?? 0} awaiting clinical assessment · {emgDash?.critical_cases ?? 0} critical</p></div>
                <Link href="/emergencies" className="text-link" style={{ color: '#dc2626' }}>Emergency Queue <ArrowRight /></Link>
              </div>
            </section>
          )}
        </div>
        <div className="overview-grid"><section className="surface-card call-card"><div className="section-heading"><div><div className="eyebrow">THIS WEEK</div><h2>Priority follow-ups</h2><p>Ranked by model-estimated 30-day readmission risk.</p></div><Link href="/call-list" className="text-link">View call list <ArrowRight /></Link></div>{callRows.length ? <div className="table-wrap"><table><thead><tr><th>Rank</th><th>Patient reference</th><th>Discharged</th><th>Estimated risk</th></tr></thead><tbody>{callRows.map((row, i) => { const score = row.probability ?? row.readmission_probability ?? row.risk_probability ?? row.risk_score; return <tr key={row.patient_id || i}><td><span className="rank-pill">{row.rank ?? i + 1}</span></td><td><Link className="patient-link" href={`/patients/${encodeURIComponent(row.patient_id)}`}>{row.patient_name || row.patient_id}</Link></td><td>{dateLabel(row.discharge_date)}</td><td><RiskMeter value={score} /></td></tr> })}</tbody></table></div> : <EmptyState title={callLoading ? 'Loading priority list…' : 'No call list available yet'} detail={callError ? 'The weekly list could not be loaded from the service.' : 'When the service returns prioritized records, they will appear here.'} />}</section>
          <section className="surface-card actions-card"><div className="section-heading"><div><div className="eyebrow">CARE COORDINATION</div><h2>Intervention outcomes</h2><p>Live follow-up breakdown</p></div><Link href="/interventions" className="text-link">Explore <ArrowRight /></Link></div><div className="outcome-bars"><OutcomeBar label="Completed" value={outcomeByStatus.completed} tint="green" /><OutcomeBar label="In progress" value={outcomeByStatus.in_progress} tint="blue" /><OutcomeBar label="Pending" value={outcomeByStatus.pending} tint="amber" /></div><div className="quick-links" style={{ marginTop: '18px' }}>{quickLinks.slice(0, 3).map(({ label, href, icon: Icon }) => <Link href={href} key={href} className="quick-link"><span className="quick-icon"><Icon /></span><span><b>{label}</b><small>{href === '/predict' ? 'Estimate risk and review contributing factors' : href === '/call-list' ? 'Review prioritized follow-ups' : 'Review your team’s latest activity'}</small></span><ArrowRight /></Link>)}</div></section></div>

        <section className="surface-card full-card" style={{ marginTop: '18px' }}>
          <div className="section-heading">
            <div>
              <div className="eyebrow">HOSPITAL VISIT &amp; READMISSION TRACKING</div>
              <h2>Patient visits overview</h2>
              <p>Tracks unique patients, total hospital visits, returning vs. new patients, and 30-day readmissions from MongoDB (<code>patient_visits</code>).</p>
            </div>
            <Link href="/patients" className="text-link">Open directory <ArrowRight /></Link>
          </div>
          <div className="clinic-bento-grid" style={{ marginTop: '14px', marginBottom: 0 }}>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">PATIENTS</span></div>
              <h3>{visitSummaryLoading ? '—' : number(visitSummary?.total_unique_patients)} Unique</h3>
              <p>Distinct synthetic patients in <code>patient_records</code>.</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">VISITS</span></div>
              <h3>{visitSummaryLoading ? '—' : number(visitSummary?.total_hospital_visits)} Total</h3>
              <p>{visitSummaryLoading ? '—' : `${number(visitSummary?.subsequent_visits)} subsequent visits recorded.`}</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">COHORT</span></div>
              <h3>{visitSummaryLoading ? '—' : number(visitSummary?.returning_patients)} Returning</h3>
              <p>{visitSummaryLoading ? '—' : `${number(visitSummary?.new_patients)} new single-visit patients.`}</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">30-DAY</span></div>
              <h3>{visitSummaryLoading ? '—' : number(visitSummary?.readmissions_30d)} Readmissions</h3>
              <p>Admissions within 30 days of a prior recorded discharge.</p>
            </div>
          </div>
        </section>

        {role !== 'care_team' && <section className="surface-card full-card" style={{ marginTop: '18px' }}>
          <div className="section-heading">
            <div>
              <div className="eyebrow">LONGITUDINAL PATTERN ANALYTICS</div>
              <h2>Repeat-Visit Intelligence Overview</h2>
              <p>Filtered cohort metrics from MongoDB (<code>patient_visits</code>, <code>interventions</code>, <code>prediction_results</code>). Predictions are excluded from actual readmission counts.</p>
            </div>
            <Link href="/repeat-visits" className="text-link">Full analytics <ArrowRight /></Link>
          </div>
          <div className="filter-controls" style={{ marginTop: '12px', flexWrap: 'wrap' }}>
            <input aria-label="Start date" type="date" className="filter-select" value={rviStart} onChange={e => setRviStart(e.target.value)} />
            <input aria-label="End date" type="date" className="filter-select" value={rviEnd} onChange={e => setRviEnd(e.target.value)} />
            <input aria-label="Condition filter" placeholder="Filter condition…" className="filter-select" value={rviCond} onChange={e => setRviCond(e.target.value)} />
            <select aria-label="Minimum visits" className="filter-select" value={rviMinVisits} onChange={e => setRviMinVisits(e.target.value)}>
              <option value="1">1+ visits</option><option value="2">2+ visits (repeat)</option><option value="3">3+ visits</option>
            </select>
            <select aria-label="Readmission window" className="filter-select" value={rviWindow} onChange={e => setRviWindow(e.target.value)}>
              <option value="30">30-day window</option><option value="14">14-day window</option><option value="7">7-day window</option>
            </select>
            <select aria-label="Intervention status" className="filter-select" value={rviIntStatus} onChange={e => setRviIntStatus(e.target.value)}>
              <option value="">All intervention statuses</option><option value="pending">Pending</option><option value="in_progress">In progress</option><option value="completed">Completed</option><option value="unreachable">Unreachable</option>
            </select>
          </div>
          <div className="clinic-bento-grid" style={{ marginTop: '14px', marginBottom: 0 }}>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">REPEAT</span></div>
              <h3>{rviLoading ? '—' : number(rviOverview?.patients_with_multiple_visits)} Patients</h3>
              <p>Patients with 2+ recorded visits ({rviLoading ? '—' : number(rviOverview?.total_subsequent_visits)} subsequent visits).</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">{rviWindow}-DAY</span></div>
              <h3>{rviLoading ? '—' : number(rviOverview?.confirmed_qualifying_readmissions)} Readmissions</h3>
              <p>Confirmed qualifying inpatient readmissions ({rviLoading ? '—' : number(rviOverview?.undetermined_encounters)} undetermined).</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">GAPS</span></div>
              <h3>{rviLoading ? '—' : number(rviOverview?.patients_with_pending_intervention_gaps)} Patients</h3>
              <p>Outstanding interventions pending before a subsequent visit.</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">CONDITIONS</span></div>
              <h3>{rviLoading ? '—' : (asList<any>(rviOverview?.repeated_conditions)[0]?.condition || 'None')}</h3>
              <p>{asList<any>(rviOverview?.repeated_conditions)[0] ? `${asList<any>(rviOverview?.repeated_conditions)[0].visit_count} recurring visits` : 'No repeated recorded conditions in filter'}</p>
            </div>
          </div>
        </section>}

        <section className="surface-card full-card" style={{ marginTop: '18px' }}>
          <div className="section-heading">
            <div>
              <div className="eyebrow">CAREGAP AI · DISCHARGE FOLLOW-UP MONITORING</div>
              <h2>CareGap AI Overview</h2>
              <p>Monitors post-discharge follow-up plans, overdue tasks, and care coordination gaps from MongoDB.</p>
            </div>
            <Link href="/caregap" className="text-link">Open CareGap AI <ArrowRight /></Link>
          </div>
          <div className="clinic-bento-grid" style={{ marginTop: '14px', marginBottom: 0 }}>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">ACTIVE GAPS</span></div>
              <h3>{cgLoading ? '—' : number(careGapOverview?.total_active_gaps)} Open</h3>
              <p>{cgLoading ? '—' : `${number(careGapOverview?.high_priority_gaps)} high-priority care gaps.`}</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">OVERDUE</span></div>
              <h3>{cgLoading ? '—' : number(careGapOverview?.overdue_tasks)} Overdue</h3>
              <p>{cgLoading ? '—' : `${number(careGapOverview?.tasks_due_today)} due today · ${number(careGapOverview?.unassigned_tasks)} unassigned.`}</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">COMPLETED</span></div>
              <h3>{cgLoading ? '—' : number(careGapOverview?.completed_tasks)} Tasks</h3>
              <p>{cgLoading ? '—' : `${number(careGapOverview?.task_completion_rate, 1)}% task completion rate.`}</p>
            </div>
            <div className="clinic-num-card">
              <div className="clinic-num-top"><span className="clinic-num-index">RESOLVED</span></div>
              <h3>{cgLoading ? '—' : `${number(careGapOverview?.care_gap_resolution_rate, 1)}%`} Rate</h3>
              <p>{cgLoading ? '—' : `${number(careGapOverview?.resolved_gaps)} resolved care gaps.`}</p>
            </div>
          </div>
        </section>

        <section className="helix-footer-banner">
          <div className="helix-banner-brand"><span className="brand-symbol"><img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" /></span><div><b>Your Care<br />Our Mission</b></div></div>
          <p>Take the next step toward proactive follow-up. Review this week’s prioritized synthetic records or run a new risk estimate.</p>
          <Link href={role === 'care_team' ? '/call-list' : '/predict'} className="helix-banner-btn">{role === 'care_team' ? 'Open Call List' : 'Generate Risk Estimate'} <ArrowRight /></Link>
        </section>
      </>
    }
    function RiskMeter({ value }: { value: unknown }) { return <RiskMeterBar value={value} /> }
    function OutcomeBar({ label, value, tint }: { label: string; value: unknown; tint: string }) { return <div className="outcome-row"><span>{label}</span><div className="outcome-track"><i className={tint} style={{ width: typeof value === 'number' ? `${Math.min(value, 100)}%` : '0%' }} /></div><b className="tabular">{number(value)}</b></div> }

    function PatientsPage({ role, onToast }: { role: Role; onToast: (v: string) => void }) {
      const [dirTab, setDirTab] = useState<'hospital' | 'h3_monday'>('hospital');
      const [search, setSearch] = useState('');
      const [riskTier, setRiskTier] = useState('');
      const [h3Week, setH3Week] = useState('');
      const [h3Staff, setH3Staff] = useState('');
      const [refresh, setRefresh] = useState(0);
      const [showCreate, setShowCreate] = useState(false);
      const [editing, setEditing] = useState<any>(null);
      const [createPhoto, setCreatePhoto] = useState<string>('');
      const [editPhoto, setEditPhoto] = useState<string>('');
      const [busy, setBusy] = useState(false);
      const qs = new URLSearchParams({ limit: '50' });
      if (search.trim()) qs.set('search', search.trim());
      if (riskTier) qs.set('risk_tier', riskTier);
      const { data, loading, error, reload } = useApiData<unknown>(`/api/patients?${qs.toString()}`, refresh);
      const canSeeH3 = ['admin', 'clinician', 'care_team'].includes(role);
      const h3Qs = new URLSearchParams();
      if (h3Week) h3Qs.set('week_start', h3Week);
      if (h3Staff) h3Qs.set('assigned_staff', h3Staff);
      const { data: h3Data, loading: h3Loading, error: h3Error, reload: h3Reload } = useApiData<any>(`/api/v1/competition/h3/prioritization/weekly${h3Qs.toString() ? `?${h3Qs.toString()}` : ''}`, refresh, canSeeH3 && dirTab === 'h3_monday');
      const h3Weeks: string[] = asList<string>(h3Data?.weeks);
      const h3Items = asList<any>(h3Data?.items).filter((it: any) => {
        const q = search.trim().toLowerCase();
        if (!q) return true;
        return [it.encounter_id, it.patient_id, it.department, it.primary_dx_code, it.primary_dx_desc, it.assigned_staff].some(v => String(v || '').toLowerCase().includes(q));
      });
      const rows = asList<any>(data);
      const canManage = role === 'admin' || role === 'clinician';

      async function createPatient(e: React.FormEvent<HTMLFormElement>) {
        e.preventDefault(); setBusy(true);
        const f = new FormData(e.currentTarget);
        try {
          await api('/api/patients', {
            method: 'POST', body: JSON.stringify({
              patient_name: String(f.get('patient_name') || '').trim(),
              ...(createPhoto ? { patient_photo: createPhoto } : {}),
              disease_type: String(f.get('disease_type') || '').trim() || null,
              status: f.get('status') || 'discharged',
              discharge_date: f.get('discharge_date'),
              age: Number(f.get('age')),
              sex: f.get('sex'),
              payer: f.get('payer'),
              prior_admissions_12m: Number(f.get('prior_admissions_12m') || 0),
              ed_visits_12m: Number(f.get('ed_visits_12m') || 0),
              chronic_condition_count: Number(f.get('chronic_condition_count') || 0),
              length_of_stay_days: Number(f.get('length_of_stay_days') || 1),
              medication_count: Number(f.get('medication_count') || 0),
              discharge_disposition: f.get('discharge_disposition') || 'home',
              follow_up_scheduled: Number(f.get('follow_up_scheduled') || 0),
              primary_phone: String(f.get('primary_phone') || '').trim() || null,
              alternate_phone: String(f.get('alternate_phone') || '').trim() || null,
              email: String(f.get('email') || '').trim() || null,
              emergency_contact_name: String(f.get('emergency_contact_name') || '').trim() || null,
              emergency_contact_phone: String(f.get('emergency_contact_phone') || '').trim() || null,
              current_address: String(f.get('current_address') || '').trim() || null,
            })
          });
          setShowCreate(false); setCreatePhoto(''); setRefresh(refresh + 1); onToast('Patient record created in MongoDB.');
        } catch (err) { onToast(err instanceof Error ? err.message : 'Could not create patient.'); }
        finally { setBusy(false); }
      }

      async function updatePatient(e: React.FormEvent<HTMLFormElement>) {
        e.preventDefault(); if (!editing) return; setBusy(true);
        const f = new FormData(e.currentTarget);
        try {
          await api(`/api/patients/${encodeURIComponent(editing.patient_id)}`, {
            method: 'PATCH', body: JSON.stringify({
              patient_name: String(f.get('patient_name') || '').trim(),
              ...(editPhoto ? { patient_photo: editPhoto } : {}),
              disease_type: String(f.get('disease_type') || '').trim() || null,
              status: f.get('status'),
              primary_phone: String(f.get('primary_phone') || '').trim() || null,
              alternate_phone: String(f.get('alternate_phone') || '').trim() || null,
              email: String(f.get('email') || '').trim() || null,
              emergency_contact_name: String(f.get('emergency_contact_name') || '').trim() || null,
              emergency_contact_phone: String(f.get('emergency_contact_phone') || '').trim() || null,
              current_address: String(f.get('current_address') || '').trim() || null,
            })
          });
          setEditing(null); setEditPhoto(''); setRefresh(refresh + 1); onToast('Patient name & details updated.');
        } catch (err) { onToast(err instanceof Error ? err.message : 'Could not update patient.'); }
        finally { setBusy(false); }
      }

      return <><PageHeading eyebrow="PATIENT DIRECTORY" title="Patients" description="Search by patient name or ID, filter by risk tier, and open any Patient 360° profile." action={<div className="heading-action">{canManage && <button className="primary-button" onClick={() => setShowCreate(true)}><Plus />Create patient</button>}<button className="secondary-button" onClick={() => { reload(); if (dirTab === 'h3_monday') h3Reload() }}><Activity />Refresh</button></div>} /><div className="notice-callout"><ShieldCheck /><span>Directory data is synthetic and for workflow testing only. Do not enter real patient health information.</span></div>
        {canSeeH3 && <div className="tab-list" role="tablist"><button role="tab" aria-selected={dirTab === 'hospital'} className={dirTab === 'hospital' ? 'tab-active' : ''} onClick={() => setDirTab('hospital')}>Hospital Patients</button><button role="tab" aria-selected={dirTab === 'h3_monday'} className={dirTab === 'h3_monday' ? 'tab-active' : ''} onClick={() => setDirTab('h3_monday')}>Monday Morning Call List (Max 50 / Week)</button></div>}
        {dirTab === 'h3_monday' && canSeeH3 ? <section className="surface-card full-card"><div className="list-toolbar"><div><h2>Monday Morning Call List <span className="count-badge">{h3Loading ? '…' : h3Items.length}</span></h2><p>H3 prioritized patients (Max 50 / Week). Click 360° Profile to open any patient&apos;s full profile &amp; SHAP explanation.</p></div><div className="filter-controls"><label className="search-box search-3d"><Search /><input placeholder="Search IPD-..., UHID-..., dept…" value={search} onChange={e => setSearch(e.target.value)} /></label><select className="filter-select" value={h3Week || (h3Data?.selected_week || '')} onChange={e => setH3Week(e.target.value)}>{h3Weeks.map(w => <option key={w} value={w}>Week of {w}</option>)}</select><select className="filter-select" value={h3Staff} onChange={e => setH3Staff(e.target.value)}><option value="">All staff (50)</option><option value="Nurse 1">Nurse 1</option><option value="Nurse 2">Nurse 2</option><option value="Pharmacist">Pharmacist</option></select></div></div><ErrorBanner error={h3Error} retry={h3Reload} /><div className="table-wrap"><table><thead><tr><th>Rank</th><th>Encounter / Patient</th><th>Dept / Primary Dx</th><th>Discharge</th><th>Risk</th><th>Scheduled Call</th><th>Staff</th><th>Suggested Action</th><th>Status</th><th>Actions</th></tr></thead><tbody>{h3Items.map((it: any) => <tr key={it.encounter_id}><td><b>#{it.rank}</b></td><td><Link className="patient-link" href={`/patients/${encodeURIComponent(it.encounter_id)}`}><b>{it.patient_name || it.encounter_id}</b></Link><div><small><code>{it.encounter_id}</code></small></div></td><td>{it.department}<div><small>{it.primary_dx_code} · {it.n_discharge_medications} meds</small></div></td><td>{dateLabel(it.discharge_date)}</td><td><div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}><div style={{ width: '58px', height: '7px', borderRadius: '999px', background: '#e2e8f0', overflow: 'hidden' }}><div style={{ width: `${Math.min(100, Math.max(4, Math.round(Number(it.risk_score) * 100)))}%`, height: '100%', borderRadius: '999px', background: it.risk_category === 'critical' || it.risk_category === 'high' ? '#dc2626' : it.risk_category === 'moderate' ? '#d97706' : '#2563eb' }} /></div><b style={{ color: it.risk_category === 'critical' || it.risk_category === 'high' ? '#b91c1c' : it.risk_category === 'moderate' ? '#b45309' : '#1d4ed8' }}>{(Number(it.risk_score) * 100).toFixed(1)}%</b></div><div style={{ marginTop: '4px' }}><span className="status-pill" style={it.risk_category === 'critical' || it.risk_category === 'high' ? { background: '#fef2f2', color: '#b91c1c', border: '1px solid #fecaca' } : it.risk_category === 'moderate' ? { background: '#fffbeb', color: '#b45309', border: '1px solid #fde68a' } : { background: '#eff6ff', color: '#1d4ed8', border: '1px solid #bfdbfe' }}>{it.risk_category}</span></div></td><td><b>{it.call_schedule_label || 'Next-day urgent call'}</b><div><small>{it.scheduled_call_date || it.discharge_date}</small></div></td><td>{it.assigned_staff}</td><td><b>{it.suggested_intervention}</b><div><small>{(it.care_gaps || []).slice(0, 2).join(' · ') || 'No flags'}</small></div></td><td><span className={`status-pill status-${it.call_status === 'completed' ? 'completed' : 'pending'}`}>{it.call_status}</span></td><td><Link className="small-action" href={`/patients/${encodeURIComponent(it.encounter_id)}`}>360° Profile</Link></td></tr>)}</tbody></table>{h3Loading && <div className="table-loading"><div /><div /><div /></div>}{!h3Loading && !h3Items.length && <EmptyState title="No H3 call list records" detail="Open H3 Competition and click Sync H3 to MongoDB if needed." icon={Users} />}</div></section> : <>
          <ErrorBanner error={error} retry={reload} /><section className="surface-card full-card"><div className="list-toolbar"><div><h2>Patient directory <span className="count-badge">{loading ? '…' : (data as any)?.total ?? rows.length}</span></h2><p>Showing {rows.length} matching records from MongoDB.</p></div><div className="filter-controls"><label className="search-box search-3d"><Search /><input aria-label="Search by name or patient ID" placeholder="Search patient name or ID…" value={search} onChange={(e) => setSearch(e.target.value)} /></label><select aria-label="Filter by risk tier" className="filter-select" value={riskTier} onChange={(e) => setRiskTier(e.target.value)}><option value="">All risk tiers</option><option value="high">High (≥ 50%)</option><option value="moderate">Moderate (30–49%)</option><option value="normal">Normal (&lt; 30%)</option></select></div></div><div className="table-wrap"><table><thead><tr><th>Patient name</th><th>Patient ID</th><th>Visits / Customer</th><th>Status</th><th>Condition</th><th>Discharge date</th><th>Latest risk</th><th>Suggested Action</th><th>Actions</th></tr></thead><tbody>{rows.map((row, index) => { const prob = Number(row.latest_probability || 0); const meds = Number(row.medication_count || 0); const noFu = row.follow_up_scheduled === 0 || row.follow_up_scheduled === false; const actionTitle = noFu ? 'Follow-up scheduling assistance' : meds >= 5 ? 'Pharmacist medication reconciliation review' : prob >= 0.5 ? 'Urgent nurse follow-up call' : prob >= 0.3 ? '48-hour nurse follow-up call' : 'Standard discharge follow-up'; const actionSub = noFu ? 'Follow-up appointment not scheduled' : meds >= 5 ? `Polypharmacy (${meds} medications)` : prob >= 0.5 ? 'High 30-day readmission risk' : prob >= 0.3 ? 'Moderate readmission risk' : 'Routine monitoring'; return <tr key={`${row.patient_id}-${index}`}><td><div className="patient-name-cell"><PatientAvatar name={row.patient_name || row.patient_id} photo={row.patient_photo} size={36} /><div><Link className="patient-link" href={`/patients/${encodeURIComponent(row.patient_id)}`}>{row.patient_name || row.patient_id}</Link>{!row.patient_name && <small className="table-sub">Name not set</small>}</div></div></td><td>{row.patient_id || '—'}</td><td><span className={`status-pill ${(row.visit_count || 0) >= 2 ? 'status-completed' : 'status-pending'}`}>{(row.visit_count || 0) >= 2 ? `Returning · ${row.visit_count} visits` : (row.visit_count || 0) === 1 ? 'New Customer · Visit #1' : 'New Customer'}</span></td><td><span className={`status-pill status-${row.status || 'discharged'}`}>{String(row.status || 'discharged').replaceAll('_', ' ')}</span></td><td>{row.disease_type || '—'}</td><td>{dateLabel(row.discharge_date)}</td><td><RiskMeter value={row.latest_probability} /></td><td><b>{actionTitle}</b><div><small>{actionSub}</small></div></td><td><div className="admin-row-actions"><Link className="small-action" href={`/patients/${encodeURIComponent(row.patient_id)}`}>360° Profile</Link>{canManage && <button className="small-action" onClick={() => { setEditPhoto(row.patient_photo || ''); setEditing(row) }}>Edit</button>}</div></td></tr> })}</tbody></table>{loading && <div className="table-loading"><div /><div /><div /></div>}{!loading && !rows.length && <EmptyState title={error ? 'Patient directory unavailable' : search || riskTier ? 'No matching patients' : 'No patient records returned'} detail={error ? 'Try again when the service is available.' : 'Try adjusting your search or risk filter.'} icon={Users} />}</div></section></>}
        {showCreate && <div className="modal-backdrop" onClick={() => setShowCreate(false)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">NEW SYNTHETIC RECORD</div><h2>Create patient</h2></div><button className="icon-button" aria-label="Close" onClick={() => setShowCreate(false)}><X /></button></div><form className="stack-form" onSubmit={createPatient}><label>Patient name<input name="patient_name" required minLength={2} maxLength={100} placeholder="e.g. Demo Patient Alpha" /></label><label>Patient photo (optional)<div className="photo-upload-row"><PatientAvatar name="New" photo={createPhoto} size={44} /><input type="file" accept="image/*" onChange={async e => { const file = e.target.files?.[0]; if (file) { try { setCreatePhoto(await readPhotoAsDataUrl(file)) } catch { onToast('Could not read image.') } } }} />{createPhoto && <button type="button" className="small-action" onClick={() => setCreatePhoto('')}>Remove</button>}</div></label><label>Condition / disease type<input name="disease_type" maxLength={100} placeholder="e.g. Cardiovascular / Heart Failure" /></label><div className="prediction-fields"><label>Primary phone<input name="primary_phone" type="tel" maxLength={32} placeholder="e.g. +91-9876543210" /></label><label>Alternate phone<input name="alternate_phone" type="tel" maxLength={32} placeholder="Optional" /></label><label>Email address<input name="email" type="email" maxLength={160} placeholder="patient@example.com" /></label><label>Emergency contact name<input name="emergency_contact_name" maxLength={100} placeholder="e.g. Spouse / Guardian" /></label><label>Emergency contact phone<input name="emergency_contact_phone" type="tel" maxLength={32} placeholder="Optional" /></label><label>Current address<input name="current_address" maxLength={300} placeholder="City, State" /></label></div><div className="prediction-fields"><label>Age<input name="age" type="number" required min={0} max={120} defaultValue={55} /></label><label>Sex<select name="sex" required defaultValue="female"><option value="female">female</option><option value="male">male</option></select></label><label>Payer<select name="payer" required defaultValue="Medicare">{['Medicare', 'Medicaid', 'Private', 'Self-pay', 'Other'].map(p => <option key={p} value={p}>{p}</option>)}</select></label><label>Status<select name="status" defaultValue="discharged">{['discharged', 'active', 'follow_up', 'inactive'].map(s => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}</select></label><label>Discharge date<input name="discharge_date" type="date" required defaultValue={new Date().toISOString().slice(0, 10)} /></label><label>Length of stay (days)<input name="length_of_stay_days" type="number" min={1} max={365} defaultValue={3} /></label><label>Prior admissions (12m)<input name="prior_admissions_12m" type="number" min={0} defaultValue={1} /></label><label>ED visits (12m)<input name="ed_visits_12m" type="number" min={0} defaultValue={0} /></label><label>Chronic conditions<input name="chronic_condition_count" type="number" min={0} defaultValue={2} /></label><label>Medication count<input name="medication_count" type="number" min={0} defaultValue={5} /></label><label>Discharge disposition<select name="discharge_disposition" defaultValue="home">{['home', 'home_health', 'rehab', 'skilled_nursing', 'other'].map(d => <option key={d} value={d}>{d.replaceAll('_', ' ')}</option>)}</select></label><label>Follow-up scheduled<select name="follow_up_scheduled" defaultValue="1"><option value="1">Yes</option><option value="0">No</option></select></label></div><button className="primary-button" disabled={busy}>{busy ? 'Saving…' : 'Create patient record'}</button></form></section></div>}
        {editing && <div className="modal-backdrop" onClick={() => setEditing(null)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">UPDATE PATIENT</div><h2>{editing.patient_id}</h2></div><button className="icon-button" aria-label="Close" onClick={() => setEditing(null)}><X /></button></div><form className="stack-form" onSubmit={updatePatient}><label>Patient name<input name="patient_name" required minLength={2} maxLength={100} defaultValue={editing.patient_name || ''} placeholder="Enter patient name" /></label><label>Patient photo (optional)<div className="photo-upload-row"><PatientAvatar name={editing.patient_name || editing.patient_id} photo={editPhoto} size={44} /><input type="file" accept="image/*" onChange={async e => { const file = e.target.files?.[0]; if (file) { try { setEditPhoto(await readPhotoAsDataUrl(file)) } catch { onToast('Could not read image.') } } }} />{editPhoto && <button type="button" className="small-action" onClick={() => setEditPhoto('')}>Remove</button>}</div></label><label>Condition / disease type<input name="disease_type" maxLength={100} defaultValue={editing.disease_type || ''} /></label><label>Status<select name="status" defaultValue={editing.status || 'discharged'}>{['discharged', 'active', 'follow_up', 'inactive'].map(s => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}</select></label><button className="primary-button" disabled={busy}><Check />{busy ? 'Saving…' : 'Save changes'}</button></form></section></div>}
      </>
    }

    function Patient360Page({ patientId, role, staff, onToast }: { patientId: string; role: Role; staff: Staff; onToast: (v: string) => void }) {
      const [refresh, setRefresh] = useState(0);
      const { data, loading, error, reload } = useApiData<any>(`/api/patients/${encodeURIComponent(patientId)}`, refresh);
      const [tab, setTab] = useState<'overview' | 'visits' | 'history' | 'intelligence' | 'caregap' | 'pharmacy' | 'reports' | 'interventions' | 'timeline' | 'notes'>('overview');
      const canManage = role === 'admin' || role === 'clinician';
      const { data: rviData, loading: rviLoading, error: rviError } = useApiData<any>(`/api/patients/${encodeURIComponent(patientId)}/repeat-visit-intelligence`, refresh, canManage);
      const { data: cgData, loading: cgLoading, error: cgError } = useApiData<any>(`/api/patients/${encodeURIComponent(patientId)}/care-gaps`, refresh);
      const { data: phmData, loading: phmLoading, error: phmError } = useApiData<any>(`/api/patients/${encodeURIComponent(patientId)}/pharmacy`, refresh);
      const [selectedInvoiceOrder, setSelectedInvoiceOrder] = useState<any>(null);
      const [showPlanModal, setShowPlanModal] = useState(false);
      const [showTaskModal, setShowTaskModal] = useState(false);
      const [editingName, setEditingName] = useState(false);
      const [profilePhoto, setProfilePhoto] = useState('');
      const [showVisitModal, setShowVisitModal] = useState(false);
      const [visitIdemKey, setVisitIdemKey] = useState('');
      const [noteText, setNoteText] = useState('');
      const [editingNote, setEditingNote] = useState<any>(null);
      const [busy, setBusy] = useState(false);
      const canEditInterventions = role === 'admin' || role === 'care_team';

      function openNewVisitModal() {
        const key = (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') ? crypto.randomUUID() : `vis-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
        setVisitIdemKey(key);
        setShowVisitModal(true);
      }

      async function recordVisit(e: React.FormEvent<HTMLFormElement>) {
        e.preventDefault(); setBusy(true);
        const f = new FormData(e.currentTarget);
        const disDate = String(f.get('discharge_date') || '').trim();
        const disDisp = String(f.get('discharge_disposition') || '').trim();
        const losRaw = String(f.get('length_of_stay_days') || '').trim();
        try {
          const res = await api<any>(`/api/patients/${encodeURIComponent(patientId)}/visits`, {
            method: 'POST', body: JSON.stringify({
              visit_date: f.get('visit_date'),
              discharge_date: disDate || null,
              department: String(f.get('department') || '').trim() || null,
              reason_for_visit: String(f.get('reason_for_visit') || '').trim(),
              disease_type: String(f.get('disease_type') || '').trim() || null,
              admission_status: f.get('admission_status') || 'admitted',
              discharge_disposition: disDisp || null,
              length_of_stay_days: losRaw ? Number(losRaw) : null,
              idempotency_key: visitIdemKey || null,
            })
          });
          setShowVisitModal(false); setRefresh(r => r + 1);
          onToast(res.idempotent_replay ? `Visit #${res.visit_number} already recorded.` : `Visit #${res.visit_number} recorded in MongoDB.`);
        } catch (err) { onToast(err instanceof Error ? err.message : 'Could not record visit.'); }
        finally { setBusy(false); }
      }

      async function saveName(e: React.FormEvent<HTMLFormElement>) {
        e.preventDefault(); setBusy(true);
        const f = new FormData(e.currentTarget);
        try {
          await api(`/api/patients/${encodeURIComponent(patientId)}`, {
            method: 'PATCH', body: JSON.stringify({
              patient_name: String(f.get('patient_name') || '').trim(),
              ...(profilePhoto ? { patient_photo: profilePhoto } : {}),
              disease_type: String(f.get('disease_type') || '').trim() || null,
              status: f.get('status'),
              primary_phone: String(f.get('primary_phone') || '').trim() || null,
              alternate_phone: String(f.get('alternate_phone') || '').trim() || null,
              email: String(f.get('email') || '').trim() || null,
              emergency_contact_name: String(f.get('emergency_contact_name') || '').trim() || null,
              emergency_contact_phone: String(f.get('emergency_contact_phone') || '').trim() || null,
              current_address: String(f.get('current_address') || '').trim() || null,
            })
          });
          setEditingName(false); setRefresh(refresh + 1); onToast('Patient profile updated.');
        } catch (err) { onToast(err instanceof Error ? err.message : 'Could not update patient.'); }
        finally { setBusy(false); }
      }

      async function scoreNow(visitId?: string) {
        setBusy(true);
        try {
          const qs = visitId ? `?visit_id=${encodeURIComponent(visitId)}` : '';
          await api(`/api/patients/${encodeURIComponent(patientId)}/predict${qs}`, { method: 'POST' });
          setRefresh(r => r + 1); onToast(visitId ? 'New risk estimate linked to visit & patient.' : 'New prediction linked to patient.');
        } catch (err) { onToast(err instanceof Error ? err.message : 'Could not score patient.'); }
        finally { setBusy(false); }
      }

      async function addNote(e: React.FormEvent<HTMLFormElement>) {
        e.preventDefault(); if (!noteText.trim()) return; setBusy(true);
        try {
          await api(`/api/patients/${encodeURIComponent(patientId)}/notes`, { method: 'POST', body: JSON.stringify({ content: noteText.trim() }) });
          setNoteText(''); setRefresh(refresh + 1); onToast('Clinician note saved.');
        } catch (err) { onToast(err instanceof Error ? err.message : 'Could not save note.'); }
        finally { setBusy(false); }
      }

      async function saveNoteEdit(e: React.FormEvent<HTMLFormElement>) {
        e.preventDefault(); if (!editingNote) return; setBusy(true);
        const f = new FormData(e.currentTarget);
        try {
          await api(`/api/patients/${encodeURIComponent(patientId)}/notes/${encodeURIComponent(editingNote.id)}`, { method: 'PATCH', body: JSON.stringify({ content: String(f.get('content') || '').trim() }) });
          setEditingNote(null); setRefresh(refresh + 1); onToast('Note updated.');
        } catch (err) { onToast(err instanceof Error ? err.message : 'Could not update note.'); }
        finally { setBusy(false); }
      }

      if (loading) return <div className="loading-screen"><div className="loading-mark"><HeartPulse /></div><span>Loading Patient 360° profile…</span></div>;
      if (error || !data?.patient) return <><PageHeading eyebrow="PATIENT 360°" title="Patient not found" description="Could not load the requested synthetic patient record." action={<Link className="secondary-button" href="/patients"><ChevronLeft />Back to patients</Link>} /><ErrorBanner error={error || 'Patient record not found.'} retry={reload} /></>;

      const p = data.patient;
      const risk = data.risk_overview || {};
      const visitSummary = data.visit_summary || {};
      const visits = asList<any>(data.visits);
      const preds = asList<any>(risk.predictions);
      const interventions = asList<any>(data.interventions);
      const feedback = asList<any>(data.feedback);
      const notes = asList<any>(data.notes);
      const timeline = asList<any>(data.timeline);
      const displayName = p.patient_name || p.patient_id;
      const totalVisits = Number(visitSummary.total_visits ?? p.visit_count ?? visits.length ?? 0);
      const customerLabel = visitSummary.customer_label || (totalVisits >= 2 ? `Returning Customer · ${totalVisits} Visits` : totalVisits === 1 ? 'New Customer · Visit #1' : 'New Customer');

      return <>
        <PageHeading eyebrow="PATIENT 360° PROFILE" title={displayName} description={`ID: ${p.patient_id} · ${customerLabel} · Status: ${String(p.status || 'discharged').replaceAll('_', ' ')}${p.disease_type ? ` · ${p.disease_type}` : ''}`} action={<div className="heading-action"><Link className="secondary-button" href="/patients"><ChevronLeft />All patients</Link>{canManage && <button className="secondary-button" onClick={() => { setProfilePhoto(p.patient_photo || ''); setEditingName(true) }}>Edit name / details</button>}{canManage && <button className="secondary-button" disabled={busy} onClick={() => void scoreNow()}><Activity />Score &amp; save prediction</button>}{['admin', 'clinician', 'care_team', 'nurse'].includes(role) && <button className="secondary-button" type="button" onClick={() => setTab('reports')}><Upload />Upload Test Record</button>}{canManage && <button className="primary-button" disabled={busy} onClick={openNewVisitModal}><Plus />Record New Visit</button>}</div>} />
        <div className="notice-callout"><ShieldCheck /><span>{data.notice}</span></div>

        <div className="helix-four-cards">
          <div className="helix-specialty-card mint"><div className="helix-card-top"><span className="helix-card-icon"><Gauge /></span><span className={`status-pill status-${risk.risk_category || 'normal'}`}>{risk.risk_category || 'normal'}</span></div><h3 style={{ color: Number(risk.latest_probability ?? 0) < 0.30 ? '#16a34a' : Number(risk.latest_probability ?? 0) >= 0.50 ? '#dc2626' : '#d97706' }}>{percent(risk.latest_probability)}</h3><p>Latest 30-day risk ({risk.model_name || 'calibrated'} v{risk.model_version || '1.0.0'})</p></div>
          <div className="helix-specialty-card sky"><div className="helix-card-top"><span className="helix-card-icon"><CalendarDays /></span><span className={`status-pill ${totalVisits >= 2 ? 'status-completed' : 'status-pending'}`}>{totalVisits >= 2 ? `Returning (${totalVisits})` : 'New Customer'}</span></div><h3>{totalVisits} {totalVisits === 1 ? 'Visit' : 'Visits'}</h3><p>Admissions: {visitSummary.total_admissions ?? totalVisits} · Last: {visitSummary.latest_visit_date ? dateLabel(visitSummary.latest_visit_date) : '—'}</p></div>
          <div className="helix-specialty-card sage"><div className="helix-card-top"><span className="helix-card-icon"><Activity /></span></div><h3>{visitSummary.readmission_30d_count || 0} / {visitSummary.previous_readmissions ?? 0}</h3><p>Confirmed 30-day readmissions / Previous readmissions</p></div>
          <div className="helix-specialty-card cream"><div className="helix-card-top"><span className="helix-card-icon"><HeartPulse /></span></div><h3>{interventions.length} / {notes.length}</h3><p>Last discharge: {dateLabel(visitSummary.latest_discharge_date || p.discharge_date)} · {notes.length} notes</p></div>
        </div>

        <div className="tab-list" role="tablist">
          {[['overview', 'Overview & Risk'], ['visits', `Visits & Admissions (${visits.length})`], ['history', `Medical History (${asList<any>(data.medical_history?.chronological_records).length})`], ...(canManage ? [['intelligence', 'Repeat-Visit Intelligence']] : []), ['caregap', `CareGap AI (${asList<any>(cgData?.care_gaps).filter((g: any) => g.status === 'open').length})`], ['pharmacy', `Pharmacy & Billing (${asList<any>(phmData?.orders).length})`], ['reports', 'Medical Reports & Documents'], ['interventions', `Interventions & Feedback (${interventions.length})`], ['timeline', `Timeline (${timeline.length})`], ['notes', `Clinician Notes (${notes.length})`]].map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'tab-active' : ''} onClick={() => setTab(k as any)}>{l}</button>)}
        </div>

        {tab === 'overview' && <div className="overview-grid">
          <section className="surface-card call-card">
            <div className="section-heading"><div className="patient-name-cell"><PatientAvatar name={displayName} photo={p.patient_photo} size={58} /><div><div className="eyebrow">PATIENT OVERVIEW &amp; CLINICAL INDICATORS</div><h2>{displayName}</h2><p>Stored synthetic demographics and discharge attributes</p></div></div></div>
            <div className="breakdown-row"><span>Patient name</span><b>{p.patient_name || 'Not set (click Edit name)'}</b></div>
            <div className="breakdown-row"><span>Patient ID</span><b>{p.patient_id}</b></div>
            <div className="breakdown-row"><span>Primary phone</span><b>{p.primary_phone ? <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}><a href={`tel:${p.primary_phone}`} className="text-link">{p.primary_phone}</a><a href={`tel:${p.primary_phone}`} className="small-action">Call</a></span> : 'Not recorded (click Edit name / details)'}</b></div>
            {p.alternate_phone && <div className="breakdown-row"><span>Alternate phone</span><b><a href={`tel:${p.alternate_phone}`} className="text-link">{p.alternate_phone}</a></b></div>}
            {p.email && <div className="breakdown-row"><span>Email</span><b><a href={`mailto:${p.email}`} className="text-link">{p.email}</a></b></div>}
            {(p.emergency_contact_name || p.emergency_contact_phone) && <div className="breakdown-row"><span>Emergency contact</span><b>{p.emergency_contact_name || 'Contact'}{p.emergency_contact_phone ? ` · ${p.emergency_contact_phone}` : ''}</b></div>}
            {p.current_address && <div className="breakdown-row"><span>Address</span><b>{p.current_address}</b></div>}
            <div className="breakdown-row"><span>Age / Sex</span><b>{p.age} yrs · {p.sex}</b></div>
            <div className="breakdown-row"><span>Primary payer</span><b>{p.payer}</b></div>
            <div className="breakdown-row"><span>Condition / Disease</span><b>{p.disease_type || '—'}</b></div>
            <div className="breakdown-row"><span>Discharge date</span><b>{dateLabel(p.discharge_date)}</b></div>
            <div className="breakdown-row"><span>Discharge disposition</span><b>{String(p.discharge_disposition).replaceAll('_', ' ')}</b></div>
            <div className="breakdown-row"><span>Length of stay</span><b>{p.length_of_stay_days} days</b></div>
            <div className="breakdown-row"><span>Prior admissions (12m) / ED visits (12m)</span><b>{p.prior_admissions_12m} / {p.ed_visits_12m}</b></div>
            <div className="breakdown-row"><span>Chronic conditions / Medications</span><b>{p.chronic_condition_count} / {p.medication_count}</b></div>
            <div className="breakdown-row"><span>Follow-up scheduled</span><b>{p.follow_up_scheduled ? 'Yes' : 'No'}</b></div>
            <div className="breakdown-row"><span>Total hospital visits</span><b>{totalVisits} ({totalVisits >= 2 ? 'Returning Customer' : 'New Customer'})</b></div>
            <div className="breakdown-row"><span>Latest visit / admission</span><b>{visitSummary.latest_visit_date ? `${dateLabel(visitSummary.latest_visit_date)} (${visitSummary.current_admission_status || 'recorded'})` : '—'}</b></div>
            <div className="breakdown-row"><span>Record created</span><b>{p.created_at ? dateLabel(p.created_at) : 'Seeded dataset'}</b></div>
          </section>

          <section className="surface-card actions-card">
            <div className="section-heading"><div><div className="eyebrow">RISK HISTORY</div><h2>Prediction trend</h2><p>{preds.length ? 'Saved prediction scores over time' : 'Click Score & save prediction to record history'}</p></div></div>
            {preds.length ? <>
              <div className="histogram" style={{ height: '140px' }}>{preds.slice(0, 8).reverse().map((pr: any, i: number) => <div className="histogram-col" key={pr.id || i}><span>{percent(pr.probability)}</span><i style={{ height: `${Math.max(10, Math.round(pr.probability * 100))}%` }} /><small>{dateLabel(pr.created_at)}</small></div>)}</div>
              <div className="table-wrap" style={{ marginTop: '14px' }}><table><thead><tr><th>Date</th><th>Score</th><th>Tier</th><th>Version</th></tr></thead><tbody>{preds.map((pr: any) => <tr key={pr.id}><td>{dateLabel(pr.created_at)}</td><td><b>{percent(pr.probability)}</b></td><td>{pr.risk_tier}</td><td>v{pr.model_version}</td></tr>)}</tbody></table></div>
            </> : <EmptyState title="No saved predictions yet" detail="Use Score & save prediction above to persist a risk score for this patient." icon={Gauge} />}
          </section>
        </div>}

        {tab === 'history' && <div style={{ display: 'grid', gap: '16px' }}>
          <div className="overview-grid">
            <section className="surface-card call-card">
              <div className="section-heading"><div><div className="eyebrow">CLINICAL PROFILE</div><h2>Allergies &amp; Ongoing Treatments</h2></div></div>
              <div className="breakdown-row"><span>Allergies</span><b>{asList<string>(data.medical_history?.allergies).length ? asList<string>(data.medical_history?.allergies).join(', ') : 'None recorded'}</b></div>
              <div className="breakdown-row"><span>Ongoing treatments</span><b>{asList<string>(data.medical_history?.ongoing_treatments).length ? asList<string>(data.medical_history?.ongoing_treatments).join(', ') : 'None recorded'}</b></div>
              <div className="breakdown-row"><span>Total hospital visits</span><b>{totalVisits}</b></div>
              <div className="breakdown-row"><span>Total admissions</span><b>{visitSummary.total_admissions ?? totalVisits}</b></div>
              <div className="breakdown-row"><span>Previous readmissions</span><b>{visitSummary.previous_readmissions ?? 0}</b></div>
              <div className="breakdown-row"><span>Confirmed 30-day readmissions</span><b>{visitSummary.readmission_30d_count ?? 0}</b></div>
              <div className="breakdown-row"><span>Most recent visit</span><b>{visitSummary.latest_visit_date ? dateLabel(visitSummary.latest_visit_date) : '—'}</b></div>
              <div className="breakdown-row"><span>Most recent discharge</span><b>{dateLabel(visitSummary.latest_discharge_date || p.discharge_date)}</b></div>
            </section>
            <PatientContactCard patientId={p.patient_id} api={api} onToast={onToast} sourceModule="patient_360" />
          </div>
          <section className="surface-card full-card">
            <div className="section-heading"><div><div className="eyebrow">CHRONOLOGICAL MEDICAL HISTORY</div><h2>Diagnoses, Admissions, Medications, Consultations &amp; Reports</h2><p>Every record shows its date and authoritative source collection.</p></div></div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Date</th><th>Category</th><th>Title</th><th>Details</th><th>Source</th></tr></thead>
                <tbody>
                  {asList<any>(data.medical_history?.chronological_records).map((rec: any) => (
                    <tr key={rec.record_id}>
                      <td>{dateLabel(rec.date)}</td>
                      <td><span className="status-pill status-pending">{rec.category}</span></td>
                      <td><b>{rec.title}</b></td>
                      <td style={{ maxWidth: '380px', whiteSpace: 'normal' }}>{rec.details}</td>
                      <td><code>{rec.source}</code></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!asList<any>(data.medical_history?.chronological_records).length && <EmptyState title="No chronological medical history yet" detail="Visits, pharmacy orders, consultations, and medical reports will appear here." icon={FileText} />}
            </div>
          </section>
        </div>}

        {tab === 'visits' && <section className="surface-card full-card">
          <div className="section-heading">
            <div>
              <div className="eyebrow">HOSPITAL VISIT HISTORY · {customerLabel.toUpperCase()}</div>
              <h2>Visits &amp; admissions ({visits.length})</h2>
              <p>Every hospital visit for {p.patient_id} is stored as a separate record in MongoDB (<code>patient_visits</code>).</p>
            </div>
            {canManage && <button className="primary-button" disabled={busy} onClick={openNewVisitModal}><Plus />Record New Visit</button>}
          </div>
          {visits.length ? <div className="table-wrap" style={{ marginTop: '14px' }}><table><thead><tr><th>Visit #</th><th>Visit ID</th><th>Visit date</th><th>Discharge date</th><th>Department &amp; reason</th><th>Status</th><th>Associated risk</th><th>Actions</th></tr></thead><tbody>{visits.map((v: any) => { const latestPred = asList<any>(v.predictions)[0]; return <tr key={v.visit_id}><td><b>Visit #{v.visit_number}</b>{v.is_30d_readmission && <div><span className="status-pill status-high">30d readmission</span></div>}</td><td><code>{v.visit_id}</code></td><td>{dateLabel(v.visit_date)}</td><td>{dateLabel(v.discharge_date)}</td><td><b>{v.department || 'General'}</b><div><small>{v.reason_for_visit}</small>{v.disease_type && <small className="table-sub"> · {v.disease_type}</small>}</div></td><td><span className={`status-pill status-${v.admission_status || 'admitted'}`}>{String(v.admission_status || 'admitted').replaceAll('_', ' ')}</span></td><td>{latestPred ? <RiskMeter value={latestPred.probability} /> : <span className="table-sub">Not scored</span>}</td><td>{canManage && <button className="small-action" disabled={busy} onClick={() => void scoreNow(v.visit_id)}>Score visit</button>}</td></tr> })}</tbody></table></div> : <EmptyState title="No hospital visits recorded yet" detail="Click Record New Visit to add Visit #1 for this patient without duplicating their patient record." icon={CalendarDays} />}
        </section>}

        {tab === 'intelligence' && canManage && <div className="report-grid">
          <ErrorBanner error={rviError} />
          <section className="surface-card full-card">
            <div className="section-heading"><div><div className="eyebrow">LONGITUDINAL PATTERN INTELLIGENCE</div><h2>Repeat-Visit Intelligence</h2><p>{rviData?.notice || 'Evidence-backed longitudinal review of visits, conditions, intervention timing, and risk history.'}</p></div></div>
            {rviLoading ? <div className="table-loading"><div /><div /><div /></div> : rviData ? <>
              <div className="clinic-bento-grid" style={{ marginTop: '14px' }}>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">TOTAL</span></div><h3>{rviData.statistics?.total_hospital_visits ?? 0}</h3><p>Total hospital visits ({rviData.statistics?.total_admissions ?? 0} inpatient admissions)</p></div>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">REPEAT</span></div><h3>{rviData.statistics?.subsequent_visits ?? 0}</h3><p>Subsequent visits after index encounter</p></div>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">30-DAY</span></div><h3>{rviData.statistics?.recorded_readmissions ?? 0}</h3><p>Qualifying 30-day inpatient readmissions ({rviData.statistics?.undetermined_readmissions ?? 0} undetermined)</p></div>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">INTERVAL</span></div><h3>{rviData.statistics?.average_visit_interval_days !== null && rviData.statistics?.average_visit_interval_days !== undefined ? `${rviData.statistics.average_visit_interval_days}d` : 'N/A'}</h3><p>Average days between recorded visits</p></div>
              </div>
              <p style={{ fontSize: '12px', color: 'var(--muted)', marginBottom: '16px' }}>{rviData.readmission_definition}</p>

              <div className="overview-grid">
                <section className="surface-card call-card">
                  <div className="section-heading"><div><div className="eyebrow">PATTERN OBSERVATIONS</div><h3>Evidence-backed observations</h3><p>Observed patterns only — not medical diagnoses or causal findings.</p></div></div>
                  {asList<any>(rviData.pattern_observations).length ? asList<any>(rviData.pattern_observations).map((obs: any, idx: number) => <div className="history-item" key={idx}><span className="history-dot" /><div><b>{obs.description}</b><p><small>Method: {obs.calculation_method} · Supporting events: {obs.supporting_event_count}</small></p><p><small>Limitation: {obs.evidence_limitations}</small></p>{asList<string>(obs.relevant_visit_ids).length > 0 && <small>Visits: {obs.relevant_visit_ids.join(', ')}</small>}</div></div>) : <EmptyState title="No repeat-visit patterns detected yet" detail="Record additional visits, conditions, or interventions to surface longitudinal patterns." icon={Activity} />}
                </section>

                <section className="surface-card actions-card">
                  <div className="section-heading"><div><div className="eyebrow">RECURRING CONDITIONS</div><h3>Condition frequency</h3><p>{rviData.condition_patterns?.notice}</p></div></div>
                  {asList<any>(rviData.condition_patterns?.conditions).length ? <div className="outcome-bars">{asList<any>(rviData.condition_patterns?.conditions).map((c: any) => <div className="outcome-row" key={c.condition}><span>{c.condition} {c.is_recurring ? '(Recurring)' : ''}</span><div className="outcome-track"><i className={c.is_recurring ? 'amber' : 'blue'} style={{ width: `${Math.min(100, c.visit_count * 25)}%` }} /></div><b className="tabular">{c.visit_count}</b></div>)}</div> : <EmptyState title="No recorded conditions" detail="No disease_type values were recorded on visits." icon={HeartPulse} />}
                </section>
              </div>

              <div className="overview-grid" style={{ marginTop: '18px' }}>
                <section className="surface-card call-card">
                  <div className="section-heading"><div><div className="eyebrow">CARE COORDINATION TIMING</div><h3>Intervention gap analysis</h3><p>{rviData.intervention_gaps?.notice}</p></div><Link className="text-link" href="/interventions">Open interventions <ArrowRight /></Link></div>
                  <div className="breakdown-row"><span>Pending before subsequent visit</span><b>{rviData.intervention_gaps?.pending_before_subsequent_visit_count ?? 0}</b></div>
                  <div className="breakdown-row"><span>Completed before subsequent visit</span><b>{rviData.intervention_gaps?.completed_before_subsequent_visit_count ?? 0}</b></div>
                  <div className="breakdown-row"><span>Missing recorded outcomes</span><b>{rviData.intervention_gaps?.missing_outcome_count ?? 0}</b></div>
                  {asList<any>(rviData.intervention_gaps?.gaps).length > 0 && <div className="table-wrap" style={{ marginTop: '12px' }}><table><thead><tr><th>Type</th><th>Status</th><th>Gap category</th><th>Observation</th></tr></thead><tbody>{asList<any>(rviData.intervention_gaps?.gaps).map((g: any) => <tr key={g.intervention_id}><td>{String(g.intervention_type).replaceAll('_', ' ')}</td><td><span className={`status-pill status-${g.status}`}>{g.status}</span></td><td>{String(g.gap_category).replaceAll('_', ' ')}</td><td><small>{g.observation}</small></td></tr>)}</tbody></table></div>}
                </section>

                <section className="surface-card actions-card">
                  <div className="section-heading"><div><div className="eyebrow">PREDICTION COMPARISON</div><h3>Risk history over time</h3><p>{rviData.prediction_history?.notice}</p></div></div>
                  {asList<any>(rviData.prediction_history?.items).length ? <>
                    <div className="histogram" style={{ height: '130px' }}>{asList<any>(rviData.prediction_history?.items).slice(-8).map((pr: any, i: number) => <div className="histogram-col" key={pr.prediction_id || i}><span>{percent(pr.probability)}</span><i style={{ height: `${Math.max(10, Math.round(pr.probability * 100))}%` }} /><small>{dateLabel(pr.created_at)}</small></div>)}</div>
                    <div className="table-wrap" style={{ marginTop: '12px' }}><table><thead><tr><th>Date</th><th>Probability</th><th>Category</th><th>Change</th><th>Model</th></tr></thead><tbody>{asList<any>(rviData.prediction_history?.items).map((pr: any) => <tr key={pr.prediction_id}><td>{dateLabel(pr.created_at)}</td><td><b>{percent(pr.probability)}</b></td><td>{pr.risk_category}</td><td><small>{pr.risk_change_from_previous || '—'}</small></td><td>v{pr.model_version}</td></tr>)}</tbody></table></div>
                  </> : <EmptyState title="No prediction history" detail="Score this patient to compare risk estimates over time." icon={Gauge} />}
                </section>
              </div>

              <section className="surface-card full-card" style={{ marginTop: '18px' }}>
                <div className="section-heading"><div><div className="eyebrow">PATIENT JOURNEY TIMELINE</div><h3>Chronological encounter &amp; care sequence</h3><p>Ordered chronologically from MongoDB records.</p></div></div>
                <div style={{ marginTop: '12px' }}>{asList<any>(rviData.journey_timeline).map((ev: any, i: number) => <div className="history-item" key={i}><span className="history-dot" /><div><b>{ev.title}</b> <span className="status-pill status-pending">{ev.source_collection}</span><p>{ev.description}</p><small>{dateLabel(ev.timestamp)}</small></div></div>)}{!asList<any>(rviData.journey_timeline).length && <EmptyState title="No journey events" detail="No events found for this patient." />}</div>
              </section>
            </> : <EmptyState title="Repeat-Visit Intelligence unavailable" detail="Unable to load longitudinal intelligence." icon={Activity} />}
          </section>
        </div>}

        {tab === 'caregap' && <div className="report-grid">
          <ErrorBanner error={cgError} />
          <section className="surface-card full-card">
            <div className="section-heading">
              <div><div className="eyebrow">CAREGAP AI · DISCHARGE FOLLOW-UP MONITORING</div><h2>Discharge Follow-up &amp; Care Gaps</h2><p>{cgData?.notice || 'Monitors post-discharge follow-up plans, tasks, and detected care coordination gaps.'}</p></div>
              <div className="heading-action">
                {canManage && <button className="secondary-button" onClick={() => setShowPlanModal(true)}><Plus />Create follow-up plan</button>}
                {asList<any>(cgData?.discharge_plans).length > 0 && <button className="secondary-button" onClick={() => setShowTaskModal(true)}><Plus />Add task</button>}
                {canManage && <button className="primary-button" disabled={busy} onClick={async () => { setBusy(true); try { const res = await api<any>(`/api/care-gaps/detect?patient_id=${encodeURIComponent(patientId)}`, { method: 'POST' }); setRefresh(r => r + 1); onToast(`CareGap scan complete (${res.gaps_created} new gap(s)).`) } catch (e) { onToast(e instanceof Error ? e.message : 'Scan failed.') } finally { setBusy(false) } }}><Activity />Run CareGap scan</button>}
              </div>
            </div>
            {cgLoading ? <div className="table-loading"><div /><div /><div /></div> : cgData ? <>
              <div className="clinic-bento-grid" style={{ marginTop: '14px' }}>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">DISCHARGE</span></div><h3>{dateLabel(cgData.latest_discharge_date)}</h3><p>{asList<any>(cgData.discharge_plans)[0] ? `Plan: ${asList<any>(cgData.discharge_plans)[0].status} · ${asList<any>(cgData.discharge_plans)[0].assigned_staff_name || 'Unassigned'}` : 'No discharge plan yet'}</p></div>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">COMPLETED</span></div><h3>{cgData.task_progress?.completed ?? 0}</h3><p>Completed follow-up tasks</p></div>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">PENDING</span></div><h3>{(cgData.task_progress?.pending ?? 0) + (cgData.task_progress?.in_progress ?? 0)}</h3><p>{cgData.task_progress?.cancelled ?? 0} cancelled</p></div>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">OVERDUE</span></div><h3>{cgData.task_progress?.overdue ?? 0}</h3><p>Past due date without completion</p></div>
              </div>

              <div className="overview-grid" style={{ marginTop: '16px' }}>
                <section className="surface-card call-card">
                  <div className="section-heading"><div><div className="eyebrow">FOLLOW-UP TASKS</div><h3>Assigned activities ({asList<any>(cgData.tasks).length})</h3></div></div>
                  {asList<any>(cgData.tasks).length ? <div className="table-wrap"><table><thead><tr><th>Task</th><th>Due</th><th>Status</th><th>Staff</th><th>Action</th></tr></thead><tbody>{asList<any>(cgData.tasks).map((t: any) => <tr key={t.task_id}><td><b>{t.description}</b><div><small>{String(t.task_category).replaceAll('_', ' ')} · {t.priority}</small></div></td><td>{dateLabel(t.due_date)}</td><td><span className={`status-pill status-${t.status}`}>{String(t.status).replaceAll('_', ' ')}</span></td><td>{t.assigned_staff_name || 'Unassigned'}</td><td>{t.status !== 'completed' && t.status !== 'cancelled' && <button className="small-action" disabled={busy} onClick={async () => { setBusy(true); try { await api(`/api/care-followup-tasks/${encodeURIComponent(t.task_id)}/complete`, { method: 'POST', body: JSON.stringify({ completion_notes: 'Completed from Patient 360°' }) }); setRefresh(r => r + 1); onToast('Follow-up task completed.') } catch (e) { onToast(e instanceof Error ? e.message : 'Could not complete task.') } finally { setBusy(false) } }}>Complete</button>}</td></tr>)}</tbody></table></div> : <EmptyState title="No follow-up tasks" detail="Create a discharge follow-up plan and add tasks." icon={ClipboardList} />}
                </section>

                <section className="surface-card actions-card">
                  <div className="section-heading"><div><div className="eyebrow">DETECTED CARE GAPS</div><h3>Care gaps ({asList<any>(cgData.care_gaps).length})</h3></div></div>
                  {asList<any>(cgData.care_gaps).length ? <div className="table-wrap"><table><thead><tr><th>Category</th><th>Priority</th><th>Status</th><th>Action</th></tr></thead><tbody>{asList<any>(cgData.care_gaps).map((g: any) => <tr key={g.gap_id}><td><b>{String(g.gap_category).replaceAll('_', ' ')}</b><div><small>{g.description}</small></div><div><small style={{ color: 'var(--muted)' }}>Reason: {g.priority_reason}</small></div></td><td><span className={`status-pill status-${g.severity === 'high' ? 'high' : 'pending'}`}>{g.severity}</span></td><td><span className={`status-pill status-${g.status === 'resolved' ? 'completed' : 'pending'}`}>{g.status}</span></td><td>{g.status === 'open' && <button className="small-action" disabled={busy} onClick={async () => { setBusy(true); try { await api(`/api/care-gaps/${encodeURIComponent(g.gap_id)}/resolve`, { method: 'POST', body: JSON.stringify({ resolution_notes: 'Resolved from Patient 360°' }) }); setRefresh(r => r + 1); onToast('Care gap resolved.') } catch (e) { onToast(e instanceof Error ? e.message : 'Could not resolve gap.') } finally { setBusy(false) } }}>Resolve</button>}</td></tr>)}</tbody></table></div> : <EmptyState title="No care gaps detected" detail="Run CareGap scan or add follow-up tasks to monitor." icon={Check} />}
                </section>
              </div>

              {asList<any>(cgData.discharge_plans).some((pl: any) => pl.diet_plan) && <section className="surface-card full-card" style={{ marginTop: '16px' }}>
                <div className="section-heading"><div><div className="eyebrow">DISEASE-BASED NUTRITION GUIDANCE</div><h3>Post-Discharge Diet Plan</h3></div></div>
                {asList<any>(cgData.discharge_plans).filter((pl: any) => pl.diet_plan).slice(0, 1).map((pl: any) => {
                  const dp = pl.diet_plan;
                  return <div key={pl.plan_id} style={{ marginTop: '10px', padding: '14px', borderRadius: '12px', background: '#f8fafc', border: '1px solid #dbeafe' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
                      <b>{dp.plan_title}</b>
                      <span className="status-pill status-completed">{dp.condition || pl.disease_type || 'General Discharge'}</span>
                    </div>
                    <div className="overview-grid">
                      <div>
                        <small style={{ color: '#15803d', fontWeight: 700 }}>Recommended Foods</small>
                        <ul style={{ margin: '6px 0 0', paddingLeft: '18px', fontSize: '13px' }}>{asList<string>(dp.foods_to_eat).map((item, idx) => <li key={idx}>{item}</li>)}</ul>
                      </div>
                      <div>
                        <small style={{ color: '#b91c1c', fontWeight: 700 }}>Foods to Avoid</small>
                        <ul style={{ margin: '6px 0 0', paddingLeft: '18px', fontSize: '13px' }}>{asList<string>(dp.foods_to_avoid).map((item, idx) => <li key={idx}>{item}</li>)}</ul>
                      </div>
                    </div>
                    {dp.hydration_and_meal_tips && <p style={{ marginTop: '10px', marginBottom: 0, fontSize: '13px', color: 'var(--muted)' }}><b>Meal &amp; Hydration Guidance:</b> {dp.hydration_and_meal_tips}</p>}
                  </div>;
                })}
              </section>}

              {asList<any>(cgData.repeated_gap_categories).length > 0 && <section className="surface-card full-card" style={{ marginTop: '16px' }}>
                <div className="section-heading"><div><div className="eyebrow">HISTORICAL ANALYSIS</div><h3>Repeated care gaps across discharge episodes</h3></div></div>
                <div className="outcome-bars">{asList<any>(cgData.repeated_gap_categories).map((r: any) => <OutcomeBar key={r.gap_category} label={String(r.gap_category).replaceAll('_', ' ')} value={r.episode_count} tint="amber" />)}</div>
              </section>}

              <section className="surface-card full-card" style={{ marginTop: '16px' }}>
                <div className="section-heading"><div><div className="eyebrow">CARE COORDINATION TIMELINE</div><h3>Discharge &amp; follow-up events</h3></div></div>
                <div style={{ marginTop: '12px' }}>{asList<any>(cgData.coordination_timeline).map((ev: any, i: number) => <div className="history-item" key={i}><span className="history-dot" /><div><b>{ev.title}</b><p>{ev.description}</p><small>{dateLabel(ev.timestamp)}</small></div></div>)}{!asList<any>(cgData.coordination_timeline).length && <EmptyState title="No coordination events" detail="Create a discharge plan to start tracking." icon={CalendarDays} />}</div>
              </section>
            </> : <EmptyState title="CareGap AI unavailable" detail="Could not load CareGap AI summary." icon={Bell} />}
          </section>
        </div>}

        {tab === 'pharmacy' && <div className="report-grid">
          <ErrorBanner error={phmError} />
          <section className="surface-card full-card">
            <div className="section-heading">
              <div><div className="eyebrow">PHARMACY &amp; MEDICATION BILLING</div><h2>Pharmacy &amp; Billing Summary</h2><p>Verified pharmacy invoices and Razorpay payments for {displayName} ({p.patient_id}). Separate from hospital consultation fees.</p></div>
              {['admin', 'pharmacist'].includes(role) && <Link className="primary-button" href="/pharmacy"><Plus />New Pharmacy Order</Link>}
            </div>
            {phmLoading ? <div className="table-loading"><div /><div /><div /></div> : phmData ? <>
              <div className="clinic-bento-grid" style={{ marginTop: '14px' }}>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">BILLED</span></div><h3>{formatInrFromPaise(phmData.summary?.total_billed_paise)}</h3><p>{phmData.summary?.total_orders ?? 0} orders · {phmData.summary?.total_medicines_dispensed ?? 0} medicines dispensed</p></div>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">PAID</span></div><h3>{formatInrFromPaise(phmData.summary?.total_paid_paise)}</h3><p>Verified captured payments</p></div>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">OUTSTANDING</span></div><h3>{formatInrFromPaise(phmData.summary?.outstanding_paise)}</h3><p>Pending / unpaid pharmacy balance</p></div>
                <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">REFUNDED</span></div><h3>{formatInrFromPaise(phmData.summary?.total_refunded_paise)}</h3><p>Total refunded amount</p></div>
              </div>
              <div className="table-wrap" style={{ marginTop: '16px' }}>
                {asList<any>(phmData.orders).length ? <table><thead><tr><th>Order #</th><th>Visit ID</th><th>Date</th><th>Pharmacist</th><th>Medicines</th><th>Invoice total</th><th>Payment</th><th>Dispensing</th><th>Action</th></tr></thead><tbody>{asList<any>(phmData.orders).map((ord: any) => <tr key={ord.order_number}><td><code>{ord.order_number}</code></td><td>{ord.visit_id || '—'}</td><td>{dateLabel(ord.created_at)}</td><td>{ord.pharmacist_name || ord.pharmacist_id}</td><td>{asList<any>(ord.items).length}</td><td><b>{formatInrFromPaise(ord.total_amount_paise)}</b></td><td><span className={`status-pill status-${ord.payment_status === 'paid' ? 'completed' : ord.payment_status === 'failed' ? 'high' : 'pending'}`}>{ord.payment_status}</span></td><td>{ord.dispensing_status}</td><td><button className="small-action" onClick={() => setSelectedInvoiceOrder(ord)}>View Invoice</button></td></tr>)}</tbody></table> : <EmptyState title="No pharmacy orders yet" detail="Orders created in Pharmacy & Tablets for this patient will appear here." icon={HeartPulse} />}
              </div>
            </> : <EmptyState title="Pharmacy profile unavailable" detail="Could not load pharmacy records." icon={HeartPulse} />}
          </section>
          {selectedInvoiceOrder && <div className="modal-backdrop" onClick={() => setSelectedInvoiceOrder(null)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">INVOICE · {selectedInvoiceOrder.invoice_number}</div><h2>Order {selectedInvoiceOrder.order_number}</h2></div><button className="icon-button" aria-label="Close" onClick={() => setSelectedInvoiceOrder(null)}><X /></button></div><p style={{ fontSize: '13px', color: 'var(--muted)' }}>Patient: <b>{selectedInvoiceOrder.patient_name_snapshot || selectedInvoiceOrder.patient_id}</b> · Visit: {selectedInvoiceOrder.visit_id || '—'} · Payment: <b>{selectedInvoiceOrder.payment_status}</b></p><div className="table-wrap" style={{ margin: '12px 0' }}><table><thead><tr><th>Medicine</th><th>Qty</th><th>Unit</th><th>Tax</th><th>Total</th></tr></thead><tbody>{asList<any>(selectedInvoiceOrder.items).map((it: any, idx: number) => <tr key={idx}><td><b>{it.medicine_name_snapshot}</b><div><small>{it.strength_snapshot} · {it.dosage_form_snapshot}</small></div>{it.dosage_instructions && <div><small>{it.dosage_instructions}</small></div>}</td><td>{it.quantity}</td><td>{formatInrFromPaise(it.unit_price_paise)}</td><td>{it.tax_rate}%</td><td><b>{formatInrFromPaise(it.line_total_paise)}</b></td></tr>)}</tbody></table></div><div className="breakdown-row"><span>Subtotal</span><b>{formatInrFromPaise(selectedInvoiceOrder.subtotal_paise)}</b></div><div className="breakdown-row"><span>Tax</span><b>{formatInrFromPaise(selectedInvoiceOrder.tax_paise)}</b></div><div className="breakdown-row"><span>Discount</span><b>-{formatInrFromPaise(selectedInvoiceOrder.discount_paise)}</b></div><div className="breakdown-row"><span>Final Total</span><b>{formatInrFromPaise(selectedInvoiceOrder.total_amount_paise)}</b></div><div style={{ display: 'flex', gap: '10px', marginTop: '14px' }}><button className="secondary-button" onClick={() => window.print()}>Print Invoice</button></div></section></div>}
        </div>}

        {tab === 'reports' && <StaffMedicalReportsSection patientId={p.patient_id} role={role} onToast={onToast} />}

        {tab === 'interventions' && <div className="report-grid">
          <section className="surface-card full-card">
            <div className="section-heading"><div><h2>Interventions ({interventions.length})</h2><p>{canEditInterventions ? 'Manage interventions from Weekly call list or Interventions page.' : 'Assigned follow-up actions'}</p></div><Link className="text-link" href="/interventions">Open interventions <ArrowRight /></Link></div>
            {interventions.length ? <div className="table-wrap" style={{ marginTop: '12px' }}><table><thead><tr><th>Type</th><th>Status</th><th>Outcome</th><th>Completed</th><th>Notes</th></tr></thead><tbody>{interventions.map((it: any) => <tr key={it.id}><td>{String(it.intervention_type).replaceAll('_', ' ')}</td><td><span className={`status-pill status-${it.status}`}>{it.status}</span></td><td>{it.outcome ? String(it.outcome).replaceAll('_', ' ') : '—'}</td><td>{dateLabel(it.completion_date)}</td><td>{it.notes || '—'}</td></tr>)}</tbody></table></div> : <EmptyState title="No interventions assigned" detail="Create an intervention for this patient on the Weekly call list page." />}
          </section>
          <section className="surface-card full-card">
            <div className="section-heading"><div><h2>Prediction feedback ({feedback.length})</h2><p>Clinician reviews linked to this patient’s predictions</p></div></div>
            {feedback.length ? <div className="table-wrap" style={{ marginTop: '12px' }}><table><thead><tr><th>Category</th><th>Status</th><th>Comments</th><th>Date</th></tr></thead><tbody>{feedback.map((fb: any) => <tr key={fb.id}><td>{String(fb.category).replaceAll('_', ' ')}</td><td>{fb.review_status}</td><td>{fb.comments || '—'}</td><td>{dateLabel(fb.created_at)}</td></tr>)}</tbody></table></div> : <EmptyState title="No prediction feedback" detail="Feedback submitted for this patient’s predictions will appear here." icon={MessageSquareText} />}
          </section>
        </div>}

        {tab === 'timeline' && <section className="surface-card full-card">
          <div className="section-heading"><div><div className="eyebrow">CHRONOLOGICAL EVENTS</div><h2>Patient timeline</h2><p>Built from real MongoDB records across patients, predictions, interventions, feedback, and notes.</p></div></div>
          <div style={{ marginTop: '16px' }}>{timeline.map((ev: any, i: number) => <div className="history-item" key={i}><span className="history-dot" /><div><b>{ev.title}</b><span className="status-pill status-pending">{ev.source_collection}</span><p>{ev.description}</p><small>{dateLabel(ev.timestamp)}</small></div></div>)}{!timeline.length && <EmptyState title="No timeline events" detail="No recorded events found." />}</div>
        </section>}

        {tab === 'notes' && <section className="surface-card full-card">
          <div className="section-heading"><div><div className="eyebrow">CLINICIAN NOTES</div><h2>Patient notes</h2><p>Protected staff notes persisted in MongoDB (patient_notes).</p></div></div>
          <form className="stack-form" style={{ margin: '16px 0' }} onSubmit={addNote}><label>Add a note <span className="label-hint">Do not include unnecessary personal health identifiers</span><textarea value={noteText} onChange={e => setNoteText(e.target.value)} maxLength={1000} rows={3} required placeholder="Enter follow-up or clinical coordination note…" /></label><button className="primary-button" style={{ alignSelf: 'flex-start' }} disabled={busy}><Plus />Save note</button></form>
          <div>{notes.map((n: any) => <div className="history-item" key={n.id}><span className="history-dot" /><div><b>{n.author_name}</b> <span className="status-pill status-pending">{n.author_role}</span><p>{n.content}</p><small>{dateLabel(n.created_at)}{n.updated_at && n.updated_at !== n.created_at ? ` · edited ${dateLabel(n.updated_at)}` : ''}</small>{(role === 'admin' || n.author_id === staff.id) && <button className="small-action" style={{ marginLeft: '10px' }} onClick={() => setEditingNote(n)}>Edit</button>}</div></div>)}{!notes.length && <EmptyState title="No notes yet" detail="Add the first note above." icon={MessageSquareText} />}</div>
        </section>}

        {showPlanModal && <div className="modal-backdrop" onClick={() => setShowPlanModal(false)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">CAREGAP AI</div><h2>Create discharge follow-up plan</h2></div><button className="icon-button" aria-label="Close" onClick={() => setShowPlanModal(false)}><X /></button></div><form className="stack-form" onSubmit={async e => { e.preventDefault(); setBusy(true); const f = new FormData(e.currentTarget); try { await api('/api/discharge-followups', { method: 'POST', body: JSON.stringify({ patient_id: patientId, discharge_date: f.get('discharge_date'), followup_due_date: f.get('followup_due_date'), discharge_summary_ref: String(f.get('discharge_summary_ref') || '').trim() || null, assigned_staff_id: staff.id || null, notes: String(f.get('notes') || '').trim() || null }) }); setShowPlanModal(false); setRefresh(r => r + 1); onToast('Discharge follow-up plan created.') } catch (err) { onToast(err instanceof Error ? err.message : 'Could not create plan.') } finally { setBusy(false) } }}><label>Discharge date<input name="discharge_date" type="date" required defaultValue={p.discharge_date || new Date().toISOString().slice(0, 10)} /></label><label>Follow-up due date<input name="followup_due_date" type="date" required defaultValue={new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10)} /></label><label>Discharge summary ref (optional)<input name="discharge_summary_ref" maxLength={160} placeholder="e.g. SUM-2026-001" /></label><label>Notes (optional)<textarea name="notes" maxLength={500} rows={3} /></label><button className="primary-button" disabled={busy}><Check />{busy ? 'Creating…' : 'Create follow-up plan'}</button></form></section></div>}
        {showTaskModal && asList<any>(cgData?.discharge_plans)[0] && <div className="modal-backdrop" onClick={() => setShowTaskModal(false)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">CAREGAP AI</div><h2>Add follow-up task</h2></div><button className="icon-button" aria-label="Close" onClick={() => setShowTaskModal(false)}><X /></button></div><form className="stack-form" onSubmit={async e => { e.preventDefault(); setBusy(true); const f = new FormData(e.currentTarget); const planId = asList<any>(cgData?.discharge_plans)[0].plan_id; try { await api('/api/care-followup-tasks', { method: 'POST', body: JSON.stringify({ discharge_plan_id: planId, patient_id: patientId, task_category: f.get('task_category'), description: String(f.get('description') || '').trim(), due_date: f.get('due_date'), priority: f.get('priority'), assigned_staff_id: f.get('assign_self') === '1' ? staff.id : null }) }); setShowTaskModal(false); setRefresh(r => r + 1); onToast('Follow-up task added.') } catch (err) { onToast(err instanceof Error ? err.message : 'Could not add task.') } finally { setBusy(false) } }}><label>Task category<select name="task_category" defaultValue="post_discharge_phone_call">{['followup_appointment_scheduling', 'post_discharge_phone_call', 'medication_reconciliation_review', 'discharge_instruction_acknowledgement', 'specialist_followup_coordination', 'laboratory_diagnostic_followup', 'patient_education_followup', 'custom_clinician_task'].map(c => <option key={c} value={c}>{c.replaceAll('_', ' ')}</option>)}</select></label><label>Description<input name="description" required minLength={2} maxLength={300} placeholder="e.g. 48-hour post-discharge call" /></label><div className="prediction-fields"><label>Due date<input name="due_date" type="date" required defaultValue={new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10)} /></label><label>Priority<select name="priority" defaultValue="high"><option value="high">high</option><option value="medium">medium</option><option value="low">low</option></select></label></div><label>Assign to me ({staff.name || staff.email || 'current user'})<select name="assign_self" defaultValue="1"><option value="1">Yes — assign to me</option><option value="0">Leave unassigned</option></select></label><button className="primary-button" disabled={busy}><Plus />{busy ? 'Saving…' : 'Add task'}</button></form></section></div>}
        {showVisitModal && <div className="modal-backdrop" onClick={() => setShowVisitModal(false)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">RECORD HOSPITAL VISIT · {p.patient_id}</div><h2>Visit #{totalVisits + 1} for {displayName}</h2></div><button className="icon-button" aria-label="Close" onClick={() => setShowVisitModal(false)}><X /></button></div><form className="stack-form" onSubmit={recordVisit}><div className="prediction-fields"><label>Visit / admission date<input name="visit_date" type="date" required defaultValue={new Date().toISOString().slice(0, 10)} /></label><label>Admission status / visit type<select name="admission_status" defaultValue="normal_visit"><option value="normal_visit">Normal visit</option><option value="follow_up">Follow-up visit</option><option value="emergency">Emergency visit</option><option value="admitted">Admitted</option><option value="discharged">Discharged</option><option value="observation">Observation</option><option value="outpatient">Outpatient</option><option value="telehealth">Telehealth</option></select></label><label>Discharge date (optional)<input name="discharge_date" type="date" /></label><label>Department / hospital unit<input name="department" maxLength={100} placeholder="e.g. Cardiology" /></label><label>Condition / disease type<input name="disease_type" maxLength={100} defaultValue={p.disease_type || ''} placeholder="e.g. Cardiovascular / Heart Failure" /></label><label>Length of stay (days, optional)<input name="length_of_stay_days" type="number" min={1} max={365} placeholder="e.g. 3" /></label></div><label>Reason for visit<input name="reason_for_visit" required minLength={2} maxLength={300} placeholder="e.g. Follow-up admission for shortness of breath" /></label><label>Discharge disposition (if discharged)<select name="discharge_disposition" defaultValue=""><option value="">None / still admitted</option>{['home', 'home_health', 'rehab', 'skilled_nursing', 'other'].map(d => <option key={d} value={d}>{d.replaceAll('_', ' ')}</option>)}</select></label><button className="primary-button" disabled={busy}><Check />{busy ? 'Saving visit…' : `Save Visit #${totalVisits + 1}`}</button></form></section></div>}
        {editingName && <div className="modal-backdrop" onClick={() => setEditingName(false)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">EDIT PATIENT</div><h2>{p.patient_id}</h2></div><button className="icon-button" aria-label="Close" onClick={() => setEditingName(false)}><X /></button></div><form className="stack-form" onSubmit={saveName}><label>Patient name<input name="patient_name" required minLength={2} maxLength={100} defaultValue={p.patient_name || ''} placeholder="Enter patient name" /></label><label>Patient photo (optional)<div className="photo-upload-row"><PatientAvatar name={displayName} photo={profilePhoto} size={44} /><input type="file" accept="image/*" onChange={async e => { const file = e.target.files?.[0]; if (file) { try { setProfilePhoto(await readPhotoAsDataUrl(file)) } catch { onToast('Could not read image.') } } }} />{profilePhoto && <button type="button" className="small-action" onClick={() => setProfilePhoto('')}>Remove</button>}</div></label><label>Condition / disease type<input name="disease_type" maxLength={100} defaultValue={p.disease_type || ''} /></label><label>Status<select name="status" defaultValue={p.status || 'discharged'}>{['discharged', 'active', 'follow_up', 'inactive'].map(s => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}</select></label><div className="prediction-fields"><label>Primary phone<input name="primary_phone" type="tel" maxLength={32} defaultValue={p.primary_phone || ''} placeholder="e.g. +91-9876543210" /></label><label>Alternate phone<input name="alternate_phone" type="tel" maxLength={32} defaultValue={p.alternate_phone || ''} placeholder="Optional" /></label><label>Email address<input name="email" type="email" maxLength={160} defaultValue={p.email || ''} placeholder="patient@example.com" /></label><label>Emergency contact name<input name="emergency_contact_name" maxLength={100} defaultValue={p.emergency_contact_name || ''} placeholder="Optional" /></label><label>Emergency contact phone<input name="emergency_contact_phone" type="tel" maxLength={32} defaultValue={p.emergency_contact_phone || ''} placeholder="Optional" /></label><label>Current address<input name="current_address" maxLength={300} defaultValue={p.current_address || ''} placeholder="City, State" /></label></div><button className="primary-button" disabled={busy}><Check />Save changes</button></form></section></div>}
        {editingNote && <div className="modal-backdrop" onClick={() => setEditingNote(null)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">EDIT NOTE</div><h2>Update note</h2></div><button className="icon-button" aria-label="Close" onClick={() => setEditingNote(null)}><X /></button></div><form className="stack-form" onSubmit={saveNoteEdit}><label>Note content<textarea name="content" required maxLength={1000} rows={4} defaultValue={editingNote.content} /></label><button className="primary-button" disabled={busy}><Check />Save note</button></form></section></div>}
      </>;
    }

    const interventionStatusTransitions: Record<string, string[]> = { pending: ['in_progress', 'completed', 'unreachable', 'cancelled'], in_progress: ['completed', 'unreachable', 'cancelled'], unreachable: ['in_progress', 'completed', 'cancelled'], completed: [], cancelled: [] }
    const interventionOutcomes = ['follow_up_scheduled', 'patient_reached_adherent', 'barriers_identified', 'declined_follow_up', 'unable_to_reach', 'cancelled_other']

    // Weekly Call List: Page 1 prioritizes Critical & High risk only; Page 2 shows the secondary follow-up list
    function CallListPage({ role, onToast }: { role: Role; onToast: (v: string) => void }) {
      const [page, setPage] = useState(1);
      const { data, loading, error, reload } = useApiData<any>(`/api/prioritization/weekly-call-list?page=${page}`); const rows = asList<Patient>(data); const totalPages = Math.max(1, Number((data as any)?.total_pages || 1)); const weekLabel = (data as any)?.week_start && (data as any)?.week_end ? `${dateLabel((data as any).week_start)} – ${dateLabel((data as any).week_end)}` : 'Latest 7-day cycle'; const tierLabel = (data as any)?.tier_label || (page === 1 ? 'Week 1 · Critical & High Priority' : 'Second List · Next Priority'); const { data: normalData, loading: normalLoading, reload: reloadNormal } = useApiData<unknown>('/api/prioritization/normal-records'); const normalRows = asList<any>(normalData); const [search, setSearch] = useState(''); const [selected, setSelected] = useState<Patient | null>(null); const [history, setHistory] = useState<unknown[]>([]); const [historyError, setHistoryError] = useState(''); const [editingHistory, setEditingHistory] = useState<any>(null);
      const filtered = rows.filter(r => (r.patient_id?.toLowerCase().includes(search.trim().toLowerCase()) || r.patient_name?.toLowerCase().includes(search.trim().toLowerCase()))).slice(0, 50)
      async function openPatient(patient: Patient) { setSelected(patient); setHistory([]); setHistoryError(''); try { setHistory(asList(await api<unknown>(`/api/interventions/history/${encodeURIComponent(patient.patient_id)}`))) } catch (e) { setHistoryError(e instanceof Error ? e.message : 'Unable to load history.') } }
      async function createIntervention(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); const form = new FormData(e.currentTarget); const notesVal = String(form.get('notes') || '').trim(); try { await api('/api/interventions', { method: 'POST', body: JSON.stringify({ patient_id: selected?.patient_id, discharge_date: selected?.discharge_date, intervention_type: form.get('intervention_type'), status: 'pending', ...(notesVal ? { notes: notesVal } : {}) }) }); onToast('Intervention created.'); e.currentTarget.reset(); if (selected) void openPatient(selected); reload() } catch (err) { onToast(err instanceof Error ? err.message : 'Unable to save intervention.') } }
      async function updateDrawerIntervention(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); if (!editingHistory?.id) return; const form = new FormData(e.currentTarget); const outcomeVal = String(form.get('outcome') || '').trim(); const compDate = String(form.get('completion_date') || '').trim(); const notesVal = String(form.get('notes') || '').trim(); try { await api(`/api/interventions/${encodeURIComponent(editingHistory.id)}`, { method: 'PATCH', body: JSON.stringify({ status: form.get('status'), ...(outcomeVal ? { outcome: outcomeVal } : {}), ...(compDate ? { completion_date: compDate } : {}), ...(notesVal ? { notes: notesVal } : {}) }) }); setEditingHistory(null); onToast('Intervention updated.'); if (selected) void openPatient(selected); reload() } catch (err) { onToast(err instanceof Error ? err.message : 'Unable to update intervention.') } }
      return <><PageHeading eyebrow="CARE COORDINATION" title="Weekly call list" description={`Prioritized follow-ups (${weekLabel} · refreshes weekly). Page 1 calls Critical & High risk only; Page 2 shows the secondary follow-up list.`} action={<button className="secondary-button" onClick={() => { reload(); reloadNormal() }}><Activity />Refresh list</button>} /><div className="notice-callout"><AlertCircle /><span>Risk scores are model estimates—not diagnoses. Use professional judgment and established care protocols.</span></div><ErrorBanner error={error} retry={reload} /><section className="surface-card full-card"><div className="list-toolbar"><div><h2>Priority patients <span className="count-badge">{loading ? '…' : rows.length}</span></h2><p>{tierLabel} · {weekLabel}</p></div><div className="filter-controls"><label className="search-box"><Search /><input aria-label="Search patient references" placeholder="Search patient reference" value={search} onChange={e => setSearch(e.target.value)} /></label></div></div><div className="table-wrap"><table><thead><tr><th>Rank</th><th>Patient reference</th><th>Disease type</th><th>Discharge date</th><th>30-day estimated risk</th><th /></tr></thead><tbody>{filtered.map((row, i) => <tr key={row.patient_id || i} onClick={() => void openPatient(row)} className="clickable-row"><td><span className="rank-pill">{row.rank ?? i + 1}</span></td><td><Link className="patient-link" href={`/patients/${encodeURIComponent(row.patient_id)}`}>{row.patient_name || row.patient_id || '—'}</Link><small className="table-sub">{row.patient_id || '—'}</small></td><td>{row.disease_type || 'General synthetic'}</td><td>{dateLabel(row.discharge_date)}</td><td><RiskMeter value={row.probability ?? row.readmission_probability ?? row.risk_probability ?? row.risk_score} /></td><td><div className="admin-row-actions"><ChevronRight className="row-chevron" /></div></td></tr>)}</tbody></table>{loading && <div className="table-loading"><div /><div /><div /></div>}{!loading && !filtered.length && <EmptyState title={error ? 'Could not load the call list' : search ? 'No matching patient references' : page === 1 ? 'No Critical or High risk patients this week' : 'No secondary patients on this page'} detail={error ? 'Try again when the service is available.' : 'Try switching pages or refreshing the weekly list.'} icon={ClipboardList} />}</div><div className="table-footer"><span>Showing {filtered.length} records · Page {page} of {totalPages}</span><span className="pagination"><button aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))}><ChevronLeft /></button><b>{page} / {totalPages}</b><button aria-label="Next page" disabled={page >= totalPages} onClick={() => setPage(p => Math.min(totalPages, p + 1))}><ChevronRight /></button></span></div></section>
        <section className="surface-card full-card" style={{ marginTop: '1.25rem' }}><div className="list-toolbar"><div><h2>Normal records (&lt; 30% risk) <span className="count-badge">{normalLoading ? '…' : normalRows.length}</span></h2><p>Synthetic predictions and 7-day records below 30% estimated readmission risk.</p></div></div><div className="table-wrap"><table><thead><tr><th>Patient name</th><th>Reference</th><th>Disease type</th><th>Source</th><th>Date</th><th>Estimated risk</th></tr></thead><tbody>{normalRows.map((row: any, i: number) => <tr key={`${row.patient_id}-${i}`}><td><span className="patient-link">{row.patient_name || 'Synthetic Estimate'}</span></td><td>{row.patient_id || '—'}</td><td>{row.disease_type || 'General synthetic'}</td><td>{String(row.source || '—').replaceAll('_', ' ')}</td><td>{dateLabel(row.discharge_date)}</td><td><RiskMeter value={row.probability} /></td></tr>)}</tbody></table>{!normalLoading && !normalRows.length && <EmptyState title="No normal records below 30%" detail="Predictions scoring below 30% will appear here." icon={Check} />}</div></section>{selected && <div className="drawer-overlay" onClick={() => setSelected(null)}><aside className="patient-drawer" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">PATIENT REFERENCE</div><h2>{selected.patient_name || selected.patient_id}</h2><p>Rank #{selected.rank} · {selected.disease_type || 'General synthetic'} · Discharged {dateLabel(selected.discharge_date)}</p></div><div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}><button className="icon-button" aria-label="Close patient details" onClick={() => setSelected(null)}><X /></button></div></div><div className="drawer-risk"><div><span>Estimated 30-day risk</span><b className="tabular">{percent(selected.probability ?? selected.readmission_probability ?? selected.risk_probability ?? selected.risk_score)}</b></div><RiskMeter value={selected.probability ?? selected.readmission_probability ?? selected.risk_probability ?? selected.risk_score} /><p>Model estimate for follow-up prioritization only. Not a clinical diagnosis.</p></div><div className="drawer-section"><div className="drawer-section-title"><h3>Intervention history</h3><span>{history.length} records</span></div><ErrorBanner error={historyError} />{history.map((item: any, index) => <div className="history-item" key={item.id || index}><span className="history-dot" /><div><b>{String(item.intervention_type || 'Care follow-up').replaceAll('_', ' ')}</b><span className={`status-pill status-${item.status || 'pending'}`}>{item.status || 'recorded'}</span><p>{item.notes || item.outcome || 'No additional notes.'}</p><small>{dateLabel(item.created_at || item.completion_date)}</small>{['admin', 'care_team'].includes(role) && item.id && <button type="button" className="small-action" onClick={() => setEditingHistory(item)}>Update intervention</button>}</div></div>)}{!history.length && !historyError && <p className="inline-empty">No intervention history returned.</p>}{editingHistory && ['admin', 'care_team'].includes(role) && <form className="stack-form drawer-edit-form" onSubmit={updateDrawerIntervention}><div className="drawer-section-title"><h3>Update intervention</h3><button type="button" className="icon-button" aria-label="Cancel intervention edit" onClick={() => setEditingHistory(null)}><X /></button></div><label>Status<select name="status" defaultValue={editingHistory.status || 'pending'}>{[editingHistory.status || 'pending', ...(interventionStatusTransitions[editingHistory.status || 'pending'] || [])].filter((value, index, array) => array.indexOf(value) === index).map(value => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select></label><label>Outcome (required when completed)<select name="outcome" defaultValue={editingHistory.outcome || ''}><option value="">None</option>{interventionOutcomes.map(o => <option key={o} value={o}>{o.replaceAll('_', ' ')}</option>)}</select></label><label>Completion date (required when completed)<input name="completion_date" type="date" defaultValue={editingHistory.completion_date?.slice(0, 10) || ''} /></label><label>Notes <span className="label-hint">No personal health information</span><textarea name="notes" defaultValue={editingHistory.notes || ''} maxLength={300} rows={3} /></label><button className="primary-button" type="submit"><Check />Save update</button></form>}</div>{['admin', 'care_team'].includes(role) && <div className="drawer-section"><h3>Record an intervention</h3><form className="stack-form" onSubmit={createIntervention}><label>Intervention type<select name="intervention_type" required><option value="">Choose a type</option><option value="phone_call">Phone call</option><option value="follow_up_scheduling">Follow-up scheduling</option><option value="medication_reconciliation">Medication reconciliation</option><option value="home_health_referral">Home health referral</option></select></label><label>Notes <span className="label-hint">No personal health information</span><textarea name="notes" maxLength={300} rows={3} placeholder="Brief coordination note" /></label><button className="primary-button" type="submit"><Plus />Create intervention</button></form></div>}</aside></div>}</>
    }

    const predictionFields = [{ name: 'age', label: 'Age', type: 'number', min: 0, max: 120 }, { name: 'sex', label: 'Sex', type: 'select', options: ['female', 'male'] }, { name: 'payer', label: 'Primary payer', type: 'select', options: ['Medicare', 'Medicaid', 'Private', 'Self-pay', 'Other'] }, { name: 'prior_admissions_12m', label: 'Prior admissions · 12 mo', type: 'number', min: 0, max: 50 }, { name: 'ed_visits_12m', label: 'Emergency visits · 12 mo', type: 'number', min: 0, max: 50 }, { name: 'chronic_condition_count', label: 'Chronic conditions', type: 'number', min: 0, max: 100 }, { name: 'length_of_stay_days', label: 'Length of stay · days', type: 'number', min: 1, max: 365 }, { name: 'medication_count', label: 'Medication count', type: 'number', min: 0, max: 200 }, { name: 'discharge_disposition', label: 'Discharge disposition', type: 'select', options: ['home', 'home_health', 'rehab', 'skilled_nursing', 'other'] }, { name: 'follow_up_scheduled', label: 'Follow-up scheduled', type: 'select', options: ['1', '0'] }]
    const diseaseOptions = ['Cardiovascular / Heart Failure', 'Respiratory / COPD', 'Diabetes / Endocrine', 'Renal / Kidney', 'Post-Surgical Recovery', 'Infectious / Sepsis', 'Other Synthetic Condition']
    function PredictionPage({ onToast }: { onToast: (v: string) => void }) {
      const { data: ptListData } = useApiData<any>('/api/patients?limit=200')
      const patientOptions = asList<Patient>(ptListData)
      const [selectedPatientId, setSelectedPatientId] = useState('')
      const [patientName, setPatientName] = useState('')
      const [mobileNumber, setMobileNumber] = useState('')
      const [alternatePhone, setAlternatePhone] = useState('')
      const [patientPhoto, setPatientPhoto] = useState('')
      const [diseaseType, setDiseaseType] = useState('')
      const [customDisease, setCustomDisease] = useState('')
      const [values, setValues] = useState<Record<string, string>>({ age: '', sex: '', payer: '', prior_admissions_12m: '0', ed_visits_12m: '0', chronic_condition_count: '0', length_of_stay_days: '', medication_count: '', discharge_disposition: '', follow_up_scheduled: '0' })
      const [result, setResult] = useState<any>(null)
      const [busy, setBusy] = useState(false)
      const [error, setError] = useState('')

      function handleSelectPatient(pid: string) {
        setSelectedPatientId(pid)
        const found = patientOptions.find((pt: any) => pt.patient_id === pid) as any
        if (!found) { setMobileNumber(''); setAlternatePhone(''); return }
        setPatientName(found.patient_name || '')
        setMobileNumber(found.primary_phone || '')
        setAlternatePhone(found.alternate_phone || '')
        setDiseaseType(found.disease_type || '')
        setValues({
          age: String(found.age ?? ''),
          sex: String(found.sex ?? ''),
          payer: String(found.payer ?? ''),
          prior_admissions_12m: String(found.prior_admissions_12m ?? '0'),
          ed_visits_12m: String(found.ed_visits_12m ?? '0'),
          chronic_condition_count: String(found.chronic_condition_count ?? '0'),
          length_of_stay_days: String(found.length_of_stay_days ?? ''),
          medication_count: String(found.medication_count ?? ''),
          discharge_disposition: String(found.discharge_disposition ?? ''),
          follow_up_scheduled: String(found.follow_up_scheduled ?? '0'),
        })
      }

      async function predict(e: React.FormEvent<HTMLFormElement>) {
        e.preventDefault(); setBusy(true); setError('')
        const resolvedDisease = diseaseType === 'Other Synthetic Condition' ? customDisease.trim() : diseaseType
        const basePayload = { ...values, age: Number(values.age), prior_admissions_12m: Number(values.prior_admissions_12m), ed_visits_12m: Number(values.ed_visits_12m), chronic_condition_count: Number(values.chronic_condition_count), length_of_stay_days: Number(values.length_of_stay_days), medication_count: Number(values.medication_count), follow_up_scheduled: Number(values.follow_up_scheduled) }
        const predPayload = { ...basePayload, ...(selectedPatientId ? { patient_id: selectedPatientId } : {}), ...(patientName.trim() ? { patient_name: patientName.trim() } : {}), ...(mobileNumber.trim() ? { primary_phone: mobileNumber.trim() } : {}), ...(alternatePhone.trim() ? { alternate_phone: alternatePhone.trim() } : {}), ...(patientPhoto ? { patient_photo: patientPhoto } : {}), ...(resolvedDisease ? { disease_type: resolvedDisease } : {}) }
        try {
          const [prediction, explanation] = await Promise.all([api<any>('/api/predictions/predict', { method: 'POST', body: JSON.stringify(predPayload) }), api<any>('/api/explanations/predict', { method: 'POST', body: JSON.stringify(basePayload) })])
          if (prediction?.patient_id && !selectedPatientId) {
            setSelectedPatientId(prediction.patient_id)
          }
          setResult({ prediction, explanation })
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Unable to generate prediction.')
          onToast('Prediction could not be generated.')
        } finally {
          setBusy(false)
        }
      }
      const prediction = result?.prediction || {}
      const explanation = result?.explanation || {}
      const score = prediction.probability ?? prediction.readmission_probability ?? prediction.risk_probability ?? prediction.score
      const scorePct = typeof score === 'number' ? Math.round(score * (score <= 1 ? 100 : 1)) : null
      const ringTone = scorePct === null ? '' : scorePct >= 80 ? 'risk-critical' : scorePct >= 60 ? 'risk-high' : scorePct >= 30 ? 'risk-moderate' : 'risk-low'
      const ringLabel = scorePct === null ? 'Model estimate' : scorePct >= 80 ? 'Critical risk (≥ 80%)' : scorePct >= 60 ? 'High risk (60–79%)' : scorePct >= 30 ? 'Moderate risk (30–59%)' : 'Low risk (< 30%)'
      const features = asList<any>(explanation.explanations ?? explanation.contributions ?? explanation.feature_contributions)
      return <>
        <PageHeading eyebrow="MODEL WORKSPACE" title="Risk & explainability" description="Explore a model-estimated 30-day risk alongside contributing factors and patient contact details." />
        <div className="notice-callout"><ShieldCheck /><span><b>Synthetic prototype.</b> Predictions support workflow testing only and must never guide real patient care.</span></div>
        <ErrorBanner error={error} />
        <div className="prediction-layout">
          <section className="surface-card prediction-form-card">
            <div className="section-heading"><div><div className="eyebrow">PREDICTION INPUT</div><h2>Patient profile</h2><p>Select an existing patient to load contact &amp; clinical details, or enter values.</p></div><span className="section-icon"><Stethoscope /></span></div>
            <form onSubmit={predict}>
              <div className="prediction-fields">
                <label style={{ gridColumn: '1 / -1' }}>Load existing patient (optional, shows contact details)
                  <select value={selectedPatientId} onChange={e => handleSelectPatient(e.target.value)}>
                    <option value="">Manual entry / new synthetic profile…</option>
                    {patientOptions.map((pt: any) => <option key={pt.patient_id} value={pt.patient_id}>{pt.patient_name || pt.patient_id} ({pt.patient_id})</option>)}
                  </select>
                </label>
                <label>Patient name (optional)<input type="text" maxLength={100} value={patientName} onChange={e => setPatientName(e.target.value)} placeholder="e.g. Demo Patient 1" /></label>
                <label>Mobile number (optional)<input type="tel" maxLength={32} value={mobileNumber} onChange={e => setMobileNumber(e.target.value)} placeholder="e.g. +91-9876543210" /></label>
                <label>Alternate phone number (optional)<input type="tel" maxLength={32} value={alternatePhone} onChange={e => setAlternatePhone(e.target.value)} placeholder="e.g. +91-9123456789" /></label>
                <label>Patient photo (optional)<div className="photo-upload-row"><PatientAvatar name={patientName || 'PT'} photo={patientPhoto} size={42} /><input type="file" accept="image/*" onChange={async e => { const file = e.target.files?.[0]; if (file) { try { setPatientPhoto(await readPhotoAsDataUrl(file)) } catch { onToast('Could not read image.') } } }} />{patientPhoto && <button type="button" className="small-action" onClick={() => setPatientPhoto('')}>Remove</button>}</div></label>
                <label>Disease / condition type<select value={diseaseType} onChange={e => { setDiseaseType(e.target.value); if (e.target.value !== 'Other Synthetic Condition') setCustomDisease('') }}><option value="">Select condition…</option>{diseaseOptions.map(d => <option key={d} value={d}>{d}</option>)}</select></label>
                {diseaseType === 'Other Synthetic Condition' && <label style={{ gridColumn: '1 / -1' }}>What type of disease are you facing?<input type="text" required maxLength={100} value={customDisease} onChange={e => setCustomDisease(e.target.value)} placeholder="Enter the disease or condition name" /></label>}
                {predictionFields.map(field => <label key={field.name}>{field.label}{field.type === 'select' ? <select required value={values[field.name]} onChange={e => setValues({ ...values, [field.name]: e.target.value })}><option value="" disabled>Select…</option>{field.options?.map(option => <option key={option} value={option}>{field.name === 'follow_up_scheduled' ? (option === '1' ? 'Yes' : 'No') : option.replaceAll('_', ' ')}</option>)}</select> : <input required type="number" min={field.min} max={field.max} value={values[field.name]} onChange={e => setValues({ ...values, [field.name]: e.target.value })} placeholder="Enter value" />}</label>)}
              </div>
              <button className="primary-button predict-button" disabled={busy}>{busy ? 'Evaluating…' : 'Generate risk estimate'}<ArrowRight /></button>
            </form>
            {selectedPatientId && <PatientContactCard patientId={selectedPatientId} api={api} onToast={onToast} sourceModule="risk_explainability" />}
          </section>
          <section className="surface-card prediction-result">
            <div className="section-heading"><div><div className="eyebrow">MODEL OUTPUT</div><h2>Risk estimate</h2><p>30-day readmission probability</p></div><span className="section-icon"><Gauge /></span></div>
            {result ? <>
              <div className="risk-result">
                <div className={`risk-ring ${ringTone}`} style={{ '--risk-pct': `${Math.round((typeof score === 'number' ? score * (score <= 1 ? 100 : 1) : 0) * 3.6)}deg` } as React.CSSProperties}>
                  <div><b className="tabular">{percent(score)}</b><span>estimated</span></div>
                </div>
                <div className="risk-result-copy">
                  <span className={`risk-band-label ${ringTone}`}>{ringLabel}</span>
                  <p style={{ marginTop: '8px' }}>Interpret alongside appropriate clinical judgment. This is not a diagnosis or treatment recommendation.</p>
                </div>
              </div>
              <div className="explanation-block"><h3>Directional feature contributions</h3>{features.length ? features.slice(0, 8).map((feature: any, i: number) => { const value = Number(feature.average_log_odds_contribution ?? feature.contribution ?? feature.value ?? 0); return <div className="feature-row" key={feature.feature || feature.name || i}><span>{String(feature.feature || feature.name || 'Feature').replaceAll('_', ' ')}</span><div className="feature-track"><i className={value < 0 ? 'negative' : ''} style={{ width: `${Math.min(Math.abs(value) * 100, 100)}%` }} /></div><b>{value > 0 ? '+' : ''}{number(value, 2)}</b></div> }) : <EmptyState title="No factor details returned" detail="The explanation service did not return feature contributions." icon={Activity} />}</div>
              <div className="data-notices">{(prediction.data_notice || prediction.notice) && <p><AlertCircle />{prediction.data_notice || prediction.notice}</p>}{(explanation.explanation_notice || explanation.notice) && <p><AlertCircle />{explanation.explanation_notice || explanation.notice}</p>}</div>
            </> : <EmptyState title="Your result will appear here" detail="Complete the profile and generate a prediction to review the model estimate and its directional factors." icon={Gauge} />}
          </section>
        </div>
      </>
    }

    function InterventionsPage({ role, onToast }: { role: Role; onToast: (v: string) => void }) { const [refresh, setRefresh] = useState(0); const { data: summary, error: summaryError } = useApiData<Record<string, any>>('/api/interventions/outcomes/summary', refresh); const [patient, setPatient] = useState(''); const [status, setStatus] = useState(''); const query = `/api/interventions${patient || status ? `?${patient ? `patient_id=${encodeURIComponent(patient)}` : ''}${patient && status ? '&' : ''}${status ? `status=${encodeURIComponent(status)}` : ''}` : ''}`; const { data, loading, error, reload } = useApiData<unknown>(query, refresh); const rows = asList<any>(data); const canEdit = role === 'admin' || role === 'care_team'; const [edit, setEdit] = useState<any>(null); const nextStatuses = interventionStatusTransitions[edit?.status || 'pending'] || []; const byStatus = (summary?.by_status as Record<string, number> | undefined) || {}; async function save(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); const f = new FormData(e.currentTarget); const outcomeVal = String(f.get('outcome') || '').trim(); const compDate = String(f.get('completion_date') || '').trim(); const notesVal = String(f.get('notes') || '').trim(); try { await api(`/api/interventions/${encodeURIComponent(String(edit.id))}`, { method: 'PATCH', body: JSON.stringify({ status: f.get('status'), ...(outcomeVal ? { outcome: outcomeVal } : {}), ...(compDate ? { completion_date: compDate } : {}), ...(notesVal ? { notes: notesVal } : {}) }) }); setEdit(null); setRefresh(refresh + 1); onToast('Intervention updated.') } catch (err) { onToast(err instanceof Error ? err.message : 'Could not update intervention.') } } return <><PageHeading eyebrow="CARE COORDINATION" title="Interventions & outcomes" description="Review care coordination activity and recorded outcomes." action={<button className="secondary-button" onClick={() => { reload(); setRefresh(refresh + 1) }}><Activity />Refresh</button>} /><div className="notice-callout"><AlertCircle /><span>Outcome summaries describe recorded observations only. They do not establish causality or measure treatment effectiveness.</span></div><ErrorBanner error={summaryError} /><div className="metric-grid three-metrics"><MetricCard label="Pending" value={number(byStatus.pending)} detail="Awaiting follow-up" icon={CalendarDays} tint="amber" /><MetricCard label="In progress" value={number(byStatus.in_progress)} detail="Active interventions" icon={Activity} tint="blue" /><MetricCard label="Completed" value={number(byStatus.completed)} detail="Recorded as complete" icon={Check} tint="green" /></div><div className="summary-breakdowns">{[['By status', summary?.by_status], ['By outcome', summary?.by_outcome], ['By intervention type', summary?.by_intervention_type]].map(([title, data]: any) => <section className="surface-card breakdown-card" key={title}><h3>{title}</h3>{data && typeof data === 'object' && Object.keys(data).length ? Object.entries(data).map(([key, value]) => <div className="breakdown-row" key={key}><span>{key.replaceAll('_', ' ')}</span><b className="tabular">{number(value)}</b></div>) : <p className="inline-empty">No breakdown data returned.</p>}</section>)}</div><section className="surface-card full-card"><div className="list-toolbar"><div><h2>Intervention records <span className="count-badge">{rows.length}</span></h2><p>Filter and review follow-up actions.</p></div><div className="filter-controls"><label className="search-box"><Search /><input aria-label="Filter by patient reference" placeholder="Patient reference" value={patient} onChange={e => setPatient(e.target.value)} /></label><select aria-label="Filter by status" className="filter-select" value={status} onChange={e => setStatus(e.target.value)}><option value="">All statuses</option>{['pending', 'in_progress', 'completed', 'unreachable', 'cancelled'].map(s => <option key={s}>{s}</option>)}</select></div></div><ErrorBanner error={error} retry={reload} /><div className="table-wrap"><table><thead><tr><th>Patient reference</th><th>Type</th><th>Status</th><th>Outcome</th><th>Created</th><th>Actions</th></tr></thead><tbody>{rows.map((item: any, i) => <tr key={item.id || i}><td><span className="patient-link">{item.patient_id || '—'}</span></td><td>{String(item.intervention_type || '—').replaceAll('_', ' ')}</td><td><span className={`status-pill status-${item.status || 'pending'}`}>{String(item.status || 'pending').replaceAll('_', ' ')}</span></td><td>{item.outcome ? String(item.outcome).replaceAll('_', ' ') : '—'}</td><td>{dateLabel(item.created_at)}</td><td><div className="admin-row-actions">{canEdit && <button className="small-action" onClick={() => setEdit(item)}>Update</button>}</div></td></tr>)}</tbody></table>{!loading && !rows.length && <EmptyState title="No interventions found" detail={error ? 'Intervention records could not be loaded.' : 'Try a different filter or create an intervention from the weekly call list.'} />}</div></section>{edit && <div className="modal-backdrop" onClick={() => setEdit(null)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">UPDATE RECORD</div><h2>Intervention</h2></div><button className="icon-button" aria-label="Close" onClick={() => setEdit(null)}><X /></button></div><form className="stack-form" onSubmit={save}><label>Status<select name="status" defaultValue={edit.status || 'pending'}>{[edit.status || 'pending', ...nextStatuses].filter((value, index, array) => array.indexOf(value) === index).map(s => <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>)}</select></label><label>Outcome (required when completed)<select name="outcome" defaultValue={edit.outcome || ''}><option value="">None</option>{interventionOutcomes.map(o => <option key={o} value={o}>{o.replaceAll('_', ' ')}</option>)}</select></label><label>Completion date (required when completed)<input name="completion_date" type="date" defaultValue={edit.completion_date?.slice(0, 10) || ''} /></label><label>Notes <span className="label-hint">No personal health information</span><textarea name="notes" defaultValue={edit.notes || ''} maxLength={300} rows={3} /></label><button className="primary-button"><Check />Save update</button></form></section></div>}</> }

    function MonitoringPage({ role, onToast }: { role: Role; onToast: (v: string) => void }) { const [start, setStart] = useState(''); const [end, setEnd] = useState(''); const [active, setActive] = useState('summary'); const [refresh, setRefresh] = useState(0); const qs = `${start || end ? `?${start ? `start_date=${start}` : ''}${start && end ? '&' : ''}${end ? `end_date=${end}` : ''}` : ''}`; const { data, error, reload } = useApiData<Record<string, any>>(`/api/monitoring/summary${qs}`, refresh); const { data: evaluation, error: evaluationError } = useApiData<unknown>('/api/reports/evaluation', refresh, active === 'evaluation'); const { data: fairness, error: fairnessError } = useApiData<unknown>('/api/reports/fairness', refresh, active === 'fairness'); const { data: feedback, loading: feedbackLoading, error: feedbackError, reload: reloadFeedback } = useApiData<unknown>('/api/prediction-feedback', refresh, active === 'feedback'); const [logsPage, setLogsPage] = useState(0); const pageSize = 20; const { data: logs, loading: logsLoading, error: logsError } = useApiData<unknown>(`/api/monitoring/predictions?limit=${pageSize}&skip=${logsPage * pageSize}`, refresh, active === 'logs'); const { data: modelVersions, loading: versionsLoading, error: versionsError } = useApiData<unknown>('/api/model-versions', refresh, active === 'versions'); const { data: importJobs, loading: importsLoading, error: importsError } = useApiData<unknown>('/api/data-import-jobs', refresh, active === 'imports'); const [feedbackText, setFeedbackText] = useState(''); const [feedbackType, setFeedbackType] = useState(''); const [feedbackPrediction, setFeedbackPrediction] = useState(''); const [feedbackUpdating, setFeedbackUpdating] = useState<string | null>(null); async function submitFeedback(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); try { await api('/api/prediction-feedback', { method: 'POST', body: JSON.stringify({ prediction_id: feedbackPrediction.trim(), category: feedbackType, comments: feedbackText }) }); setFeedbackText(''); setFeedbackType(''); setFeedbackPrediction(''); reloadFeedback(); onToast('Feedback submitted.') } catch (err) { onToast(err instanceof Error ? err.message : 'Could not submit feedback.') } } async function updateFeedback(id: string, review_status: string) { setFeedbackUpdating(id); try { await api(`/api/prediction-feedback/${encodeURIComponent(id)}/status`, { method: 'PATCH', body: JSON.stringify({ review_status }) }); await reloadFeedback(); onToast('Feedback status updated.') } catch (err) { onToast(err instanceof Error ? err.message : 'Could not update feedback status.') } finally { setFeedbackUpdating(null) } } const bins = asList<any>(data?.score_bins ?? data?.probability_histogram); const trend = asList<any>(data?.daily_series ?? data?.daily_trend); const scoreSummary = (data?.score_summary as Record<string, unknown> | undefined) || {}; const modelList = asList<any>(data?.models); const warningCounts = (data?.data_quality_warning_counts as Record<string, number> | undefined) || {}; const totalWarnings = Object.values(warningCounts).reduce((a, b) => a + Number(b || 0), 0); const tabs = [['summary', 'Monitoring summary'], ['evaluation', 'Evaluation report'], ['fairness', 'Fairness report'], ['feedback', 'Prediction feedback'], ['versions', 'Model versions'], ['imports', 'Data import jobs'], ...(role === 'admin' ? [['logs', 'Prediction logs']] : [])]; const logRows = asList<any>(logs); const logTotal = Number((logs as any)?.total ?? logRows.length); return <><PageHeading eyebrow="MODEL OVERSIGHT" title="Monitoring & reports" description="Review prediction activity, data quality, and model performance signals." /><div className="date-filter"><div><CalendarDays /><span>Date range</span></div><label>From<input aria-label="Start date" type="date" value={start} onChange={e => setStart(e.target.value)} /></label><label>To<input aria-label="End date" type="date" value={end} onChange={e => setEnd(e.target.value)} /></label><button className="secondary-button" onClick={() => setRefresh(refresh + 1)}>Apply filters</button></div><div className="tab-list" role="tablist">{tabs.map(([key, label]) => <button role="tab" aria-selected={active === key} className={active === key ? 'tab-active' : ''} key={key} onClick={() => setActive(key)}>{label}</button>)}</div>{active === 'summary' && <><ErrorBanner error={error} retry={reload} /><div className="metric-grid four-metrics"><MetricCard label="Predictions" value={number(data?.total_predictions ?? data?.prediction_count)} detail="In selected period" icon={Activity} tint="blue" /><MetricCard label="Mean score" value={percent(scoreSummary.mean_probability ?? data?.mean_score)} detail="30-day estimate" icon={Gauge} tint="teal" /><MetricCard label="Lowest score" value={percent(scoreSummary.min_probability ?? data?.min_score)} detail="Observed range" icon={ArrowDownRight} tint="green" /><MetricCard label="Highest score" value={percent(scoreSummary.max_probability ?? data?.max_score)} detail="Observed range" icon={ArrowUpRight} tint="amber" /></div><div className="report-grid"><section className="surface-card chart-card"><div className="section-heading"><div><div className="eyebrow">DISTRIBUTION</div><h2>Probability histogram</h2><p>Prediction counts across five score bands.</p></div><span className="section-icon"><Gauge /></span></div>{bins.length ? <div className="histogram">{bins.slice(0, 5).map((bin: any, i: number) => { const value = Number(bin.count ?? bin.value ?? 0); const max = Math.max(...bins.map((b: any) => Number(b.count ?? b.value ?? 0)), 1); return <div className="histogram-col" key={i}><span>{value}</span><i style={{ height: `${Math.max(8, value / max * 100)}%` }} /><small>{bin.label ?? bin.bin ?? `${i * 20}–${(i + 1) * 20}%`}</small></div> })}</div> : <EmptyState title="No distribution data" detail="A histogram will appear when prediction records are available." icon={Activity} />}</section><section className="surface-card chart-card"><div className="section-heading"><div><div className="eyebrow">ACTIVITY</div><h2>Daily prediction trend</h2><p>Prediction volume over time.</p></div><span className="section-icon"><CalendarDays /></span></div>{trend.length ? <div className="trend-list">{trend.slice(-7).map((day: any, i: number) => <div className="trend-row" key={day.date || i}><span>{dateLabel(day.date)}</span><div><i style={{ width: `${Math.max(3, Number(day.prediction_count ?? day.count ?? 0) * 6)}%` }} /></div><b className="tabular">{number(day.prediction_count ?? day.count)}</b></div>)}</div> : <EmptyState title="No trend data" detail="Daily activity appears here when predictions are recorded." icon={Activity} />}</section></div><div className="report-grid"><section className="surface-card breakdown-card"><h3>Model version counts</h3>{modelList.length ? modelList.map((m: any, i: number) => <div className="breakdown-row" key={i}><span>{m.model_name} · v{m.model_version}</span><b className="tabular">{number(m.count)}</b></div>) : <p className="inline-empty">No model-version activity reported.</p>}</section><section className="surface-card breakdown-card"><h3>Data quality & failures</h3><p className="warning-line"><AlertCircle />Data-quality warnings <b className="tabular">{number(totalWarnings)}</b></p><p className="warning-line"><AlertCircle />Prediction failures <b className="tabular">{number(data?.prediction_failures)}</b></p><p className="warning-line"><AlertCircle />Validation failures <b className="tabular">{number(data?.validation_failures)}</b></p>{Object.entries(warningCounts).map(([k, v]) => <p className="warning-detail" key={k}>{k.replaceAll('_', ' ')}: {number(v)}</p>)}</section></div></>}{active === 'evaluation' && <><ErrorBanner error={evaluationError} /><ReportPanel data={evaluation} title="Evaluation report" icon={FileChartColumn} /></>}{active === 'fairness' && <><ErrorBanner error={fairnessError} /><ReportPanel data={fairness} title="Fairness report" icon={Users} /></>}{active === 'versions' && <><ErrorBanner error={versionsError} /><DataTable title="Model versions" rows={asList<any>(modelVersions)} loading={versionsLoading} columns={['model_name', 'version', 'status', 'created_at']} /></>}{active === 'imports' && <><ErrorBanner error={importsError} /><DataTable title="Data import jobs" rows={asList<any>(importJobs)} loading={importsLoading} columns={['job_id', 'dataset_label', 'status', 'total_rows_read', 'submitted_at']} /></>}{active === 'feedback' && <><section className="surface-card feedback-compose"><div><div className="eyebrow">MODEL REVIEW</div><h2>Share prediction feedback</h2><p>Submit quality or workflow feedback linked to a prediction ID.</p></div><form onSubmit={submitFeedback}><label className="feedback-field-label">Prediction ID <span>Required</span><input aria-label="Prediction ID" required value={feedbackPrediction} onChange={e => setFeedbackPrediction(e.target.value)} maxLength={64} placeholder="Paste prediction ID from Prediction logs" /></label><select aria-label="Feedback category" required value={feedbackType} onChange={e => setFeedbackType(e.target.value)}><option value="">Choose category</option>{['calibrated_appropriateness', 'overestimated_risk', 'underestimated_risk', 'data_quality_concern', 'other'].map(v => <option key={v} value={v}>{v.replaceAll('_', ' ')}</option>)}</select><textarea aria-label="Feedback details" value={feedbackText} onChange={e => setFeedbackText(e.target.value)} maxLength={500} placeholder="Describe the issue without including personal health information." required /><button className="primary-button"><MessageSquareText />Submit feedback</button></form></section><ErrorBanner error={feedbackError} retry={reloadFeedback} /><FeedbackTable rows={asList<any>(feedback)} loading={feedbackLoading} role={role} updating={feedbackUpdating} onStatusChange={updateFeedback} /></>}{active === 'logs' && role === 'admin' && <><ErrorBanner error={logsError} /><DataTable title="Prediction logs" rows={logRows} loading={logsLoading} columns={['created_at', 'id', 'model_name', 'model_version', 'probability']} /><div className="pagination-controls"><button className="secondary-button" disabled={logsPage === 0 || logsLoading} onClick={() => setLogsPage(logsPage - 1)}><ChevronLeft />Previous</button><span>Page {logsPage + 1} · {number(logTotal)} records</span><button className="secondary-button" disabled={logsLoading || logRows.length < pageSize} onClick={() => setLogsPage(logsPage + 1)}>Next<ChevronRight /></button></div></>}</> }
    function FeedbackTable({ rows, loading, role, updating, onStatusChange }: { rows: any[]; loading: boolean; role: Role; updating: string | null; onStatusChange: (id: string, status: string) => void }) { const feedbackTransitions: Record<string, string[]> = { submitted: ['acknowledged', 'resolved'], acknowledged: ['resolved'], resolved: [] }; return <section className="surface-card full-card"><div className="section-heading"><div><h2>Submitted feedback <span className="count-badge">{rows.length}</span></h2><p>Review model and workflow feedback from staff.</p></div></div><div className="table-wrap"><table><thead><tr><th>Submitted</th><th>Prediction</th><th>Category</th><th>Feedback</th><th>Status</th></tr></thead><tbody>{rows.map((row, i) => { const id = String(row.id ?? row.feedback_id ?? ''); const current = String(row.review_status ?? row.status ?? 'submitted'); const allowedNext = feedbackTransitions[current] || []; return <tr key={id || i}><td>{dateLabel(row.created_at)}</td><td>{String(row.prediction_id ?? '—')}</td><td>{String(row.category ?? row.feedback_type ?? '—').replaceAll('_', ' ')}</td><td className="feedback-comment">{String(row.comments ?? row.feedback ?? '—')}</td><td>{role === 'admin' && id && allowedNext.length ? <select aria-label={`Update feedback ${id} status`} value={current} disabled={updating === id} onChange={e => onStatusChange(id, e.target.value)}>{[current, ...allowedNext].map(status => <option key={status} value={status}>{status.replaceAll('_', ' ')}</option>)}</select> : <span className="status-pill status-pending">{current.replaceAll('_', ' ')}</span>}</td></tr> })}</tbody></table>{loading && <div className="table-loading"><div /><div /><div /></div>}{!loading && !rows.length && <EmptyState title="No feedback submitted" detail="Feedback will appear here when a staff member sends it." icon={MessageSquareText} />}</div></section> }
    function ReportPanel({ data, title, icon: Icon }: { data: unknown; title: string; icon: React.ElementType }) { return <section className="surface-card report-data"><div className="section-heading"><div><div className="eyebrow">MODEL OVERSIGHT</div><h2>{title}</h2></div><span className="section-icon"><Icon /></span></div>{data ? <pre>{JSON.stringify(data, null, 2)}</pre> : <EmptyState title="Report unavailable" detail="The report service did not return content." icon={FileChartColumn} />}</section> }
    function DataTable({ title, rows, loading, columns }: { title: string; rows: any[]; loading: boolean; columns: string[] }) { return <section className="surface-card full-card"><div className="section-heading"><div><h2>{title}</h2><p>Records returned by the ReadmitAI service.</p></div></div><div className="table-wrap"><table><thead><tr>{columns.map(c => <th key={c}>{c.replaceAll('_', ' ')}</th>)}</tr></thead><tbody>{rows.map((row, i) => <tr key={row.id || i}>{columns.map(c => <td key={c}>{String(row[c] ?? '—')}</td>)}</tr>)}</tbody></table>{!loading && !rows.length && <EmptyState title="No records found" detail="No records were returned for this view." />}</div></section> }

    function AdminPage({ onToast }: { onToast: (v: string) => void }) { const [tab, setTab] = useState('users'); const [refresh, setRefresh] = useState(0); const endpoints: Record<string, string> = { users: '/api/auth/users', models: '/api/model-versions', imports: '/api/data-import-jobs', audit: '/api/audit/events' }; const { data, loading, error, reload } = useApiData<unknown>(endpoints[tab], refresh); const rows = asList<any>(data); const [auditSearch, setAuditSearch] = useState(''); const visibleRows = tab === 'audit' && auditSearch.trim() ? rows.filter(row => ['event_type', 'resource_type', 'resource_id', 'status'].some(key => String(row[key] ?? '').toLowerCase().includes(auditSearch.trim().toLowerCase()))) : rows; const [showCreate, setShowCreate] = useState(false); const [newUser, setNewUser] = useState({ email: '', name: '', role: 'clinician', password: '' }); const [busy, setBusy] = useState(false); async function createUser(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); setBusy(true); try { await api('/api/auth/users', { method: 'POST', body: JSON.stringify(newUser) }); setShowCreate(false); setNewUser({ email: '', name: '', role: 'clinician', password: '' }); setRefresh(refresh + 1); onToast('Staff account created.') } catch (err) { onToast(err instanceof Error ? err.message : 'Unable to create staff account.') } finally { setBusy(false) } } async function updateUser(id: string, kind: 'status' | 'role', value: string | boolean) { try { await api(`/api/auth/users/${encodeURIComponent(id)}/${kind}`, { method: 'PATCH', body: JSON.stringify(kind === 'status' ? { is_active: value } : { role: value }) }); setRefresh(refresh + 1); onToast('Staff record updated.') } catch (err) { onToast(err instanceof Error ? err.message : 'Unable to update staff record.') } } async function seed() { try { await api('/api/data-import-jobs/run-synthetic-seed', { method: 'POST' }); setRefresh(refresh + 1); onToast('Synthetic seed job completed.') } catch (err) { onToast(err instanceof Error ? err.message : 'Could not start seed job.') } } const columns: Record<string, string[]> = { users: ['name', 'email_normalized', 'role', 'is_active'], models: ['model_name', 'version', 'status', 'created_at'], imports: ['job_id', 'dataset_label', 'status', 'total_rows_read', 'submitted_at'], audit: ['created_at', 'event_type', 'resource_type', 'resource_id', 'status'] }; return <><PageHeading eyebrow="SYSTEM MANAGEMENT" title="Admin console" description="Manage staff access, model versions, imports, and audit history." action={<button className="secondary-button" onClick={() => setRefresh(refresh + 1)}><Activity />Refresh records</button>} /><div className="tab-list" role="tablist">{[['users', 'Staff users'], ['models', 'Model versions'], ['imports', 'Data import jobs'], ['audit', 'Audit events']].map(([key, label]) => <button role="tab" aria-selected={tab === key} className={tab === key ? 'tab-active' : ''} key={key} onClick={() => setTab(key)}>{label}</button>)}</div><ErrorBanner error={error} retry={reload} />{tab === 'imports' && <div className="admin-action-card surface-card"><div><span className="section-icon"><Sparkles /></span><h2>Seed synthetic data</h2><p>Run the backend’s synthetic seed job for development and evaluation.</p></div><button className="primary-button" onClick={seed}><Plus />Run synthetic seed</button></div>}<section className="surface-card full-card"><div className="list-toolbar"><div><h2>{tab === 'users' ? 'Staff directory' : tab === 'models' ? 'Model registry' : tab === 'imports' ? 'Import job history' : 'Audit event log'} <span className="count-badge">{rows.length}</span></h2><p>{tab === 'users' ? 'Staff access is provisioned by administrators.' : 'Latest records returned by the service.'}</p></div>{tab === 'audit' && <label className="audit-search"><Search /><input aria-label="Search audit events" value={auditSearch} onChange={e => setAuditSearch(e.target.value)} placeholder="Filter audit events" /></label>}{tab === 'users' && <button className="primary-button" onClick={() => setShowCreate(true)}><Plus />Add staff user</button>}{tab === 'models' && <button className="primary-button" onClick={() => setShowCreate(true)}><Plus />Register model</button>}</div><div className="table-wrap"><table><thead><tr>{(columns[tab] || []).map(c => <th key={c}>{c.replaceAll('_', ' ')}</th>)}{(tab === 'users' || tab === 'models') && <th>Manage</th>}</tr></thead><tbody>{visibleRows.map((row: any, i: number) => <tr key={row.id || i}>{(columns[tab] || []).map(c => <td key={c}>{c === 'is_active' ? <span className={`status-pill ${row[c] ? 'status-completed' : 'status-cancelled'}`}>{row[c] ? 'Active' : 'Inactive'}</span> : String(row[c] ?? '—')}</td>)}{tab === 'users' && <td><div className="admin-row-actions"><select aria-label={`Change role for ${row.email_normalized || row.email}`} value={row.role} onChange={e => void updateUser(String(row.id), 'role', e.target.value)}>{['admin', 'clinician', 'pharmacist', 'care_team'].map(r => <option key={r}>{r}</option>)}</select><button className="small-action" onClick={() => void updateUser(String(row.id), 'status', !row.is_active)}>{row.is_active ? 'Deactivate' : 'Activate'}</button></div></td>}{tab === 'models' && <td><select aria-label={`Change lifecycle status for ${row.model_name || row.version}`} value={row.status || ''} onChange={async e => { try { await api(`/api/model-versions/${encodeURIComponent(String(row.id))}/status`, { method: 'PATCH', body: JSON.stringify({ status: e.target.value }) }); setRefresh(refresh + 1); onToast('Model lifecycle updated.') } catch (err) { onToast(err instanceof Error ? err.message : 'Unable to update model.') } }}><option value="" disabled>Change status…</option>{[row.status || 'draft', ...(modelTransitions[String(row.status || 'draft')] || [])].filter((v, idx, arr) => arr.indexOf(v) === idx).map(s => <option key={s} value={s}>{s}</option>)}</select></td>}</tr>)}</tbody></table>{loading && <div className="table-loading"><div /><div /><div /></div>}{!loading && !rows.length && <EmptyState title="No records available" detail={error ? 'Records could not be loaded.' : 'The service has not returned records for this section.'} icon={tab === 'audit' ? ShieldCheck : Users} />}</div></section>{showCreate && <div className="modal-backdrop" onClick={() => setShowCreate(false)}><section className="edit-modal" role="dialog" aria-modal="true" aria-labelledby="admin-modal-title" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">ADMIN CONSOLE</div><h2 id="admin-modal-title">{tab === 'users' ? 'Add staff user' : 'Register model version'}</h2></div><button className="icon-button" aria-label="Close" onClick={() => setShowCreate(false)}><X /></button></div>{tab === 'users' ? <form className="stack-form" onSubmit={createUser}><label>Full name<input required value={newUser.name} onChange={e => setNewUser({ ...newUser, name: e.target.value })} /></label><label>Work email<input type="email" required value={newUser.email} onChange={e => setNewUser({ ...newUser, email: e.target.value })} /></label><label>Temporary password<input type="password" required minLength={8} autoComplete="new-password" value={newUser.password} onChange={e => setNewUser({ ...newUser, password: e.target.value })} /><small>Use a unique temporary password and share it securely.</small></label><label>Role<select value={newUser.role} onChange={e => setNewUser({ ...newUser, role: e.target.value })}>{['admin', 'clinician', 'pharmacist', 'care_team'].map(r => <option key={r}>{r}</option>)}</select></label><button className="primary-button" disabled={busy}>{busy ? 'Creating…' : 'Create staff account'}</button></form> : <RegisterModel onSaved={() => { setShowCreate(false); setRefresh(refresh + 1); onToast('Model version registered.') }} onToast={onToast} />}</section></div>}</> }
    function RegisterModel({ onSaved, onToast }: { onSaved: () => void; onToast: (v: string) => void }) { async function save(e: React.FormEvent<HTMLFormElement>) { e.preventDefault(); const f = new FormData(e.currentTarget); const notesVal = String(f.get('notes') || '').trim(); try { await api('/api/model-versions', { method: 'POST', body: JSON.stringify({ model_name: f.get('model_name'), version: f.get('version'), status: f.get('status') || 'draft', ...(notesVal ? { notes: notesVal } : {}) }) }); onSaved() } catch (err) { onToast(err instanceof Error ? err.message : 'Unable to register model.') } } return <form className="stack-form" onSubmit={save}><label>Model name<input name="model_name" defaultValue="readmission_model_calibrated" required /></label><label>Version<input name="version" placeholder="1.0.0" required /></label><label>Initial status<select name="status" defaultValue="draft"><option value="draft">draft</option><option value="active">active</option></select></label><label>Notes<textarea name="notes" rows={3} maxLength={500} /></label><button className="primary-button">Register model version</button></form> }
    function AccessDenied() { return <div className="access-denied surface-card"><span className="denied-icon"><ShieldCheck /></span><div className="eyebrow">RESTRICTED WORKSPACE</div><h1>You don’t have access to this view.</h1><p>Your current staff role does not include permission to open this section. Contact your organization administrator if you believe this is a mistake.</p><Link href="/" className="primary-button">Return to overview <ArrowRight /></Link></div> }

    function RepeatVisitAnalyticsPage() {
      const [search, setSearch] = useState('');
      const [startDate, setStartDate] = useState('');
      const [endDate, setEndDate] = useState('');
      const [condition, setCondition] = useState('');
      const [minVisits, setMinVisits] = useState('1');
      const [windowDays, setWindowDays] = useState('30');
      const [intStatus, setIntStatus] = useState('');
      const qs = new URLSearchParams({ min_visits: minVisits || '1', readmission_window_days: windowDays || '30', limit: '50' });
      if (search.trim()) qs.set('search', search.trim());
      if (startDate) qs.set('start_date', startDate);
      if (endDate) qs.set('end_date', endDate);
      if (condition.trim()) qs.set('condition', condition.trim());
      if (intStatus) qs.set('intervention_status', intStatus);
      const { data, loading, error, reload } = useApiData<Record<string, any>>(`/api/analytics/repeat-visit-overview?${qs.toString()}`);
      const rows = asList<any>(data?.patients);
      const freqDist = asList<any>(data?.visit_frequency_distribution);
      const repConds = asList<any>(data?.repeated_conditions);
      const gapBreak = asList<any>(data?.intervention_gap_breakdown);
      const readmBuckets = asList<any>(data?.readmission_timeline_buckets);
      const monthlyTrends = asList<any>(data?.visit_trends_by_month);

      return <>
        <PageHeading eyebrow="LONGITUDINAL ANALYTICS" title="Repeat-Visit Intelligence" description="Analyze multi-visit patient cohorts, recurring recorded conditions, care coordination timing gaps, and qualifying readmissions." action={<button className="secondary-button" onClick={reload}><Activity />Refresh analytics</button>} />
        <div className="notice-callout"><ShieldCheck /><span>{data?.notice || 'Synthetic-data analytics only. Predictions are excluded from actual readmission counts.'}</span></div>
        <ErrorBanner error={error} retry={reload} />

        <section className="surface-card full-card" style={{ marginBottom: '18px' }}>
          <div className="filter-controls" style={{ flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <label>Patient name / ID<div className="search-box search-3d"><Search /><input aria-label="Search patient name or ID" placeholder="Search patient name or ID…" value={search} onChange={e => setSearch(e.target.value)} /></div></label>
            <label>Start date<input type="date" className="filter-select" value={startDate} onChange={e => setStartDate(e.target.value)} /></label>
            <label>End date<input type="date" className="filter-select" value={endDate} onChange={e => setEndDate(e.target.value)} /></label>
            <label>Condition<input placeholder="Filter condition…" className="filter-select" value={condition} onChange={e => setCondition(e.target.value)} /></label>
            <label>Min visits<select className="filter-select" value={minVisits} onChange={e => setMinVisits(e.target.value)}><option value="1">1+ visits</option><option value="2">2+ visits</option><option value="3">3+ visits</option></select></label>
            <label>Readmission window<select className="filter-select" value={windowDays} onChange={e => setWindowDays(e.target.value)}><option value="30">30 days</option><option value="14">14 days</option><option value="7">7 days</option></select></label>
            <label>Intervention status<select className="filter-select" value={intStatus} onChange={e => setIntStatus(e.target.value)}><option value="">All statuses</option><option value="pending">Pending</option><option value="in_progress">In progress</option><option value="completed">Completed</option><option value="unreachable">Unreachable</option></select></label>
          </div>
        </section>

        <section className="surface-card full-card" style={{ marginBottom: '18px' }}>
          <div className="section-heading"><div><div className="eyebrow">PATIENT DRILL-DOWN</div><h2>Matching patients <span className="count-badge">{loading ? '…' : data?.total_matching_patients ?? rows.length}</span></h2><p>Click any patient name to open their Patient 360° &amp; Repeat-Visit Intelligence profile.</p></div></div>
          {rows.length ? <div className="table-wrap" style={{ marginTop: '12px' }}><table><thead><tr><th>Patient name</th><th>Total visits</th><th>Subsequent</th><th>{windowDays}d readmissions</th><th>Top condition</th><th>Pending gaps</th><th>Latest risk</th><th>Action</th></tr></thead><tbody>{rows.map((r: any) => <tr key={r.patient_id}><td><Link className="patient-link" href={`/patients/${encodeURIComponent(r.patient_id)}`}>{r.patient_name || r.patient_id}</Link><small className="table-sub">{r.patient_id}</small></td><td><b>{r.total_visits}</b></td><td>{r.subsequent_visits}</td><td>{r.qualifying_readmissions}</td><td>{r.most_common_condition || '—'}</td><td>{r.pending_before_subsequent_visit}</td><td><RiskMeter value={r.latest_risk_probability} /></td><td><Link className="small-action" href={`/patients/${encodeURIComponent(r.patient_id)}`}>Open 360°</Link></td></tr>)}</tbody></table></div> : <EmptyState title="No patients match the selected filters" detail="Adjust search, date range, condition, or minimum visit count." icon={Users} />}
        </section>

        <div className="clinic-bento-grid">
          <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">COHORT</span></div><h3>{loading ? '—' : number(data?.patients_with_multiple_visits)} Repeat</h3><p>Patients with 2+ visits (of {loading ? '—' : number(data?.patients_with_visits)} with visits)</p></div>
          <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">VISITS</span></div><h3>{loading ? '—' : number(data?.total_subsequent_visits)} Subsequent</h3><p>{loading ? '—' : number(data?.total_visits_in_scope)} total visits in scope</p></div>
          <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">{windowDays}D READM</span></div><h3>{loading ? '—' : number(data?.confirmed_qualifying_readmissions)} Confirmed</h3><p>{loading ? '—' : number(data?.undetermined_encounters)} undetermined (missing dates)</p></div>
          <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">GAPS</span></div><h3>{loading ? '—' : number(data?.patients_with_pending_intervention_gaps)} Patients</h3><p>Pending interventions before subsequent visit</p></div>
        </div>

        <div className="overview-grid">
          <section className="surface-card call-card">
            <div className="section-heading"><div><div className="eyebrow">VISIT FREQUENCY</div><h2>Repeat-visit distribution</h2></div></div>
            <div className="outcome-bars">{freqDist.map((f: any) => <OutcomeBar key={f.label} label={f.label} value={f.count} tint="blue" />)}</div>
            <div className="section-heading" style={{ marginTop: '20px' }}><div><div className="eyebrow">READMISSION TIMELINE</div><h2>Days from prior discharge</h2></div></div>
            <div className="outcome-bars">{readmBuckets.map((b: any) => <OutcomeBar key={b.bucket} label={b.bucket} value={b.count} tint="amber" />)}</div>
          </section>

          <section className="surface-card actions-card">
            <div className="section-heading"><div><div className="eyebrow">CONDITIONS &amp; GAPS</div><h2>Recurring recorded conditions</h2></div></div>
            {repConds.length ? <div className="outcome-bars">{repConds.map((c: any) => <OutcomeBar key={c.condition} label={c.condition} value={c.visit_count} tint="green" />)}</div> : <EmptyState title="No repeated conditions" detail="No recurring disease_type values in this filter." icon={HeartPulse} />}
            <div className="section-heading" style={{ marginTop: '20px' }}><div><div className="eyebrow">INTERVENTION GAPS</div><h2>Coordination timing breakdown</h2></div></div>
            <div className="outcome-bars">{gapBreak.map((g: any) => <OutcomeBar key={g.category} label={String(g.category).replaceAll('_', ' ')} value={g.count} tint="amber" />)}</div>
          </section>
        </div>

        {monthlyTrends.length > 0 && <section className="surface-card full-card" style={{ marginTop: '18px' }}>
          <div className="section-heading"><div><div className="eyebrow">VISIT TRENDS</div><h2>Monthly visit volume</h2></div></div>
          <div className="histogram" style={{ height: '140px' }}>{monthlyTrends.slice(-12).map((m: any) => <div className="histogram-col" key={m.month}><span>{m.visit_count}</span><i style={{ height: `${Math.min(100, Math.max(12, m.visit_count * 15))}%` }} /><small>{m.month}</small></div>)}</div>
        </section>}
      </>;
    }

    function CareGapPage({ role, staff, onToast }: { role: Role; staff: Staff; onToast: (v: string) => void }) {
      const [refresh, setRefresh] = useState(0);
      const [priority, setPriority] = useState('');
      const [category, setCategory] = useState('');
      const [taskStatus, setTaskStatus] = useState('');
      const [startDate, setStartDate] = useState('');
      const [endDate, setEndDate] = useState('');
      const [busy, setBusy] = useState(false);
      const [showCreatePlan, setShowCreatePlan] = useState(false);
      const canManage = role === 'admin' || role === 'clinician';
      const { data: patientsList } = useApiData<unknown>('/api/patients?limit=50', 0, canManage && showCreatePlan);
      const patientOptions = asList<any>(patientsList);
      const qs = new URLSearchParams();
      if (priority) qs.set('priority', priority);
      if (category) qs.set('category', category);
      if (taskStatus) qs.set('task_status', taskStatus);
      if (startDate) qs.set('start_date', startDate);
      if (endDate) qs.set('end_date', endDate);
      const { data: overview, loading, error, reload } = useApiData<Record<string, any>>(`/api/analytics/care-gap-overview?${qs.toString()}`, refresh);
      const { data: overdueData } = useApiData<Record<string, any>>('/api/analytics/overdue-followups', refresh);
      const { data: trendsData } = useApiData<Record<string, any>>('/api/analytics/care-gap-trends', refresh);

      const gaps = asList<any>(overview?.patient_gaps);
      const resolvedHistory = asList<any>(overview?.resolution_history);
      const byCat = asList<any>(overview?.gaps_by_category);
      const byPri = asList<any>(overview?.gaps_by_priority);
      const overdueTasks = asList<any>(overdueData?.overdue_tasks);
      const upcomingTasks = asList<any>(overdueData?.upcoming_tasks);
      const unassignedTasks = asList<any>(overdueData?.unassigned_tasks);
      const gapTrends = asList<any>(trendsData?.care_gap_trends);

      const dietPlans = asList<any>(overview?.patient_diet_plans);

      async function runScan() {
        setBusy(true);
        try {
          const res = await api<any>('/api/care-gaps/detect', { method: 'POST' });
          setRefresh(r => r + 1);
          void mutate('/api/notifications?limit=25');
          onToast(`CareGap scan complete: ${res.gaps_created} new gap(s), ${res.newly_overdue_tasks} newly overdue task(s).`);
        } catch (e) { onToast(e instanceof Error ? e.message : 'CareGap scan failed.'); }
        finally { setBusy(false); }
      }

      async function completeTask(taskId: string) {
        setBusy(true);
        try {
          await api(`/api/care-followup-tasks/${encodeURIComponent(taskId)}/complete`, { method: 'POST', body: JSON.stringify({ completion_notes: 'Completed from CareGap AI console' }) });
          setRefresh(r => r + 1);
          onToast('Task marked completed and linked gaps resolved.');
        } catch (e) { onToast(e instanceof Error ? e.message : 'Could not complete task.'); }
        finally { setBusy(false); }
      }

      async function resolveGap(gapId: string) {
        setBusy(true);
        try {
          await api(`/api/care-gaps/${encodeURIComponent(gapId)}/resolve`, { method: 'POST', body: JSON.stringify({ resolution_notes: 'Resolved from CareGap AI console' }) });
          setRefresh(r => r + 1);
          onToast('Care gap resolved.');
        } catch (e) { onToast(e instanceof Error ? e.message : 'Could not resolve gap.'); }
        finally { setBusy(false); }
      }

      return <>
        <PageHeading eyebrow="CAREGAP AI · DISCHARGE FOLLOW-UP MONITORING" title="CareGap AI" description="Monitor discharge follow-up plans, overdue activities, unassigned tasks, and prioritized care gaps." action={<div className="heading-action">{canManage && <button className="secondary-button" onClick={() => setShowCreatePlan(true)}><Plus />Create follow-up plan</button>}{canManage && <button className="primary-button" disabled={busy} onClick={runScan}><Activity />{busy ? 'Scanning…' : 'Run CareGap scan'}</button>}<button className="secondary-button" onClick={reload}><Activity />Refresh</button></div>} />
        <div className="notice-callout"><ShieldCheck /><span>{overview?.notice || 'CareGap AI tracks recorded discharge follow-up documentation only. Missing records indicate documentation not recorded.'}</span></div>
        <ErrorBanner error={error} retry={reload} />

        <section className="surface-card full-card" style={{ marginBottom: '18px' }}>
          <div className="filter-controls" style={{ flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <label>From<input type="date" className="filter-select" value={startDate} onChange={e => setStartDate(e.target.value)} /></label>
            <label>To<input type="date" className="filter-select" value={endDate} onChange={e => setEndDate(e.target.value)} /></label>
            <label>Priority<select className="filter-select" value={priority} onChange={e => setPriority(e.target.value)}><option value="">All priorities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></label>
            <label>Task status<select className="filter-select" value={taskStatus} onChange={e => setTaskStatus(e.target.value)}><option value="">All statuses</option><option value="pending">Pending</option><option value="in_progress">In progress</option><option value="overdue">Overdue</option><option value="completed">Completed</option></select></label>
            <label>Category<select className="filter-select" value={category} onChange={e => setCategory(e.target.value)}><option value="">All categories</option>{['missing_appointment', 'overdue_followup_call', 'incomplete_medication_review', 'missing_discharge_acknowledgement', 'unresolved_followup_task', 'unassigned_followup_task', 'repeated_care_gap'].map(c => <option key={c} value={c}>{c.replaceAll('_', ' ')}</option>)}</select></label>
          </div>
        </section>

        <div className="clinic-bento-grid">
          <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">ACTIVE GAPS</span></div><h3>{loading ? '—' : number(overview?.total_active_gaps)} Open</h3><p>{loading ? '—' : `${number(overview?.high_priority_gaps)} high-priority alerts`}</p></div>
          <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">OVERDUE</span></div><h3>{loading ? '—' : number(overview?.overdue_tasks)} Overdue</h3><p>{loading ? '—' : `${number(overview?.tasks_due_today)} due today`}</p></div>
          <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">UNASSIGNED</span></div><h3>{loading ? '—' : number(overview?.unassigned_tasks)} Tasks</h3><p>{loading ? '—' : `${number(overview?.completed_tasks)} completed (${number(overview?.task_completion_rate, 1)}%)`}</p></div>
          <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">RESOLUTION</span></div><h3>{loading ? '—' : `${number(overview?.care_gap_resolution_rate, 1)}%`}</h3><p>{loading ? '—' : `${number(overview?.resolved_gaps)} resolved care gaps`}</p></div>
        </div>

        <section className="surface-card full-card" style={{ marginBottom: '18px' }}>
          <div className="section-heading"><div><div className="eyebrow">ACTIVE CARE GAPS</div><h2>Patient care-gap queues <span className="count-badge">{gaps.length}</span></h2><p>Each patient has a dedicated care-gap queue prioritized by overdue duration, task urgency, risk score, and visit history.</p></div></div>
          {gaps.length ? (() => {
            const grouped = new Map<string, { patient_id: string; patient_name: string; items: any[] }>();
            for (const g of gaps) {
              const pid = String(g.patient_id || '');
              if (!grouped.has(pid)) grouped.set(pid, { patient_id: pid, patient_name: g.patient_name || pid, items: [] });
              grouped.get(pid)!.items.push(g);
            }
            return <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', marginTop: '14px' }}>
              {Array.from(grouped.values()).map((grp) => {
                const highest = grp.items.some(i => i.severity === 'high') ? 'high' : grp.items.some(i => i.severity === 'medium') ? 'medium' : 'low';
                return <div key={grp.patient_id} style={{ border: '1px solid #dbeafe', borderRadius: '14px', padding: '16px', background: '#f8fafc' }}>
                  <div className="section-heading" style={{ marginBottom: '10px' }}>
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                        <Link className="patient-link" href={`/patients/${encodeURIComponent(grp.patient_id)}`} style={{ fontSize: '16px' }}>{grp.patient_name}</Link>
                        <span className="count-badge">{grp.items.length} open</span>
                        <span className={`status-pill status-${highest === 'high' ? 'high' : 'pending'}`}>Top priority: {highest}</span>
                      </div>
                      <small className="table-sub">Patient ID: {grp.patient_id}</small>
                    </div>
                    <Link className="small-action" href={`/patients/${encodeURIComponent(grp.patient_id)}`}>Open 360°</Link>
                  </div>
                  <div className="table-wrap"><table><thead><tr><th>Category &amp; description</th><th>Priority</th><th>Due date</th><th>Assigned</th><th>Action</th></tr></thead><tbody>{grp.items.map((g: any) => <tr key={g.gap_id}><td><b>{String(g.gap_category).replaceAll('_', ' ')}</b><div><small>{g.description}</small></div><div><small style={{ color: 'var(--muted)' }}>Priority reason: {g.priority_reason}</small></div></td><td><span className={`status-pill status-${g.severity === 'high' ? 'high' : 'pending'}`}>{g.severity}</span></td><td>{dateLabel(g.due_date)}</td><td>{g.assigned_staff_name || 'Unassigned'}</td><td><button className="small-action" disabled={busy} onClick={() => void resolveGap(g.gap_id)}>Resolve</button></td></tr>)}</tbody></table></div>
                </div>;
              })}
            </div>;
          })() : <EmptyState title="No open care gaps" detail="Run CareGap scan or create discharge follow-up plans in Patient 360°." icon={Check} />}
        </section>

        <section className="surface-card full-card" style={{ marginBottom: '18px' }}>
          <div className="section-heading"><div><div className="eyebrow">POST-DISCHARGE NUTRITION &amp; FOLLOW-UP PLANS</div><h2>Patient Diet &amp; Follow-up Plans <span className="count-badge">{dietPlans.length}</span></h2><p>Automatically generated per patient based on their primary disease when creating a follow-up plan or running CareGap scan.</p></div></div>
          {dietPlans.length ? <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '14px', marginTop: '14px' }}>
            {dietPlans.map((item: any) => {
              const dp = item.diet_plan || {};
              return <div key={item.plan_id} style={{ border: '1px solid #dbeafe', borderRadius: '14px', padding: '16px', background: '#f8fafc' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '8px', flexWrap: 'wrap' }}>
                  <div>
                    <Link className="patient-link" href={`/patients/${encodeURIComponent(item.patient_id)}`} style={{ fontSize: '15px' }}>{item.patient_name || item.patient_id}</Link>
                    <small className="table-sub" style={{ display: 'block' }}>{item.disease_type || dp.condition || 'General Discharge'} · Due {dateLabel(item.followup_due_date)}</small>
                  </div>
                  <span className="status-pill status-completed">{dp.plan_title || 'Recovery Diet'}</span>
                </div>
                <div style={{ marginTop: '10px', fontSize: '12.5px' }}>
                  <b style={{ color: '#15803d' }}>Eat:</b>
                  <ul style={{ margin: '4px 0 8px', paddingLeft: '16px' }}>{asList<string>(dp.foods_to_eat).map((f, i) => <li key={i}>{f}</li>)}</ul>
                  <b style={{ color: '#b91c1c' }}>Avoid:</b>
                  <ul style={{ margin: '4px 0 8px', paddingLeft: '16px' }}>{asList<string>(dp.foods_to_avoid).map((f, i) => <li key={i}>{f}</li>)}</ul>
                  {dp.hydration_and_meal_tips && <p style={{ margin: 0, color: 'var(--muted)' }}><b>Tips:</b> {dp.hydration_and_meal_tips}</p>}
                </div>
              </div>;
            })}
          </div> : <EmptyState title="No follow-up & diet plans yet" detail="Click Create follow-up plan or Run CareGap scan to generate disease-specific diet plans." icon={HeartPulse} />}
        </section>

        <div className="overview-grid">
          <section className="surface-card call-card">
            <div className="section-heading"><div><div className="eyebrow">OVERDUE &amp; UPCOMING</div><h2>Overdue follow-up tasks ({overdueTasks.length})</h2></div></div>
            {overdueTasks.length ? <div className="table-wrap"><table><thead><tr><th>Patient</th><th>Task</th><th>Due</th><th>Action</th></tr></thead><tbody>{overdueTasks.slice(0, 15).map((t: any) => <tr key={t.task_id}><td><Link className="patient-link" href={`/patients/${encodeURIComponent(t.patient_id)}`}>{t.patient_name || t.patient_id}</Link></td><td>{t.description}</td><td>{dateLabel(t.due_date)}</td><td><button className="small-action" disabled={busy} onClick={() => void completeTask(t.task_id)}>Complete</button></td></tr>)}</tbody></table></div> : <EmptyState title="No overdue tasks" detail="All scheduled follow-up tasks are on track." icon={Check} />}
            <div className="section-heading" style={{ marginTop: '18px' }}><div><div className="eyebrow">UPCOMING</div><h3>Upcoming &amp; unassigned ({upcomingTasks.length} / {unassignedTasks.length})</h3></div></div>
            <p style={{ fontSize: '13px', color: 'var(--muted)' }}>{upcomingTasks.length} upcoming task(s) · {unassignedTasks.length} unassigned task(s).</p>
          </section>

          <section className="surface-card actions-card">
            <div className="section-heading"><div><div className="eyebrow">CATEGORY ANALYTICS</div><h2>Care gaps by category &amp; priority</h2></div></div>
            <div className="outcome-bars">{byCat.map((c: any) => <OutcomeBar key={c.category} label={String(c.category).replaceAll('_', ' ')} value={c.count} tint="amber" />)}</div>
            <div className="outcome-bars" style={{ marginTop: '16px' }}>{byPri.map((p: any) => <OutcomeBar key={p.priority} label={`Priority: ${p.priority}`} value={p.count} tint={p.priority === 'high' ? 'amber' : 'blue'} />)}</div>
          </section>
        </div>

        {(gapTrends.length > 0 || resolvedHistory.length > 0) && <div className="overview-grid" style={{ marginTop: '18px' }}>
          <section className="surface-card call-card">
            <div className="section-heading"><div><div className="eyebrow">TRENDS</div><h2>Detection vs. resolution</h2></div></div>
            {gapTrends.length ? <div className="table-wrap"><table><thead><tr><th>Date</th><th>Detected</th><th>Resolved</th></tr></thead><tbody>{gapTrends.slice(-10).map((tr: any) => <tr key={tr.date}><td>{dateLabel(tr.date)}</td><td>{tr.detected}</td><td>{tr.resolved}</td></tr>)}</tbody></table></div> : <EmptyState title="No trend data yet" detail="Trends populate as gaps are detected and resolved." icon={Activity} />}
          </section>
          <section className="surface-card actions-card">
            <div className="section-heading"><div><div className="eyebrow">RESOLUTION HISTORY</div><h2>Recently resolved gaps ({resolvedHistory.length})</h2></div></div>
            {resolvedHistory.length ? <div className="table-wrap"><table><thead><tr><th>Patient</th><th>Category</th><th>Resolved</th></tr></thead><tbody>{resolvedHistory.slice(0, 10).map((g: any) => <tr key={g.gap_id}><td><Link className="patient-link" href={`/patients/${encodeURIComponent(g.patient_id)}`}>{g.patient_name || g.patient_id}</Link></td><td>{String(g.gap_category).replaceAll('_', ' ')}</td><td>{dateLabel(g.resolution_date)}</td></tr>)}</tbody></table></div> : <EmptyState title="No resolved gaps yet" detail="Resolved care gaps will appear here." icon={Check} />}
          </section>
        </div>}
        {showCreatePlan && <div className="modal-backdrop" onClick={() => setShowCreatePlan(false)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">CAREGAP AI</div><h2>Create discharge follow-up plan</h2></div><button className="icon-button" aria-label="Close" onClick={() => setShowCreatePlan(false)}><X /></button></div><form className="stack-form" onSubmit={async e => { e.preventDefault(); setBusy(true); const f = new FormData(e.currentTarget); const ptId = String(f.get('patient_id') || ''); try { await api('/api/discharge-followups', { method: 'POST', body: JSON.stringify({ patient_id: ptId, discharge_date: f.get('discharge_date'), followup_due_date: f.get('followup_due_date'), assigned_staff_id: staff.id || null, notes: String(f.get('notes') || '').trim() || null }) }); setShowCreatePlan(false); setRefresh(r => r + 1); void mutate('/api/notifications?limit=25'); onToast('Discharge follow-up & diet plan created. Click Run CareGap scan to detect gaps.') } catch (err) { onToast(err instanceof Error ? err.message : 'Could not create plan.') } finally { setBusy(false) } }}><label>Patient<select name="patient_id" required defaultValue="">{!patientOptions.length && <option value="">Loading patients…</option>}{patientOptions.length > 0 && <option value="" disabled>Select a patient…</option>}{patientOptions.map((pt: any) => <option key={pt.patient_id} value={pt.patient_id}>{pt.patient_name || pt.patient_id} ({pt.patient_id} · discharged {pt.discharge_date})</option>)}</select></label><label>Discharge date<input name="discharge_date" type="date" required defaultValue={new Date().toISOString().slice(0, 10)} /></label><label>Follow-up due date<input name="followup_due_date" type="date" required defaultValue={new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10)} /></label><label>Notes (optional)<textarea name="notes" maxLength={500} rows={3} /></label><button className="primary-button" disabled={busy}><Check />{busy ? 'Creating…' : 'Create follow-up plan'}</button></form></section></div>}
      </>;
    }

    function PharmacyPage({ role, staff, onToast }: { role: Role; staff: Staff; onToast: (v: string) => void }) {
      const [tab, setTab] = useState<'dispense' | 'dashboard' | 'catalogue' | 'orders'>('dispense');
      const [refresh, setRefresh] = useState(0);
      const [patientQuery, setPatientQuery] = useState('');
      const [selectedPatientId, setSelectedPatientId] = useState('');
      const [selectedVisitId, setSelectedVisitId] = useState('');
      const [rxRef, setRxRef] = useState('');
      const [orderNotes, setOrderNotes] = useState('');
      const [orderDiscountInr, setOrderDiscountInr] = useState('0');
      const [cart, setCart] = useState<Array<{ medicine: any; quantity: number; discount_inr: number; dosage_instructions: string; duration_days: string }>>([]);
      const [medSearch, setMedSearch] = useState('');
      const [medFormFilter, setMedFormFilter] = useState('');
      const [showAddMed, setShowAddMed] = useState(false);
      const [adjustStockMed, setAdjustStockMed] = useState<any>(null);
      const [invoiceOrder, setInvoiceOrder] = useState<any>(null);
      const [confirmedOrder, setConfirmedOrder] = useState<any>(null);
      const [receiptOrder, setReceiptOrder] = useState<any>(null);
      const [pendingPaymentInfo, setPendingPaymentInfo] = useState<any>(null);
      const [manualPaymentId, setManualPaymentId] = useState('');
      const [medBusy, setMedBusy] = useState(false);
      const [busy, setBusy] = useState(false);

      const canDispense = role === 'admin' || role === 'pharmacist';
      const { data: patientMatches, error: patientSearchError } = useApiData<any[]>(`/api/pharmacy/patients/search?q=${encodeURIComponent(patientQuery.trim())}`, refresh);
      const { data: patientCtx } = useApiData<any>(selectedPatientId ? `/api/pharmacy/patients/${encodeURIComponent(selectedPatientId)}` : '', refresh, Boolean(selectedPatientId));
      const { data: medsData, error: medsError } = useApiData<any>(`/api/pharmacy/medicines?q=${encodeURIComponent(medSearch.trim())}&dosage_form=${encodeURIComponent(medFormFilter)}`, refresh);
      const { data: reportsData } = useApiData<any>('/api/pharmacy/reports', refresh);
      const { data: ordersData } = useApiData<any>('/api/pharmacy/orders?limit=50', refresh);

      const meds = asList<any>(medsData?.items ?? medsData);
      const orders = asList<any>(ordersData?.items ?? ordersData);

      useEffect(() => {
        if (typeof window === 'undefined') return;
        const params = new URLSearchParams(window.location.search);
        const plinkId = params.get('razorpay_payment_link_id');
        const plinkRef = params.get('razorpay_payment_link_reference_id');
        const plinkStatus = params.get('razorpay_payment_link_status');
        const rzpPaymentId = params.get('razorpay_payment_id');
        const rzpSig = params.get('razorpay_signature');
        if (!plinkId || !plinkRef || !plinkStatus || !rzpPaymentId || !rzpSig) return;
        (async () => {
          try {
            await api('/api/pharmacy/payments/verify-link', {
              method: 'POST', body: JSON.stringify({
                razorpay_payment_link_id: plinkId,
                razorpay_payment_link_reference_id: plinkRef,
                razorpay_payment_link_status: plinkStatus,
                razorpay_payment_id: rzpPaymentId,
                razorpay_signature: rzpSig,
              })
            });
            setPendingPaymentInfo(null);
            const latest = await api<any>(`/api/pharmacy/orders/${encodeURIComponent(plinkRef)}`);
            setConfirmedOrder((prev: any) => prev && prev.order_number === plinkRef ? latest : prev);
            setInvoiceOrder(latest);
            setRefresh(r => r + 1);
            onToast(`Payment verified & receipt generated for ${plinkRef}.`);
          } catch (err) {
            onToast(err instanceof Error ? err.message : 'Razorpay Payment Link verification failed.');
          } finally {
            window.history.replaceState({}, '', window.location.pathname);
          }
        })();
      }, [onToast]);

      function addToCart(med: any) {
        setCart(prev => {
          const idx = prev.findIndex(c => c.medicine.medicine_id === med.medicine_id);
          if (idx >= 0) { const copy = [...prev]; copy[idx] = { ...copy[idx], quantity: copy[idx].quantity + 1 }; return copy; }
          return [...prev, { medicine: med, quantity: 1, discount_inr: 0, dosage_instructions: '', duration_days: '' }];
        });
      }

      const previewSubtotalPaise = cart.reduce((sum, row) => sum + Number(row.medicine.unit_price_paise || 0) * row.quantity, 0);
      const previewTaxPaise = cart.reduce((sum, row) => {
        const lineSub = Number(row.medicine.unit_price_paise || 0) * row.quantity;
        const lineDisc = Math.round((row.discount_inr || 0) * 100);
        return sum + Math.round(Math.max(0, lineSub - lineDisc) * (Number(row.medicine.tax_rate || 0) / 100));
      }, 0);
      const previewDiscountPaise = cart.reduce((sum, row) => sum + Math.round((row.discount_inr || 0) * 100), 0) + Math.round((Number(orderDiscountInr) || 0) * 100);
      const previewTotalPaise = Math.max(0, previewSubtotalPaise + previewTaxPaise - previewDiscountPaise);

      async function openRazorpayCheckout(orderNumber: string) {
        setBusy(true);
        try {
          const linkRes = await api<any>('/api/pharmacy/payments/create-link', { method: 'POST', body: JSON.stringify({ order_number: orderNumber }) });
          setPendingPaymentInfo(linkRes);
          if (typeof window !== 'undefined' && linkRes?.payment_url) {
            window.open(linkRes.payment_url, '_blank', 'noopener,noreferrer');
          }
          setRefresh(r => r + 1);
          onToast(linkRes?.message || 'Razorpay payment page opened. Payment remains pending until verified.');
        } catch (err) {
          onToast(err instanceof Error ? err.message : 'Could not open Razorpay payment page.');
        } finally { setBusy(false); }
      }

      async function checkPaymentStatus(orderNumber: string) {
        setBusy(true);
        try {
          const latest = await api<any>(`/api/pharmacy/orders/${encodeURIComponent(orderNumber)}`);
          if (confirmedOrder && confirmedOrder.order_number === orderNumber) { setConfirmedOrder(latest); }
          setRefresh(r => r + 1);
          if (latest?.payment_status === 'paid') {
            setPendingPaymentInfo(null);
            setInvoiceOrder(latest);
            onToast(`Payment verified & receipt generated for ${orderNumber}.`);
          } else {
            onToast(`Order ${orderNumber} is still pending payment verification.`);
          }
        } catch (err) {
          onToast(err instanceof Error ? err.message : 'Could not check payment status.');
        } finally { setBusy(false); }
      }

      async function verifyByPaymentId(orderNumber: string) {
        const pid = manualPaymentId.trim();
        if (!pid) { onToast('Enter the Razorpay Payment ID (e.g. pay_UCNLgH0LIpluOp).'); return; }
        setBusy(true);
        try {
          await api('/api/pharmacy/payments/verify-payment-id', { method: 'POST', body: JSON.stringify({ order_number: orderNumber, razorpay_payment_id: pid }) });
          const latest = await api<any>(`/api/pharmacy/orders/${encodeURIComponent(orderNumber)}`);
          setConfirmedOrder(latest);
          setPendingPaymentInfo(null);
          setManualPaymentId('');
          setInvoiceOrder(latest);
          setRefresh(r => r + 1);
          onToast(`Payment ${pid} verified & receipt generated!`);
        } catch (err) {
          onToast(err instanceof Error ? err.message : 'Could not verify Razorpay Payment ID.');
        } finally { setBusy(false); }
      }

      async function completeManualPayment(orderNumber: string) {
        setBusy(true);
        try {
          await api('/api/pharmacy/payments/confirm-manual', { method: 'POST', body: JSON.stringify({ order_number: orderNumber, razorpay_payment_id: manualPaymentId.trim() || null }) });
          const latest = await api<any>(`/api/pharmacy/orders/${encodeURIComponent(orderNumber)}`);
          setConfirmedOrder(latest);
          setReceiptOrder(latest);
          setPendingPaymentInfo(null);
          setManualPaymentId('');
          setRefresh(r => r + 1);
          onToast(`Payment completed & receipt generated for ${orderNumber}.`);
        } catch (err) {
          onToast(err instanceof Error ? err.message : 'Could not mark payment completed.');
        } finally { setBusy(false); }
      }

      async function submitOrder(payNow: boolean) {
        if (!selectedPatientId) { onToast('Select a patient first.'); return; }
        if (!cart.length) { onToast('Add at least one medicine.'); return; }
        setBusy(true);
        try {
          const idem = (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') ? crypto.randomUUID() : `phm-${Date.now()}`;
          const created = await api<any>('/api/pharmacy/orders', {
            method: 'POST', body: JSON.stringify({
              patient_id: selectedPatientId,
              visit_id: selectedVisitId || null,
              prescription_reference: rxRef.trim() || null,
              order_discount_inr: Number(orderDiscountInr) || 0,
              notes: orderNotes.trim() || null,
              idempotency_key: idem,
              items: cart.map(c => ({
                medicine_id: c.medicine.medicine_id,
                quantity: c.quantity,
                discount_inr: Number(c.discount_inr) || 0,
                dosage_instructions: c.dosage_instructions.trim() || null,
                duration_days: c.duration_days ? Number(c.duration_days) : null,
              })),
            })
          });
          setCart([]); setOrderNotes(''); setOrderDiscountInr('0'); setConfirmedOrder(created); setRefresh(r => r + 1);
          onToast(`Order ${created.order_number} confirmed (${formatInrFromPaise(created.total_amount_paise)}).`);
          if (payNow) { await openRazorpayCheckout(created.order_number); }
        } catch (err) { onToast(err instanceof Error ? err.message : 'Could not create pharmacy order.'); }
        finally { setBusy(false); }
      }

      async function handleInlineAddMedicine(e: React.FormEvent<HTMLFormElement>) {
        e.preventDefault(); if (medBusy) return; setMedBusy(true);
        const form = e.currentTarget; const f = new FormData(form);
        const name = String(f.get('medicine_name') || '').trim();
        const price = Number(f.get('unit_price_inr'));
        if (name.length < 2) { onToast('Medicine name must be at least 2 characters.'); setMedBusy(false); return; }
        if (!Number.isFinite(price) || price <= 0) { onToast('Enter a valid positive price in INR.'); setMedBusy(false); return; }
        try {
          await api('/api/pharmacy/medicines', {
            method: 'POST', body: JSON.stringify({
              medicine_name: name,
              generic_name: name,
              unit_price_inr: price,
              category: String(f.get('category') || '').trim() || 'Tablets',
              strength: String(f.get('strength') || '').trim(),
              description: String(f.get('description') || '').trim() || null,
            })
          });
          form.reset(); setRefresh(r => r + 1);
          onToast(`Medicine '${name}' saved to MongoDB.`);
        } catch (err) { onToast(err instanceof Error ? err.message : 'Could not add medicine.'); }
        finally { setMedBusy(false); }
      }

      return <>
        <PageHeading eyebrow="PHARMACY & MEDICATION BILLING" title="Pharmacy & Tablets" description="Select an existing patient, dispense prescribed medicines, generate itemised bills, and collect verified Razorpay payments." action={<div className="heading-action">{canDispense && <button className="secondary-button" onClick={() => setShowAddMed(true)}><Plus />Add medicine</button>}<button className="secondary-button" onClick={() => setRefresh(r => r + 1)}><Activity />Refresh</button></div>} />
        <div className="notice-callout"><ShieldCheck /><span>All final bill totals are calculated on the backend in integer paise (INR). Orders are only marked paid after Razorpay signature verification.</span></div>
        <ErrorBanner error={patientSearchError || medsError} retry={() => setRefresh(r => r + 1)} />

        <div className="tab-list" role="tablist">
          {[['dispense', '1. Select Patient & Order'], ['dashboard', 'Dashboard & Reports'], ['catalogue', `Medicine Catalogue (${meds.length})`], ['orders', `Orders & Invoices (${orders.length})`]].map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'tab-active' : ''} onClick={() => setTab(k as any)}>{l}</button>)}
        </div>

        {tab === 'dispense' && <div className="report-grid">
          <section className="surface-card full-card">
            <div className="section-heading"><div><div className="eyebrow">1. SELECT PATIENT</div><h2>Select existing patient</h2><p>Search by Patient name, Patient ID, or phone number. Duplicate patient records are never created.</p></div></div>
            <div className="filter-controls" style={{ marginTop: '12px' }}><label className="search-box search-3d"><Search /><input aria-label="Search patient for pharmacy" placeholder="Search Patient name, ID, or phone…" value={patientQuery} onChange={e => setPatientQuery(e.target.value)} /></label></div>
            <div className="table-wrap" style={{ marginTop: '12px' }}>
              <table><thead><tr><th>Patient</th><th>Patient ID</th><th>Age / Sex</th><th>Latest discharge</th><th>Action</th></tr></thead><tbody>{asList<any>(patientMatches).slice(0, 8).map((pt: any) => <tr key={pt.patient_id}><td><b>{pt.patient_name || pt.patient_id}</b><div><small>{pt.disease_type || '—'}</small></div></td><td><code>{pt.patient_id}</code></td><td>{pt.age ?? '—'} · {pt.sex || '—'}</td><td>{dateLabel(pt.discharge_date)}</td><td><button className={selectedPatientId === pt.patient_id ? 'primary-button' : 'small-action'} onClick={() => { setSelectedPatientId(pt.patient_id); setSelectedVisitId(''); setConfirmedOrder(null) }}>{selectedPatientId === pt.patient_id ? 'Selected' : 'Select patient'}</button></td></tr>)}</tbody></table>
            </div>
            {selectedPatientId && patientCtx?.patient && <div style={{ marginTop: '14px', padding: '14px', borderRadius: '12px', background: '#eff6ff', border: '1px solid #bfdbfe' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
                <div><b>Selected Patient: {patientCtx.patient.patient_name || patientCtx.patient.patient_id}</b> · <code>{patientCtx.patient.patient_id}</code> · Paid: {formatInrFromPaise(patientCtx.summary?.total_paid_paise)} · Outstanding: {formatInrFromPaise(patientCtx.summary?.outstanding_paise)}</div>
                <Link className="small-action" href={`/patients/${encodeURIComponent(selectedPatientId)}`}>Open 360°</Link>
              </div>
              <div className="prediction-fields" style={{ marginTop: '10px' }}>
                <label>Link to hospital visit<select value={selectedVisitId} onChange={e => setSelectedVisitId(e.target.value)}><option value="">General / No specific visit</option>{asList<any>(patientCtx.visits).map((v: any) => <option key={v.visit_id} value={v.visit_id}>Visit #{v.visit_number} · {v.visit_date} ({v.department || v.admission_status})</option>)}</select></label>
                <label>Prescription reference (optional)<input value={rxRef} onChange={e => setRxRef(e.target.value)} placeholder="e.g. RX-2026-001" /></label>
              </div>
            </div>}
          </section>

          <section className="surface-card full-card">
            <div className="section-heading"><div><div className="eyebrow">2. ADD MEDICINE</div><h2>Add Medicine to MongoDB</h2><p>Save new medicines directly to MongoDB (<code>medication_catalog</code>). {!canDispense && 'Sign in as Pharmacist or Administrator to add medicines.'}</p></div></div>
            {canDispense && <form className="stack-form" style={{ marginTop: '12px' }} onSubmit={handleInlineAddMedicine}>
              <div className="prediction-fields">
                <label>Medicine Name (required)<input name="medicine_name" required minLength={2} maxLength={120} placeholder="e.g. Paracetamol 500mg" /></label>
                <label>Medicine Price in INR ₹ (required)<input name="unit_price_inr" type="number" step="0.01" min="0.01" required placeholder="e.g. 30" /></label>
                <label>Category (optional)<input name="category" maxLength={80} placeholder="e.g. Tablets" /></label>
                <label>Strength (optional)<input name="strength" maxLength={60} placeholder="e.g. 500mg" /></label>
                <label style={{ gridColumn: '1 / -1' }}>Description (optional)<input name="description" maxLength={300} placeholder="e.g. Fever and mild pain relief" /></label>
              </div>
              <button className="primary-button" style={{ alignSelf: 'flex-start' }} disabled={medBusy}><Plus />{medBusy ? 'Saving…' : 'Add Medicine'}</button>
            </form>}
          </section>

        <div className="overview-grid">
            <section className="surface-card call-card">
              <div className="section-heading"><div><div className="eyebrow">3. AVAILABLE MEDICINES</div><h2>Saved Medicines ({meds.filter((m: any) => m.is_active).length})</h2><p>Loaded live from MongoDB. Click + Add to add to cart.</p></div></div>
              <div className="filter-controls" style={{ margin: '10px 0' }}><label className="search-box search-3d"><Search /><input placeholder="Search medicines by name…" value={medSearch} onChange={e => setMedSearch(e.target.value)} /></label></div>
              {meds.filter((m: any) => m.is_active).length ? <div className="table-wrap"><table><thead><tr><th>Medicine</th><th>Category / Strength</th><th>Price</th><th>Action</th></tr></thead><tbody>{meds.filter((m: any) => m.is_active).map((m: any) => <tr key={m.medicine_id}><td><b>{m.medicine_name}</b></td><td>{m.category || 'Tablets'}{m.strength ? ` · ${m.strength}` : ''}</td><td><b>₹{Number(m.unit_price_inr).toFixed(2)}</b></td><td>{canDispense && <button className="small-action" onClick={() => addToCart(m)}><Plus />Add</button>}</td></tr>)}</tbody></table></div> : <EmptyState title="No medicines found" detail="Add a medicine above to save it to MongoDB." icon={HeartPulse} />}
            </section>

            <section className="surface-card actions-card">
              <div className="section-heading"><div><div className="eyebrow">4. PATIENT CART &amp; BILLING</div><h2>Cart &amp; Automatic Bill ({cart.length})</h2></div></div>
              {cart.length ? <>
                <div className="table-wrap"><table><thead><tr><th>Medicine</th><th>Price</th><th>Quantity</th><th>Total</th><th /></tr></thead><tbody>{cart.map((c, i) => <tr key={c.medicine.medicine_id}><td><b>{c.medicine.medicine_name}</b></td><td>₹{Number(c.medicine.unit_price_inr).toFixed(2)}</td><td><div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}><button type="button" className="small-action" onClick={() => { if (c.quantity <= 1) return; const copy = [...cart]; copy[i] = { ...copy[i], quantity: c.quantity - 1 }; setCart(copy) }}>-</button><b>{c.quantity}</b><button type="button" className="small-action" onClick={() => { const copy = [...cart]; copy[i] = { ...copy[i], quantity: c.quantity + 1 }; setCart(copy) }}>+</button></div></td><td><b>₹{((c.medicine.unit_price_paise * c.quantity) / 100).toFixed(2)}</b></td><td><button type="button" className="icon-button" aria-label="Remove" onClick={() => setCart(cart.filter((_, idx) => idx !== i))}><X /></button></td></tr>)}</tbody></table></div>
                <div className="prediction-fields" style={{ marginTop: '10px' }}>
                  <label>Discount (₹)<input type="number" min={0} value={orderDiscountInr} onChange={e => setOrderDiscountInr(e.target.value)} /></label>
                  <label>Notes<input value={orderNotes} onChange={e => setOrderNotes(e.target.value)} placeholder="Optional notes" /></label>
                </div>
                <div className="breakdown-row"><span>Subtotal</span><b>{formatInrFromPaise(previewSubtotalPaise)}</b></div>
                <div className="breakdown-row"><span>Tax</span><b>{formatInrFromPaise(previewTaxPaise)}</b></div>
                <div className="breakdown-row"><span>Discount</span><b>-{formatInrFromPaise(previewDiscountPaise)}</b></div>
                <div className="breakdown-row" style={{ fontSize: '18px' }}><span>Grand Total</span><b>{formatInrFromPaise(previewTotalPaise)}</b></div>
                {canDispense && <div style={{ display: 'flex', gap: '10px', marginTop: '14px', flexWrap: 'wrap' }}><button className="primary-button" disabled={busy || !selectedPatientId} onClick={() => void submitOrder(false)}>Confirm Order</button><button className="secondary-button" disabled={busy || !selectedPatientId} onClick={() => void submitOrder(true)}>Confirm &amp; Pay Now</button></div>}
                {!selectedPatientId && <p style={{ fontSize: '12px', color: '#b45309', marginTop: '8px' }}>Select a patient in Step 1 before confirming the order.</p>}
              </> : <EmptyState title="Cart is empty" detail="Click + Add next to any medicine on the left." icon={HeartPulse} />}
              {confirmedOrder && <div style={{ marginTop: '16px', padding: '14px', borderRadius: '12px', background: '#f0fdf4', border: '1px solid #86efac' }}>
                <b>Order Confirmed: {confirmedOrder.order_number}</b> (Invoice: {confirmedOrder.invoice_number})
                <p style={{ margin: '6px 0' }}>Final Amount: <b>{formatInrFromPaise(confirmedOrder.total_amount_paise)}</b> · Status: <b>{confirmedOrder.payment_status}</b></p>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', alignItems: 'flex-start', marginTop: '8px' }}>
                  {canDispense && confirmedOrder.payment_status !== 'paid' && <button className="primary-button" disabled={busy} onClick={() => void openRazorpayCheckout(confirmedOrder.order_number)}>Pay Now (Razorpay)</button>}
                  {canDispense && confirmedOrder.payment_status !== 'paid' && <button className="primary-button" type="button" disabled={busy} style={{ background: '#16a34a', borderColor: '#15803d', color: '#ffffff' }} onClick={() => void completeManualPayment(confirmedOrder.order_number)}><Check />Payment Completed</button>}
                  {confirmedOrder.payment_status === 'paid' && <button className="primary-button" type="button" onClick={() => { setReceiptOrder(confirmedOrder); setInvoiceOrder(confirmedOrder) }}>View / Print Receipt</button>}
                </div>
              </div>}
              {receiptOrder && <div style={{ marginTop: '14px', padding: '16px', borderRadius: '12px', background: '#ffffff', border: '2px solid #16a34a' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <div>
                    <div className="eyebrow" style={{ color: '#15803d' }}>PAYMENT RECEIPT · {receiptOrder.invoice_number}</div>
                    <h3 style={{ margin: '2px 0 0' }}>Order {receiptOrder.order_number}</h3>
                  </div>
                  <span className="status-pill status-completed">PAID</span>
                </div>
                <p style={{ margin: '8px 0', fontSize: '13px', color: 'var(--muted)' }}>Patient: <b>{receiptOrder.patient_name_snapshot || receiptOrder.patient_id}</b> (<code>{receiptOrder.patient_id}</code>) · Date: {dateLabel(receiptOrder.updated_at || receiptOrder.created_at)}{receiptOrder.razorpay_payment_id ? <> · Ref: <code>{receiptOrder.razorpay_payment_id}</code></> : null}</p>
                <div className="table-wrap" style={{ margin: '10px 0' }}><table><thead><tr><th>Tablet / Medicine</th><th>Qty</th><th>Price</th><th>Total</th></tr></thead><tbody>{asList<any>(receiptOrder.items).map((it: any, idx: number) => <tr key={idx}><td><b>{it.medicine_name_snapshot}</b> {it.strength_snapshot ? `(${it.strength_snapshot})` : ''}</td><td>{it.quantity}</td><td>{formatInrFromPaise(it.unit_price_paise)}</td><td><b>{formatInrFromPaise(it.line_total_paise)}</b></td></tr>)}</tbody></table></div>
                <div className="breakdown-row"><span>Subtotal</span><b>{formatInrFromPaise(receiptOrder.subtotal_paise)}</b></div>
                <div className="breakdown-row"><span>Tax</span><b>{formatInrFromPaise(receiptOrder.tax_paise)}</b></div>
                <div className="breakdown-row"><span>Discount</span><b>-{formatInrFromPaise(receiptOrder.discount_paise)}</b></div>
                <div className="breakdown-row" style={{ fontSize: '16px', color: '#15803d' }}><span>Total Paid</span><b>{formatInrFromPaise(receiptOrder.total_amount_paise)}</b></div>
                <div style={{ display: 'flex', gap: '8px', marginTop: '12px', flexWrap: 'wrap' }}>
                  <button className="primary-button" type="button" style={{ background: '#16a34a', borderColor: '#15803d', color: '#ffffff' }} onClick={() => window.print()}>Print / Save Receipt</button>
                  <button className="secondary-button" type="button" onClick={() => setInvoiceOrder(receiptOrder)}>Open Full Receipt</button>
                </div>
              </div>}
              {pendingPaymentInfo && <div style={{ marginTop: '14px', padding: '14px', borderRadius: '12px', background: '#eff6ff', border: '1px solid #93c5fd' }}>
                <b>Payment Pending Verification · {pendingPaymentInfo.order_number}</b>
                <p style={{ margin: '6px 0', fontSize: '13px' }}>{pendingPaymentInfo.message}</p>
                <p style={{ margin: '4px 0', fontSize: '12px', color: '#1e3a8a' }}>Payable: <b>{formatInrFromPaise(pendingPaymentInfo.amount_paise)}</b> · Patient ID: <code>{pendingPaymentInfo.patient_id}</code> · Ref: <code>{pendingPaymentInfo.payment_reference}</code></p>
                <div style={{ display: 'flex', gap: '8px', marginTop: '10px', flexWrap: 'wrap' }}>
                  <a className="secondary-button" href={pendingPaymentInfo.payment_url} target="_blank" rel="noopener noreferrer">Open Razorpay Page</a>
                  <button className="primary-button" type="button" disabled={busy} onClick={() => void checkPaymentStatus(pendingPaymentInfo.order_number)}>Return to ReadmitAI &amp; Check Status</button>
                </div>
                <div style={{ display: 'flex', gap: '8px', marginTop: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
                  <input style={{ flex: '1 1 200px' }} placeholder="Enter Razorpay Payment ID (e.g. pay_UCNLgH0LIpluOp)" value={manualPaymentId} onChange={e => setManualPaymentId(e.target.value)} />
                  <button className="secondary-button" type="button" disabled={busy} onClick={() => void verifyByPaymentId(pendingPaymentInfo.order_number)}>Verify Payment &amp; Generate Receipt</button>
                </div>
              </div>}
            </section>
          </div>
        </div>}

        {tab === 'dashboard' && <div className="report-grid">
          <div className="clinic-bento-grid">
            <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">ORDERS</span></div><h3>{number(reportsData?.total_orders)} Total</h3><p>Today&apos;s sales: {formatInrFromPaise(reportsData?.today_sales_paise)}</p></div>
            <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">CAPTURED</span></div><h3>{formatInrFromPaise(reportsData?.total_paid_paise)}</h3><p>Weekly: {formatInrFromPaise(reportsData?.weekly_sales_paise)}</p></div>
            <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">PENDING</span></div><h3>{formatInrFromPaise(reportsData?.pending_payments_paise)}</h3><p>{number(reportsData?.failed_payments_count)} failed · Refunded {formatInrFromPaise(reportsData?.total_refunded_paise)}</p></div>
            <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">CATALOGUE</span></div><h3>{number(reportsData?.total_medicines)} Meds</h3><p>{number(reportsData?.low_stock_medicines)} low-stock alerts</p></div>
          </div>
          <div className="overview-grid">
            <section className="surface-card call-card"><div className="section-heading"><div><h3>Top dispensed medicines</h3></div></div><div className="outcome-bars">{asList<any>(reportsData?.top_medicines).map((m: any) => <OutcomeBar key={m.medicine_name} label={m.medicine_name} value={m.quantity_dispensed} tint="blue" />)}</div></section>
            <section className="surface-card actions-card"><div className="section-heading"><div><h3>Activity by pharmacist</h3></div></div><div className="outcome-bars">{asList<any>(reportsData?.activity_by_pharmacist).map((p: any) => <OutcomeBar key={p.pharmacist} label={p.pharmacist} value={p.order_count} tint="green" />)}</div></section>
          </div>
        </div>}

        {tab === 'catalogue' && <section className="surface-card full-card">
          <div className="list-toolbar">
            <div><h2>Medicine catalogue <span className="count-badge">{meds.length}</span></h2><p>Active and inactive medicines stored in MongoDB (<code>medication_catalog</code>).</p></div>
            <div className="filter-controls"><label className="search-box"><Search /><input placeholder="Search medicines…" value={medSearch} onChange={e => setMedSearch(e.target.value)} /></label><select className="filter-select" value={medFormFilter} onChange={e => setMedFormFilter(e.target.value)}><option value="">All forms</option>{['tablet', 'capsule', 'syrup', 'injection', 'inhaler', 'drops', 'ointment', 'other'].map(f => <option key={f} value={f}>{f}</option>)}</select></div>
          </div>
          <div className="table-wrap"><table><thead><tr><th>Medicine</th><th>Strength / Form</th><th>Price (INR)</th><th>Tax</th><th>Rx</th><th>Stock</th><th>Status</th>{canDispense && <th>Actions</th>}</tr></thead><tbody>{meds.map((m: any) => <tr key={m.medicine_id}><td><b>{m.medicine_name}</b><div><small>{m.generic_name} · {m.medicine_id}</small></div></td><td>{m.strength} · {m.dosage_form}</td><td>₹{Number(m.unit_price_inr).toFixed(2)}</td><td>{m.tax_rate}%</td><td>{m.requires_prescription ? 'Yes' : 'No'}</td><td>{m.available_stock} ({m.stock_status})</td><td><span className={`status-pill ${m.is_active ? 'status-completed' : 'status-cancelled'}`}>{m.is_active ? 'Active' : 'Inactive'}</span></td>{canDispense && <td><div className="admin-row-actions"><button className="small-action" onClick={() => setAdjustStockMed(m)}>Stock</button><button className="small-action" onClick={async () => { try { await api(`/api/pharmacy/medicines/${encodeURIComponent(m.medicine_id)}`, { method: 'PATCH', body: JSON.stringify({ is_active: !m.is_active }) }); setRefresh(r => r + 1); onToast('Medicine status updated.') } catch (e) { onToast(e instanceof Error ? e.message : 'Update failed.') } }}>{m.is_active ? 'Deactivate' : 'Activate'}</button></div></td>}</tr>)}</tbody></table></div>
        </section>}


        {tab === 'orders' && <section className="surface-card full-card">
          <div className="section-heading"><div><h2>Pharmacy orders &amp; invoices <span className="count-badge">{orders.length}</span></h2><p>Historical orders preserve immutable medicine name &amp; price snapshots.</p></div></div>
          <div className="table-wrap" style={{ marginTop: '12px' }}><table><thead><tr><th>Order #</th><th>Patient</th><th>Date</th><th>Total</th><th>Payment</th><th>Dispensing</th><th>Actions</th></tr></thead><tbody>{orders.map((ord: any) => <tr key={ord.order_number}><td><code>{ord.order_number}</code><div><small>{ord.invoice_number}</small></div></td><td><Link className="patient-link" href={`/patients/${encodeURIComponent(ord.patient_id)}`}>{ord.patient_name_snapshot || ord.patient_id}</Link></td><td>{dateLabel(ord.created_at)}</td><td><b>{formatInrFromPaise(ord.total_amount_paise)}</b></td><td><span className={`status-pill status-${ord.payment_status === 'paid' ? 'completed' : ord.payment_status === 'failed' ? 'high' : 'pending'}`}>{ord.payment_status}</span></td><td>{ord.dispensing_status}</td><td><div className="admin-row-actions"><button className="small-action" onClick={() => setInvoiceOrder(ord)}>{ord.payment_status === 'paid' ? 'Receipt' : 'Invoice'}</button>{canDispense && ord.payment_status === 'pending' && ord.order_status !== 'cancelled' && <button className="small-action" disabled={busy} onClick={() => void openRazorpayCheckout(ord.order_number)}>Pay</button>}{canDispense && ord.payment_status === 'pending' && ord.order_status !== 'cancelled' && <button className="small-action" style={{ background: '#16a34a', color: '#ffffff', borderColor: '#15803d' }} disabled={busy} onClick={() => void completeManualPayment(ord.order_number)}>Payment Completed</button>}{canDispense && ord.payment_status !== 'paid' && ord.order_status !== 'cancelled' && <button className="small-action" onClick={async () => { try { await api(`/api/pharmacy/orders/${encodeURIComponent(ord.order_number)}/cancel`, { method: 'PATCH' }); setRefresh(r => r + 1); onToast('Order cancelled.') } catch (e) { onToast(e instanceof Error ? e.message : 'Cancel failed.') } }}>Cancel</button>}</div></td></tr>)}</tbody></table></div>
        </section>}

        {showAddMed && <div className="modal-backdrop" onClick={() => setShowAddMed(false)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">MEDICINE CATALOGUE</div><h2>Add new medicine</h2></div><button className="icon-button" aria-label="Close" onClick={() => setShowAddMed(false)}><X /></button></div><form className="stack-form" onSubmit={async e => { e.preventDefault(); setBusy(true); const f = new FormData(e.currentTarget); try { await api('/api/pharmacy/medicines', { method: 'POST', body: JSON.stringify({ medicine_name: f.get('medicine_name'), generic_name: f.get('generic_name'), strength: f.get('strength'), dosage_form: f.get('dosage_form'), unit_price_inr: Number(f.get('unit_price_inr')), tax_rate: Number(f.get('tax_rate') || 0), requires_prescription: f.get('requires_prescription') === '1', initial_stock: Number(f.get('initial_stock') || 0), batch_number: String(f.get('batch_number') || '').trim() || null }) }); setShowAddMed(false); setRefresh(r => r + 1); onToast('Medicine added to catalogue.') } catch (err) { onToast(err instanceof Error ? err.message : 'Could not add medicine.') } finally { setBusy(false) } }}><div className="prediction-fields"><label>Medicine name<input name="medicine_name" required placeholder="e.g. Atorva 20" /></label><label>Generic name<input name="generic_name" required placeholder="e.g. Atorvastatin" /></label><label>Strength<input name="strength" required placeholder="e.g. 20mg" /></label><label>Dosage form<select name="dosage_form" defaultValue="tablet">{['tablet', 'capsule', 'syrup', 'injection', 'inhaler', 'drops', 'ointment', 'other'].map(df => <option key={df} value={df}>{df}</option>)}</select></label><label>Unit price (₹)<input name="unit_price_inr" type="number" step="0.01" min="0.01" required /></label><label>Tax rate (%)<input name="tax_rate" type="number" step="0.1" min="0" max="28" defaultValue="5" /></label><label>Initial stock<input name="initial_stock" type="number" min="0" defaultValue="50" /></label><label>Batch number<input name="batch_number" placeholder="BATCH-01" /></label></div><label>Prescription required<select name="requires_prescription" defaultValue="1"><option value="1">Yes (Rx required)</option><option value="0">No (OTC)</option></select></label><button className="primary-button" disabled={busy}><Plus />{busy ? 'Saving…' : 'Add medicine'}</button></form></section></div>}
        {adjustStockMed && <div className="modal-backdrop" onClick={() => setAdjustStockMed(null)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">INVENTORY</div><h2>Adjust stock · {adjustStockMed.medicine_name}</h2></div><button className="icon-button" aria-label="Close" onClick={() => setAdjustStockMed(null)}><X /></button></div><form className="stack-form" onSubmit={async e => { e.preventDefault(); setBusy(true); const f = new FormData(e.currentTarget); try { await api('/api/pharmacy/inventory/adjust', { method: 'POST', body: JSON.stringify({ medicine_id: adjustStockMed.medicine_id, batch_number: f.get('batch_number'), quantity_delta: Number(f.get('quantity_delta')), reason: f.get('reason') }) }); setAdjustStockMed(null); setRefresh(r => r + 1); onToast('Inventory updated.') } catch (err) { onToast(err instanceof Error ? err.message : 'Stock adjustment failed.') } finally { setBusy(false) } }}><label>Batch number<input name="batch_number" required defaultValue="BATCH-01" /></label><label>Quantity change (+/-)<input name="quantity_delta" type="number" required defaultValue="20" /></label><label>Reason<input name="reason" required defaultValue="Restock received" /></label><button className="primary-button" disabled={busy}><Check />Save stock movement</button></form></section></div>}
        {invoiceOrder && <div className="modal-backdrop" onClick={() => setInvoiceOrder(null)}><section className="edit-modal" onClick={e => e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">{invoiceOrder.payment_status === 'paid' ? 'OFFICIAL PAYMENT RECEIPT' : 'INVOICE'} · {invoiceOrder.invoice_number}</div><h2>Order {invoiceOrder.order_number}</h2></div><button className="icon-button" aria-label="Close" onClick={() => setInvoiceOrder(null)}><X /></button></div><p style={{ fontSize: '13px', color: 'var(--muted)' }}>Patient: <b>{invoiceOrder.patient_name_snapshot || invoiceOrder.patient_id}</b> (<code>{invoiceOrder.patient_id}</code>) · Status: <b>{String(invoiceOrder.payment_status).toUpperCase()}</b>{invoiceOrder.razorpay_payment_id ? <> · Razorpay ID: <code>{invoiceOrder.razorpay_payment_id}</code></> : null}</p><div className="table-wrap" style={{ margin: '12px 0' }}><table><thead><tr><th>Medicine</th><th>Qty</th><th>Price</th><th>Total</th></tr></thead><tbody>{asList<any>(invoiceOrder.items).map((it: any, idx: number) => <tr key={idx}><td><b>{it.medicine_name_snapshot}</b> ({it.strength_snapshot})</td><td>{it.quantity}</td><td>{formatInrFromPaise(it.unit_price_paise)}</td><td>{formatInrFromPaise(it.line_total_paise)}</td></tr>)}</tbody></table></div><div className="breakdown-row"><span>Subtotal</span><b>{formatInrFromPaise(invoiceOrder.subtotal_paise)}</b></div><div className="breakdown-row"><span>Tax</span><b>{formatInrFromPaise(invoiceOrder.tax_paise)}</b></div><div className="breakdown-row"><span>Discount</span><b>-{formatInrFromPaise(invoiceOrder.discount_paise)}</b></div><div className="breakdown-row"><span>{invoiceOrder.payment_status === 'paid' ? 'Total Paid' : 'Total Payable'}</span><b>{formatInrFromPaise(invoiceOrder.total_amount_paise)}</b></div><div style={{ display: 'flex', gap: '10px', marginTop: '14px' }}><button className="primary-button" onClick={() => window.print()}>Print / Save Receipt</button><button className="secondary-button" onClick={() => setInvoiceOrder(null)}>Close</button></div></section></div>}
      </>;
    }
