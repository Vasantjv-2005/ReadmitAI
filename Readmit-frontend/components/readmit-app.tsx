'use client'

import { useCallback, useEffect, useState } from 'react'
import useSWR, { mutate } from 'swr'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { Activity, AlertCircle, ArrowDownRight, ArrowRight, ArrowUpRight, Bell, CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, ClipboardList, FileChartColumn, Gauge, HeartPulse, LayoutDashboard, LogOut, Menu, MessageSquareText, PanelLeftClose, PanelLeftOpen, Plus, Search, ShieldCheck, Sparkles, Stethoscope, Users, X } from 'lucide-react'

type Role = 'admin' | 'clinician' | 'care_team'
type Staff = { id?: string; name?: string; full_name?: string; email?: string; email_normalized?: string; role: Role }
type Patient = { patient_id: string; patient_name?: string; disease_type?: string; rank?: number; discharge_date?: string; probability?: number; readmission_probability?: number; risk_probability?: number; risk_score?: number }
const modelTransitions: Record<string, string[]> = { draft: ['active', 'archived'], active: ['deprecated', 'archived'], deprecated: ['active', 'archived'], archived: [] }
const API = (process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')
const roleLabel: Record<Role, string> = { admin: 'Administrator', clinician: 'Clinician', care_team: 'Care team' }
const navItems: { label: string; href: string; icon: React.ElementType; roles: readonly Role[] }[] = [
  { label: 'Overview', href: '/', icon: LayoutDashboard, roles: ['admin','clinician','care_team'] },
  { label: 'Risk & explainability', href: '/predict', icon: Activity, roles: ['admin','clinician'] },
  { label: 'Patients', href: '/patients', icon: Users, roles: ['admin','clinician','care_team'] },
  { label: 'Repeat-Visit Intelligence', href: '/repeat-visits', icon: Activity, roles: ['admin','clinician'] },
  { label: 'Weekly call list', href: '/call-list', icon: ClipboardList, roles: ['admin','clinician','care_team'] },
  { label: 'Interventions & outcomes', href: '/interventions', icon: HeartPulse, roles: ['admin','clinician','care_team'] },
  { label: 'Monitoring & reports', href: '/monitoring', icon: FileChartColumn, roles: ['admin','clinician'] },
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
  if (['POST','PATCH','PUT','DELETE'].includes(method)) {
    const csrf = getCsrf()
    if (csrf) { try { headers.set('X-CSRF-Token', decodeURIComponent(csrf)) } catch { headers.set('X-CSRF-Token', csrf) } }
  }
  let response: Response
  try { response = await fetch(`${API}${path}`, { ...init, method, headers, credentials: 'include' }) }
  catch { throw new Error('The ReadmitAI service is unavailable. Check your connection and try again.') }
  if (response.status === 401) {
    if (path === '/api/auth/login') throw new Error('We couldn’t sign you in. Check your email and password.')
    if (typeof window !== 'undefined' && window.location.pathname !== '/login') window.dispatchEvent(new Event('readmit:session-expired'))
    throw new Error('Your session has expired. Please sign in again.')
  }
  if (response.status === 403) throw new Error('Your account does not have permission to perform this action.')
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new Error(typeof payload?.detail==='string'?payload.detail:typeof payload?.message==='string'?payload.message:`Request failed (${response.status}).`)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}
function number(value: unknown, digits = 0) { return typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString('en-US', { maximumFractionDigits: digits, minimumFractionDigits: digits }) : '—' }
function percent(value: unknown) { return typeof value === 'number' ? `${Math.round(value * (value <= 1 ? 100 : 1))}%` : '—' }
function asList<T>(data: unknown): T[] { if (Array.isArray(data)) return data as T[]; if (data && typeof data === 'object') { const o = data as Record<string, unknown>; for (const key of ['items','results','data','predictions','patients','interventions','logs','users','jobs','events','versions']) if (Array.isArray(o[key])) return o[key] as T[] }; return [] }
function pathTitle(path: string) { return navItems.find((item) => item.href === path)?.label || 'ReadmitAI' }
function dateLabel(value?: string) { if (!value) return '—'; const date = new Date(value); return Number.isNaN(+date) ? value : date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) }

export default function ReadmitApp() {
  const pathname = usePathname()
  const router = useRouter()
  const isLogin = pathname === '/login'
  const isRegister = pathname === '/register'
  const isAuthPage = isLogin || isRegister
  const { data: staff, isLoading: authLoading, error: authError } = useSWR<Staff>(isAuthPage ? null : '/api/auth/me', (url: string) => api<Staff>(url), { revalidateOnFocus: false, shouldRetryOnError: false })
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [mobileMenu, setMobileMenu] = useState(false)
  const [toast, setToast] = useState('')
  const [loginEmail, setLoginEmail] = useState('')
  const [loginPassword, setLoginPassword] = useState('')
  const [loginBusy, setLoginBusy] = useState(false)
  const [loginError, setLoginError] = useState('')
  const [regName, setRegName] = useState('')
  const [regEmail, setRegEmail] = useState('')
  const [regPassword, setRegPassword] = useState('')
  const [regRole, setRegRole] = useState<Role>('clinician')
  const [regBusy, setRegBusy] = useState(false)
  const [regError, setRegError] = useState('')

  useEffect(() => { if (!toast) return; const id = window.setTimeout(() => setToast(''), 3600); return () => window.clearTimeout(id) }, [toast])
  const role: Role = staff?.role === 'admin' || staff?.role === 'clinician' || staff?.role === 'care_team' ? staff.role : 'care_team'
  const apiError = authError instanceof Error ? authError.message : ''
  useEffect(() => { const handleSessionExpired=()=>router.replace('/login?reason=session'); window.addEventListener('readmit:session-expired',handleSessionExpired); return ()=>window.removeEventListener('readmit:session-expired',handleSessionExpired) },[router])
  useEffect(() => { if (!authLoading && !staff && !isAuthPage) router.replace('/login') }, [authLoading, staff, isAuthPage, router])
  useEffect(() => { if (staff && isAuthPage) router.replace('/') }, [staff, isAuthPage, router])

  async function submitLogin(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setLoginError('')
    if (!loginEmail.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(loginEmail)) { setLoginError('Enter a valid work email address.'); return }
    if (loginPassword.length < 1) { setLoginError('Enter your password.'); return }
    setLoginBusy(true)
    try { const data = await api<{ user?: Staff } | Staff>('/api/auth/login', { method: 'POST', body: JSON.stringify({ email: loginEmail.trim(), password: loginPassword }) }); const user = ('user' in data ? data.user : data) as Staff | undefined; const signedIn = user || await api<Staff>('/api/auth/me'); await mutate('/api/auth/me', signedIn, { revalidate: false }); setLoginPassword(''); router.replace('/') }
    catch (error) { setLoginError(error instanceof Error ? error.message : 'Unable to sign in. Check your details and try again.') }
    finally { setLoginBusy(false) }
  }
  async function submitRegister(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setRegError('')
    if (!regName.trim()) { setRegError('Enter your full name.'); return }
    if (!regEmail.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(regEmail)) { setRegError('Enter a valid work email address.'); return }
    if (regPassword.length < 8) { setRegError('Password must be at least 8 characters.'); return }
    setRegBusy(true)
    try { const data = await api<{ user?: Staff } | Staff>('/api/auth/register', { method: 'POST', body: JSON.stringify({ name: regName.trim(), email: regEmail.trim(), password: regPassword, role: regRole }) }); const user = ('user' in data ? data.user : data) as Staff | undefined; const signedIn = user || await api<Staff>('/api/auth/me'); await mutate('/api/auth/me', signedIn, { revalidate: false }); setRegPassword(''); router.replace('/') }
    catch (error) { setRegError(error instanceof Error ? error.message : 'Unable to create account. Check your details and try again.') }
    finally { setRegBusy(false) }
  }
  async function signOut() { try { await api('/api/auth/logout', { method: 'POST', body: JSON.stringify({}) }) } catch { /* Clear local view even if the session already ended. */ } await mutate('/api/auth/me', undefined, { revalidate: false }); router.replace('/login') }

  if (isLogin) return <LoginPage email={loginEmail} password={loginPassword} setEmail={setLoginEmail} setPassword={setLoginPassword} onSubmit={submitLogin} busy={loginBusy} error={loginError || (authError instanceof Error ? authError.message : '')} />
  if (isRegister) return <RegisterPage name={regName} email={regEmail} password={regPassword} role={regRole} setName={setRegName} setEmail={setRegEmail} setPassword={setRegPassword} setRole={setRegRole} onSubmit={submitRegister} busy={regBusy} error={regError} />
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
          <Link href="/" className="brand-lockup"><span className="brand-symbol"><img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" /></span><span className="brand-type">readmit<span>ai</span></span></Link>
        </div>
        <nav className={`helix-nav ${mobileMenu ? 'helix-nav-open' : ''}`} aria-label="Main navigation">
          {visibleItems.map(({ label, href }) => <Link key={href} href={href} aria-current={pathname === href ? 'page' : undefined} className={`helix-nav-link ${pathname === href ? 'helix-nav-active' : ''}`} onClick={() => setMobileMenu(false)}>{label}</Link>)}
        </nav>
        <div className="helix-actions">
          <span className="live-status"><i /> Connected</span>
          <span className="header-user"><span className="header-avatar">{(staff.name || staff.full_name || staffEmail).slice(0,1).toUpperCase()}</span><span><b>{staff.name || staff.full_name || staffEmail.split('@')[0]}</b><small>{roleLabel[role]}</small></span></span>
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
        <Link href="/login" className="brand-lockup"><span className="brand-symbol"><img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" /></span><span className="brand-type">readmit<span>ai</span></span></Link>
        <div className="helix-actions">
          <Link href="/login" className={mode==='login'?'primary-button helix-auth-nav-btn':'secondary-button helix-auth-nav-btn'}>Sign in</Link>
          <Link href="/register" className={mode==='register'?'primary-button helix-auth-nav-btn':'secondary-button helix-auth-nav-btn'}>Create account <ArrowRight /></Link>
        </div>
      </div>
    </header>
    <main className="helix-auth-main">
      <div className="helix-auth-grid">
        <section className="helix-auth-hero">
          <span className="helix-pill-badge"><Activity /> Better Follow-Up, Brighter Outcomes</span>
          <h1>Advanced Care<br/>for <span>Healthier</span><br/>Recovery</h1>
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
        <div className="helix-banner-brand"><span className="brand-symbol"><img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" /></span><div><b>Your Care<br/>Our Mission</b></div></div>
        <p>Synthetic-data prototype for care coordination workflows · Not for clinical use.</p>
        <Link href={mode==='login'?'/register':'/login'} className="helix-banner-btn">{mode==='login'?'Create an Account':'Sign in Instead'} <ArrowRight /></Link>
      </section>
    </main>
  </div>
}

function LoginPage({ email, password, setEmail, setPassword, onSubmit, busy, error }: { email: string; password: string; setEmail: (v:string)=>void; setPassword:(v:string)=>void; onSubmit:(e:React.FormEvent<HTMLFormElement>)=>void; busy:boolean; error:string }) {
  const expired = typeof window !== 'undefined' && new URLSearchParams(window.location.search).has('reason')
  return <HelixAuthShell mode="login">
    <div className="login-heading"><div className="login-welcome-icon"><Stethoscope /></div><div className="eyebrow">STAFF PORTAL</div><h2>Welcome back</h2><p>Sign in with your organization account to continue.</p></div>
    {expired && <div className="form-alert"><AlertCircle />Your session has expired. Please sign in again.</div>}
    {error && <div className="form-alert"><AlertCircle />{error}</div>}
    <form className="login-form" onSubmit={onSubmit} noValidate>
      <label htmlFor="email">Work email</label>
      <input id="email" type="email" autoComplete="username" placeholder="name@organization.org" value={email} onChange={(e)=>setEmail(e.target.value)} required/>
      <label htmlFor="password">Password</label>
      <input id="password" type="password" autoComplete="current-password" placeholder="Enter your password" value={password} onChange={(e)=>setPassword(e.target.value)} required/>
      <button className="primary-button login-submit" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}<ArrowRight /></button>
    </form>
    <div className="login-no-signup"><ShieldCheck /> New staff member? <Link href="/register" className="text-link">Create an account</Link></div>
  </HelixAuthShell>
}

function RegisterPage({ name, email, password, role, setName, setEmail, setPassword, setRole, onSubmit, busy, error }: { name: string; email: string; password: string; role: Role; setName: (v:string)=>void; setEmail: (v:string)=>void; setPassword:(v:string)=>void; setRole:(v:Role)=>void; onSubmit:(e:React.FormEvent<HTMLFormElement>)=>void; busy:boolean; error:string }) {
  return <HelixAuthShell mode="register">
    <div className="login-heading"><div className="login-welcome-icon"><Users /></div><div className="eyebrow">STAFF PORTAL</div><h2>Create account</h2><p>Register your workspace account to open the dashboard.</p></div>
    {error && <div className="form-alert"><AlertCircle />{error}</div>}
    <form className="login-form" onSubmit={onSubmit} noValidate>
      <label htmlFor="reg-name">Full name</label>
      <input id="reg-name" type="text" autoComplete="name" placeholder="Dr. Alex Rivera" value={name} onChange={(e)=>setName(e.target.value)} required/>
      <label htmlFor="reg-email">Work email</label>
      <input id="reg-email" type="email" autoComplete="email" placeholder="name@organization.org" value={email} onChange={(e)=>setEmail(e.target.value)} required/>
      <label htmlFor="reg-password">Password (min 8 chars)</label>
      <input id="reg-password" type="password" autoComplete="new-password" placeholder="Create a strong password" value={password} onChange={(e)=>setPassword(e.target.value)} minLength={8} required/>
      <label htmlFor="reg-role">Role</label>
      <select id="reg-role" value={role} onChange={(e)=>setRole(e.target.value as Role)}><option value="clinician">Clinician</option><option value="care_team">Care team</option><option value="admin">Administrator</option></select>
      <button className="primary-button login-submit" type="submit" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}<ArrowRight /></button>
    </form>
    <div className="login-no-signup"><ShieldCheck /> Already have an account? <Link href="/login" className="text-link">Sign in</Link></div>
  </HelixAuthShell>
}

function PageContent({ path, role, staff, onToast, apiError }: { path:string; role:Role; staff:Staff; onToast:(v:string)=>void; apiError:string }) {
  if (path === '/predict') return <PredictionPage onToast={onToast}/>
  if (path === '/patients') return <PatientsPage role={role} onToast={onToast}/>
  if (path === '/repeat-visits') return ['admin','clinician'].includes(role) ? <RepeatVisitAnalyticsPage/> : <AccessDenied/>
  if (path.startsWith('/patients/') && path.length > '/patients/'.length) return <Patient360Page patientId={decodeURIComponent(path.slice('/patients/'.length))} role={role} staff={staff} onToast={onToast}/>
  if (path === '/call-list') return <CallListPage role={role} onToast={onToast}/>
  if (path === '/interventions') return <InterventionsPage role={role} onToast={onToast}/>
  if (path === '/monitoring') return <MonitoringPage role={role} onToast={onToast}/>
  if (path === '/admin') return <AdminPage onToast={onToast}/>
  return <OverviewPage role={role} staff={staff} apiError={apiError}/>
}

function PageHeading({ eyebrow, title, description, action }: { eyebrow:string; title:string; description:string; action?:React.ReactNode }) { return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action && <div className="heading-action">{action}</div>}</div> }
function MetricCard({ label, value, detail, icon:Icon, tint='teal', trend }: { label:string; value:string; detail:string; icon:React.ElementType; tint?:string; trend?:string }) { return <article className="metric-card"><div className="metric-top"><span>{label}</span><span className={`metric-icon ${tint}`}><Icon /></span></div><div className="metric-value tabular">{value}</div><div className="metric-bottom"><span>{detail}</span>{trend && <span className="metric-trend"><ArrowUpRight />{trend}</span>}</div></article> }
function EmptyState({ title, detail, icon:Icon=ClipboardList }: { title:string; detail:string; icon?:React.ElementType }) { return <div className="empty-state"><span className="empty-icon"><Icon /></span><b>{title}</b><p>{detail}</p></div> }
function ErrorBanner({ error, retry }: { error:string; retry?:()=>void }) { if (!error) return null; return <div className="error-banner" role="alert"><AlertCircle /><span>{error}</span>{retry && <button onClick={retry}>Try again</button>}</div> }
function useApiData<T>(path:string, refreshKey=0, enabled=true) { const key = enabled ? [path, refreshKey] as const : null; const {data,error,isLoading,mutate:revalidate}=useSWR<T>(key,([url])=>api<T>(url),{revalidateOnFocus:false,shouldRetryOnError:false}); const reload=useCallback(()=>{void revalidate()},[revalidate]); return {data:data??null,loading:isLoading,error:error instanceof Error?error.message:'',reload} }

function OverviewPage({ role, staff, apiError }: { role:Role; staff:Staff; apiError:string }) {
  const {data:callData,loading:callLoading,error:callError}=useApiData<unknown>('/api/prioritization/weekly-call-list')
  const {data:monitorData,loading:monitorLoading,error:monitorError}=useApiData<Record<string,unknown>>(role==='care_team'?'/api/interventions/outcomes/summary':'/api/monitoring/summary')
  const {data:outcomeData,loading:outcomeLoading,error:outcomeError}=useApiData<Record<string,any>>('/api/interventions/outcomes/summary')
  const {data:visitSummary,loading:visitSummaryLoading}=useApiData<Record<string,any>>('/api/visits/summary')
  const [rviStart,setRviStart]=useState('')
  const [rviEnd,setRviEnd]=useState('')
  const [rviCond,setRviCond]=useState('')
  const [rviMinVisits,setRviMinVisits]=useState('1')
  const [rviWindow,setRviWindow]=useState('30')
  const [rviIntStatus,setRviIntStatus]=useState('')
  const rviQs=new URLSearchParams({min_visits:rviMinVisits||'1',readmission_window_days:rviWindow||'30',limit:'10'})
  if(rviStart)rviQs.set('start_date',rviStart)
  if(rviEnd)rviQs.set('end_date',rviEnd)
  if(rviCond.trim())rviQs.set('condition',rviCond.trim())
  if(rviIntStatus)rviQs.set('intervention_status',rviIntStatus)
  const {data:rviOverview,loading:rviLoading}=useApiData<Record<string,any>>(`/api/analytics/repeat-visit-overview?${rviQs.toString()}`,0,role!=='care_team')
  const callCount=asList(callData).length
  const name=staff.name||staff.full_name||(staff.email||staff.email_normalized||'User').split('@')[0]
  const outcomeByStatus=(outcomeData?.by_status as Record<string,number>|undefined)||{}
  const callRows=asList<Patient>(callData).slice(0,5)
  const quickLinks=navItems.filter((item)=>item.href!=='/'&&item.roles.includes(role)).slice(0,4)
  const greeting = `Good ${new Date().getHours()<12?'morning':new Date().getHours()<17?'afternoon':'evening'}, ${name.split(' ')[0]}`
  return <>
    <ErrorBanner error={apiError}/>
    <section className="clinic-hero">
      <div className="clinic-hero-left">
        <span className="helix-pill-badge"><Activity /> Care Intelligence · {greeting}</span>
        <h1>ReadmitAI<br/><span>Precision</span><br/>Follow-Up</h1>
        <p>Live 30-day readmission risk estimates, prioritized weekly follow-ups, and care team interventions in one unified workspace.</p>
        <div className="helix-hero-cta">
          <Link className="primary-button" href="/call-list">Explore Weekly List <ArrowRight /></Link>
          <Link className="secondary-button" href={role==='care_team'?'/interventions':'/predict'}>{role==='care_team'?'View Interventions':'Generate Risk Estimate'}</Link>
        </div>
        <div className="clinic-hero-metrics">
          <div>
            <strong>{callLoading?'—':String(callCount)}</strong>
            <span>Priority Follow-ups</span>
          </div>
          <div>
            <strong>{monitorLoading?'—':percent((monitorData?.score_summary as Record<string,unknown>|undefined)?.mean_probability??monitorData?.mean_score)}</strong>
            <span>Mean Risk</span>
          </div>
          <div>
            <strong>{monitorLoading?'—':number(monitorData?.total_predictions??monitorData?.prediction_count)}</strong>
            <span>Predictions</span>
          </div>
        </div>
      </div>
      <div className="clinic-hero-right">
        <div className="clinic-hero-img-wrap">
          <img className="clinic-hero-img" src="/images/hero-clinician.jpg" alt="ReadmitAI clinical specialist" />
        </div>
        <div className="clinic-float-pills">
          <div className="clinic-glass-pill"><HeartPulse /><span>{monitorLoading?'—':percent((monitorData?.score_summary as Record<string,unknown>|undefined)?.mean_probability??monitorData?.mean_score)} Mean 30-Day Risk</span></div>
          <div className="clinic-glass-pill"><Users /><span>{callLoading?'—':String(callCount)} Weekly Priority Queue</span></div>
          <div className="clinic-glass-pill"><ShieldCheck /><span>{outcomeLoading?'—':number(outcomeByStatus.completed)} Interventions Completed</span></div>
        </div>
      </div>
    </section>

    <div className="clinic-bento-grid">
      <Link href="/call-list" className="clinic-num-card">
        <div className="clinic-num-top">
          <span className="clinic-num-index">01</span>
          <span className="clinic-arrow-circle"><ArrowRight /></span>
        </div>
        <h3>{callLoading?'—':String(callCount)} Priority</h3>
        <p>{callError?'Call list unavailable':'Ranked patients on this week’s follow-up list.'}</p>
        <div className="clinic-card-foot"><ClipboardList /><span>Weekly Call List</span></div>
      </Link>
      <Link href={role==='care_team'?'/interventions':'/monitoring'} className="clinic-num-card clinic-blue-tile">
        <div className="clinic-num-top">
          <span className="clinic-num-index">02</span>
          <span className="clinic-arrow-circle"><ArrowRight /></span>
        </div>
        <h3>{role==='care_team'?(outcomeLoading?'—':number(outcomeByStatus.in_progress)):(monitorLoading?'—':number(monitorData?.total_predictions??monitorData?.prediction_count))} {role==='care_team'?'In Progress':'Monitored'}</h3>
        <p>{role==='care_team'?'Active care coordination tasks.':'Predictions tracked across the selected window.'}</p>
        <div className="clinic-card-foot"><Activity /><span>{role==='care_team'?'Care Coordination':'Model Monitoring'}</span></div>
      </Link>
      <Link href={role==='care_team'?'/call-list':'/predict'} className="clinic-num-card">
        <div className="clinic-num-top">
          <span className="clinic-num-index">03</span>
          <span className="clinic-arrow-circle"><ArrowRight /></span>
        </div>
        <h3>{monitorLoading?'—':percent((monitorData?.score_summary as Record<string,unknown>|undefined)?.mean_probability??monitorData?.mean_score)} Mean Risk</h3>
        <p>Average 30-day model probability estimate.</p>
        <div className="clinic-card-foot"><Gauge /><span>Risk &amp; Explainability</span></div>
      </Link>
      <Link href="/interventions" className="clinic-num-card">
        <div className="clinic-num-top">
          <span className="clinic-num-index">04</span>
          <span className="clinic-arrow-circle"><ArrowRight /></span>
        </div>
        <h3>{outcomeLoading?'—':number(outcomeByStatus.completed)} Completed</h3>
        <p>{outcomeError?'Outcome data unavailable':`${number(outcomeByStatus.in_progress)} currently in progress.`}</p>
        <div className="clinic-card-foot"><Check /><span>Interventions &amp; Outcomes</span></div>
      </Link>
    </div>

    <div className="overview-grid"><section className="surface-card call-card"><div className="section-heading"><div><div className="eyebrow">THIS WEEK</div><h2>Priority follow-ups</h2><p>Ranked by model-estimated 30-day readmission risk.</p></div><Link href="/call-list" className="text-link">View call list <ArrowRight /></Link></div>{callRows.length? <div className="table-wrap"><table><thead><tr><th>Rank</th><th>Patient reference</th><th>Discharged</th><th>Estimated risk</th></tr></thead><tbody>{callRows.map((row,i)=>{const score=row.probability??row.readmission_probability??row.risk_probability??row.risk_score;return <tr key={row.patient_id||i}><td><span className="rank-pill">{row.rank??i+1}</span></td><td><Link className="patient-link" href={`/patients/${encodeURIComponent(row.patient_id)}`}>{row.patient_name||row.patient_id}</Link></td><td>{dateLabel(row.discharge_date)}</td><td><RiskMeter value={score}/></td></tr>})}</tbody></table></div>:<EmptyState title={callLoading?'Loading priority list…':'No call list available yet'} detail={callError?'The weekly list could not be loaded from the service.':'When the service returns prioritized records, they will appear here.'}/>}</section>
    <section className="surface-card actions-card"><div className="section-heading"><div><div className="eyebrow">CARE COORDINATION</div><h2>Intervention outcomes</h2><p>Live follow-up breakdown</p></div><Link href="/interventions" className="text-link">Explore <ArrowRight /></Link></div><div className="outcome-bars"><OutcomeBar label="Completed" value={outcomeByStatus.completed} tint="green"/><OutcomeBar label="In progress" value={outcomeByStatus.in_progress} tint="blue"/><OutcomeBar label="Pending" value={outcomeByStatus.pending} tint="amber"/></div><div className="quick-links" style={{marginTop:'18px'}}>{quickLinks.slice(0,3).map(({label,href,icon:Icon})=><Link href={href} key={href} className="quick-link"><span className="quick-icon"><Icon /></span><span><b>{label}</b><small>{href==='/predict'?'Estimate risk and review contributing factors':href==='/call-list'?'Review prioritized follow-ups':'Review your team’s latest activity'}</small></span><ArrowRight /></Link>)}</div></section></div>

    <section className="surface-card full-card" style={{marginTop:'18px'}}>
      <div className="section-heading">
        <div>
          <div className="eyebrow">HOSPITAL VISIT &amp; READMISSION TRACKING</div>
          <h2>Patient visits overview</h2>
          <p>Tracks unique patients, total hospital visits, returning vs. new patients, and 30-day readmissions from MongoDB (<code>patient_visits</code>).</p>
        </div>
        <Link href="/patients" className="text-link">Open directory <ArrowRight /></Link>
      </div>
      <div className="clinic-bento-grid" style={{marginTop:'14px',marginBottom:0}}>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index">PATIENTS</span></div>
          <h3>{visitSummaryLoading?'—':number(visitSummary?.total_unique_patients)} Unique</h3>
          <p>Distinct synthetic patients in <code>patient_records</code>.</p>
        </div>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index">VISITS</span></div>
          <h3>{visitSummaryLoading?'—':number(visitSummary?.total_hospital_visits)} Total</h3>
          <p>{visitSummaryLoading?'—':`${number(visitSummary?.subsequent_visits)} subsequent visits recorded.`}</p>
        </div>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index">COHORT</span></div>
          <h3>{visitSummaryLoading?'—':number(visitSummary?.returning_patients)} Returning</h3>
          <p>{visitSummaryLoading?'—':`${number(visitSummary?.new_patients)} new single-visit patients.`}</p>
        </div>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index">30-DAY</span></div>
          <h3>{visitSummaryLoading?'—':number(visitSummary?.readmissions_30d)} Readmissions</h3>
          <p>Admissions within 30 days of a prior recorded discharge.</p>
        </div>
      </div>
    </section>

    {role!=='care_team'&&<section className="surface-card full-card" style={{marginTop:'18px'}}>
      <div className="section-heading">
        <div>
          <div className="eyebrow">LONGITUDINAL PATTERN ANALYTICS</div>
          <h2>Repeat-Visit Intelligence Overview</h2>
          <p>Filtered cohort metrics from MongoDB (<code>patient_visits</code>, <code>interventions</code>, <code>prediction_results</code>). Predictions are excluded from actual readmission counts.</p>
        </div>
        <Link href="/repeat-visits" className="text-link">Full analytics <ArrowRight /></Link>
      </div>
      <div className="filter-controls" style={{marginTop:'12px',flexWrap:'wrap'}}>
        <input aria-label="Start date" type="date" className="filter-select" value={rviStart} onChange={e=>setRviStart(e.target.value)}/>
        <input aria-label="End date" type="date" className="filter-select" value={rviEnd} onChange={e=>setRviEnd(e.target.value)}/>
        <input aria-label="Condition filter" placeholder="Filter condition…" className="filter-select" value={rviCond} onChange={e=>setRviCond(e.target.value)}/>
        <select aria-label="Minimum visits" className="filter-select" value={rviMinVisits} onChange={e=>setRviMinVisits(e.target.value)}>
          <option value="1">1+ visits</option><option value="2">2+ visits (repeat)</option><option value="3">3+ visits</option>
        </select>
        <select aria-label="Readmission window" className="filter-select" value={rviWindow} onChange={e=>setRviWindow(e.target.value)}>
          <option value="30">30-day window</option><option value="14">14-day window</option><option value="7">7-day window</option>
        </select>
        <select aria-label="Intervention status" className="filter-select" value={rviIntStatus} onChange={e=>setRviIntStatus(e.target.value)}>
          <option value="">All intervention statuses</option><option value="pending">Pending</option><option value="in_progress">In progress</option><option value="completed">Completed</option><option value="unreachable">Unreachable</option>
        </select>
      </div>
      <div className="clinic-bento-grid" style={{marginTop:'14px',marginBottom:0}}>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index">REPEAT</span></div>
          <h3>{rviLoading?'—':number(rviOverview?.patients_with_multiple_visits)} Patients</h3>
          <p>Patients with 2+ recorded visits ({rviLoading?'—':number(rviOverview?.total_subsequent_visits)} subsequent visits).</p>
        </div>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index">{rviWindow}-DAY</span></div>
          <h3>{rviLoading?'—':number(rviOverview?.confirmed_qualifying_readmissions)} Readmissions</h3>
          <p>Confirmed qualifying inpatient readmissions ({rviLoading?'—':number(rviOverview?.undetermined_encounters)} undetermined).</p>
        </div>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index">GAPS</span></div>
          <h3>{rviLoading?'—':number(rviOverview?.patients_with_pending_intervention_gaps)} Patients</h3>
          <p>Outstanding interventions pending before a subsequent visit.</p>
        </div>
        <div className="clinic-num-card">
          <div className="clinic-num-top"><span className="clinic-num-index">CONDITIONS</span></div>
          <h3>{rviLoading?'—':(asList<any>(rviOverview?.repeated_conditions)[0]?.condition||'None')}</h3>
          <p>{asList<any>(rviOverview?.repeated_conditions)[0]?`${asList<any>(rviOverview?.repeated_conditions)[0].visit_count} recurring visits`:'No repeated recorded conditions in filter'}</p>
        </div>
      </div>
    </section>}

    <section className="helix-footer-banner">
      <div className="helix-banner-brand"><span className="brand-symbol"><img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" /></span><div><b>Your Care<br/>Our Mission</b></div></div>
      <p>Take the next step toward proactive follow-up. Review this week’s prioritized synthetic records or run a new risk estimate.</p>
      <Link href={role==='care_team'?'/call-list':'/predict'} className="helix-banner-btn">{role==='care_team'?'Open Call List':'Generate Risk Estimate'} <ArrowRight /></Link>
    </section>
  </>
}
function RiskMeter({ value }: {value:unknown}) {const pct=typeof value==='number'?Math.round(value*(value<=1?100:1)):null; const tone=pct===null?'':pct>=50?'risk-high':pct>=25?'risk-moderate':'risk-low';return <div className="risk-meter"><div className="risk-track"><span className={tone} style={{width:`${Math.max(pct||0,3)}%`}}/></div><b className={`tabular ${tone}`}>{pct===null?'—':`${pct}%`}</b></div>}
function OutcomeBar({label,value,tint}:{label:string;value:unknown;tint:string}) {return <div className="outcome-row"><span>{label}</span><div className="outcome-track"><i className={tint} style={{width:typeof value==='number'?`${Math.min(value,100)}%`:'0%'}}/></div><b className="tabular">{number(value)}</b></div>}

function PatientsPage({role,onToast}:{role:Role;onToast:(v:string)=>void}) {
 const [search,setSearch]=useState('');
 const [riskTier,setRiskTier]=useState('');
 const [refresh,setRefresh]=useState(0);
 const [showCreate,setShowCreate]=useState(false);
 const [editing,setEditing]=useState<any>(null);
 const [busy,setBusy]=useState(false);
 const qs=new URLSearchParams({limit:'50'});
 if(search.trim())qs.set('search',search.trim());
 if(riskTier)qs.set('risk_tier',riskTier);
 const {data,loading,error,reload}=useApiData<unknown>(`/api/patients?${qs.toString()}`,refresh);
 const rows=asList<any>(data);
 const canManage=role==='admin'||role==='clinician';

 async function createPatient(e:React.FormEvent<HTMLFormElement>){
  e.preventDefault();setBusy(true);
  const f=new FormData(e.currentTarget);
  try{
   await api('/api/patients',{method:'POST',body:JSON.stringify({
    patient_name:String(f.get('patient_name')||'').trim(),
    disease_type:String(f.get('disease_type')||'').trim()||null,
    status:f.get('status')||'discharged',
    discharge_date:f.get('discharge_date'),
    age:Number(f.get('age')),
    sex:f.get('sex'),
    payer:f.get('payer'),
    prior_admissions_12m:Number(f.get('prior_admissions_12m')||0),
    ed_visits_12m:Number(f.get('ed_visits_12m')||0),
    chronic_condition_count:Number(f.get('chronic_condition_count')||0),
    length_of_stay_days:Number(f.get('length_of_stay_days')||1),
    medication_count:Number(f.get('medication_count')||0),
    discharge_disposition:f.get('discharge_disposition')||'home',
    follow_up_scheduled:Number(f.get('follow_up_scheduled')||0),
   })});
   setShowCreate(false);setRefresh(refresh+1);onToast('Patient record created in MongoDB.');
  }catch(err){onToast(err instanceof Error?err.message:'Could not create patient.');}
  finally{setBusy(false);}
 }

 async function updatePatient(e:React.FormEvent<HTMLFormElement>){
  e.preventDefault();if(!editing)return;setBusy(true);
  const f=new FormData(e.currentTarget);
  try{
   await api(`/api/patients/${encodeURIComponent(editing.patient_id)}`,{method:'PATCH',body:JSON.stringify({
    patient_name:String(f.get('patient_name')||'').trim(),
    disease_type:String(f.get('disease_type')||'').trim()||null,
    status:f.get('status'),
   })});
   setEditing(null);setRefresh(refresh+1);onToast('Patient name & details updated.');
  }catch(err){onToast(err instanceof Error?err.message:'Could not update patient.');}
  finally{setBusy(false);}
 }

 return <><PageHeading eyebrow="PATIENT DIRECTORY" title="Patients" description="Search by patient name or ID, filter by risk tier, and open any Patient 360° profile." action={<div className="heading-action">{canManage&&<button className="primary-button" onClick={()=>setShowCreate(true)}><Plus/>Create patient</button>}<button className="secondary-button" onClick={reload}><Activity/>Refresh</button></div>}/><div className="notice-callout"><ShieldCheck/><span>Directory data is synthetic and for workflow testing only. Do not enter real patient health information.</span></div><ErrorBanner error={error} retry={reload}/><section className="surface-card full-card"><div className="list-toolbar"><div><h2>Patient directory <span className="count-badge">{loading?'…':(data as any)?.total??rows.length}</span></h2><p>Showing {rows.length} matching records from MongoDB.</p></div><div className="filter-controls"><label className="search-box"><Search/><input aria-label="Search by name or patient ID" placeholder="Search name or ID" value={search} onChange={(e)=>setSearch(e.target.value)}/></label><select aria-label="Filter by risk tier" className="filter-select" value={riskTier} onChange={(e)=>setRiskTier(e.target.value)}><option value="">All risk tiers</option><option value="high">High (≥ 50%)</option><option value="moderate">Moderate (30–49%)</option><option value="normal">Normal (&lt; 30%)</option></select></div></div><div className="table-wrap"><table><thead><tr><th>Patient name</th><th>Patient ID</th><th>Visits / Customer</th><th>Status</th><th>Condition</th><th>Discharge date</th><th>Latest risk</th><th>Actions</th></tr></thead><tbody>{rows.map((row,index)=><tr key={`${row.patient_id}-${index}`}><td><Link className="patient-link" href={`/patients/${encodeURIComponent(row.patient_id)}`}>{row.patient_name||row.patient_id}</Link>{!row.patient_name&&<small className="table-sub">Name not set</small>}</td><td>{row.patient_id||'—'}</td><td><span className={`status-pill ${(row.visit_count||0)>=2?'status-completed':'status-pending'}`}>{(row.visit_count||0)>=2?`Returning · ${row.visit_count} visits`:(row.visit_count||0)===1?'New Customer · Visit #1':'New Customer'}</span></td><td><span className={`status-pill status-${row.status||'discharged'}`}>{String(row.status||'discharged').replaceAll('_',' ')}</span></td><td>{row.disease_type||'—'}</td><td>{dateLabel(row.discharge_date)}</td><td><RiskMeter value={row.latest_probability}/></td><td><div className="admin-row-actions"><Link className="small-action" href={`/patients/${encodeURIComponent(row.patient_id)}`}>360° Profile</Link>{canManage&&<button className="small-action" onClick={()=>setEditing(row)}>Edit</button>}</div></td></tr>)}</tbody></table>{loading&&<div className="table-loading"><div/><div/><div/></div>}{!loading&&!rows.length&&<EmptyState title={error?'Patient directory unavailable':search||riskTier?'No matching patients':'No patient records returned'} detail={error?'Try again when the service is available.':'Try adjusting your search or risk filter.'} icon={Users}/>}</div></section>
 {showCreate&&<div className="modal-backdrop" onClick={()=>setShowCreate(false)}><section className="edit-modal" onClick={e=>e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">NEW SYNTHETIC RECORD</div><h2>Create patient</h2></div><button className="icon-button" aria-label="Close" onClick={()=>setShowCreate(false)}><X/></button></div><form className="stack-form" onSubmit={createPatient}><label>Patient name<input name="patient_name" required minLength={2} maxLength={100} placeholder="e.g. Demo Patient Alpha"/></label><label>Condition / disease type<input name="disease_type" maxLength={100} placeholder="e.g. Cardiovascular / Heart Failure"/></label><div className="prediction-fields"><label>Age<input name="age" type="number" required min={0} max={120} defaultValue={55}/></label><label>Sex<select name="sex" required defaultValue="female"><option value="female">female</option><option value="male">male</option></select></label><label>Payer<select name="payer" required defaultValue="Medicare">{['Medicare','Medicaid','Private','Self-pay','Other'].map(p=><option key={p} value={p}>{p}</option>)}</select></label><label>Status<select name="status" defaultValue="discharged">{['discharged','active','follow_up','inactive'].map(s=><option key={s} value={s}>{s.replaceAll('_',' ')}</option>)}</select></label><label>Discharge date<input name="discharge_date" type="date" required defaultValue={new Date().toISOString().slice(0,10)}/></label><label>Length of stay (days)<input name="length_of_stay_days" type="number" min={1} max={365} defaultValue={3}/></label><label>Prior admissions (12m)<input name="prior_admissions_12m" type="number" min={0} defaultValue={1}/></label><label>ED visits (12m)<input name="ed_visits_12m" type="number" min={0} defaultValue={0}/></label><label>Chronic conditions<input name="chronic_condition_count" type="number" min={0} defaultValue={2}/></label><label>Medication count<input name="medication_count" type="number" min={0} defaultValue={5}/></label><label>Discharge disposition<select name="discharge_disposition" defaultValue="home">{['home','home_health','rehab','skilled_nursing','other'].map(d=><option key={d} value={d}>{d.replaceAll('_',' ')}</option>)}</select></label><label>Follow-up scheduled<select name="follow_up_scheduled" defaultValue="1"><option value="1">Yes</option><option value="0">No</option></select></label></div><button className="primary-button" disabled={busy}>{busy?'Saving…':'Create patient record'}</button></form></section></div>}
 {editing&&<div className="modal-backdrop" onClick={()=>setEditing(null)}><section className="edit-modal" onClick={e=>e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">UPDATE PATIENT</div><h2>{editing.patient_id}</h2></div><button className="icon-button" aria-label="Close" onClick={()=>setEditing(null)}><X/></button></div><form className="stack-form" onSubmit={updatePatient}><label>Patient name<input name="patient_name" required minLength={2} maxLength={100} defaultValue={editing.patient_name||''} placeholder="Enter patient name"/></label><label>Condition / disease type<input name="disease_type" maxLength={100} defaultValue={editing.disease_type||''}/></label><label>Status<select name="status" defaultValue={editing.status||'discharged'}>{['discharged','active','follow_up','inactive'].map(s=><option key={s} value={s}>{s.replaceAll('_',' ')}</option>)}</select></label><button className="primary-button" disabled={busy}><Check/>{busy?'Saving…':'Save changes'}</button></form></section></div>}
 </>
}

function Patient360Page({patientId,role,staff,onToast}:{patientId:string;role:Role;staff:Staff;onToast:(v:string)=>void}) {
 const [refresh,setRefresh]=useState(0);
 const {data,loading,error,reload}=useApiData<any>(`/api/patients/${encodeURIComponent(patientId)}`,refresh);
 const [tab,setTab]=useState<'overview'|'visits'|'intelligence'|'interventions'|'timeline'|'notes'>('overview');
 const canManage=role==='admin'||role==='clinician';
 const {data:rviData,loading:rviLoading,error:rviError}=useApiData<any>(`/api/patients/${encodeURIComponent(patientId)}/repeat-visit-intelligence`,refresh,canManage);
 const [editingName,setEditingName]=useState(false);
 const [showVisitModal,setShowVisitModal]=useState(false);
 const [visitIdemKey,setVisitIdemKey]=useState('');
 const [noteText,setNoteText]=useState('');
 const [editingNote,setEditingNote]=useState<any>(null);
 const [busy,setBusy]=useState(false);
 const canEditInterventions=role==='admin'||role==='care_team';

 function openNewVisitModal(){
  const key = (typeof crypto!=='undefined' && typeof crypto.randomUUID==='function') ? crypto.randomUUID() : `vis-${Date.now()}-${Math.random().toString(36).slice(2,8)}`;
  setVisitIdemKey(key);
  setShowVisitModal(true);
 }

 async function recordVisit(e:React.FormEvent<HTMLFormElement>){
  e.preventDefault();setBusy(true);
  const f=new FormData(e.currentTarget);
  const disDate=String(f.get('discharge_date')||'').trim();
  const disDisp=String(f.get('discharge_disposition')||'').trim();
  const losRaw=String(f.get('length_of_stay_days')||'').trim();
  try{
   const res=await api<any>(`/api/patients/${encodeURIComponent(patientId)}/visits`,{method:'POST',body:JSON.stringify({
    visit_date:f.get('visit_date'),
    discharge_date:disDate||null,
    department:String(f.get('department')||'').trim()||null,
    reason_for_visit:String(f.get('reason_for_visit')||'').trim(),
    disease_type:String(f.get('disease_type')||'').trim()||null,
    admission_status:f.get('admission_status')||'admitted',
    discharge_disposition:disDisp||null,
    length_of_stay_days:losRaw?Number(losRaw):null,
    idempotency_key:visitIdemKey||null,
   })});
   setShowVisitModal(false);setRefresh(r=>r+1);
   onToast(res.idempotent_replay?`Visit #${res.visit_number} already recorded.`:`Visit #${res.visit_number} recorded in MongoDB.`);
  }catch(err){onToast(err instanceof Error?err.message:'Could not record visit.');}
  finally{setBusy(false);}
 }

 async function saveName(e:React.FormEvent<HTMLFormElement>){
  e.preventDefault();setBusy(true);
  const f=new FormData(e.currentTarget);
  try{
   await api(`/api/patients/${encodeURIComponent(patientId)}`,{method:'PATCH',body:JSON.stringify({
    patient_name:String(f.get('patient_name')||'').trim(),
    disease_type:String(f.get('disease_type')||'').trim()||null,
    status:f.get('status'),
   })});
   setEditingName(false);setRefresh(refresh+1);onToast('Patient profile updated.');
  }catch(err){onToast(err instanceof Error?err.message:'Could not update patient.');}
  finally{setBusy(false);}
 }

 async function scoreNow(visitId?:string){
  setBusy(true);
  try{
   const qs=visitId?`?visit_id=${encodeURIComponent(visitId)}`:'';
   await api(`/api/patients/${encodeURIComponent(patientId)}/predict${qs}`,{method:'POST'});
   setRefresh(r=>r+1);onToast(visitId?'New risk estimate linked to visit & patient.':'New prediction linked to patient.');
  }catch(err){onToast(err instanceof Error?err.message:'Could not score patient.');}
  finally{setBusy(false);}
 }

 async function addNote(e:React.FormEvent<HTMLFormElement>){
  e.preventDefault();if(!noteText.trim())return;setBusy(true);
  try{
   await api(`/api/patients/${encodeURIComponent(patientId)}/notes`,{method:'POST',body:JSON.stringify({content:noteText.trim()})});
   setNoteText('');setRefresh(refresh+1);onToast('Clinician note saved.');
  }catch(err){onToast(err instanceof Error?err.message:'Could not save note.');}
  finally{setBusy(false);}
 }

 async function saveNoteEdit(e:React.FormEvent<HTMLFormElement>){
  e.preventDefault();if(!editingNote)return;setBusy(true);
  const f=new FormData(e.currentTarget);
  try{
   await api(`/api/patients/${encodeURIComponent(patientId)}/notes/${encodeURIComponent(editingNote.id)}`,{method:'PATCH',body:JSON.stringify({content:String(f.get('content')||'').trim()})});
   setEditingNote(null);setRefresh(refresh+1);onToast('Note updated.');
  }catch(err){onToast(err instanceof Error?err.message:'Could not update note.');}
  finally{setBusy(false);}
 }

 if(loading) return <div className="loading-screen"><div className="loading-mark"><HeartPulse/></div><span>Loading Patient 360° profile…</span></div>;
 if(error||!data?.patient) return <><PageHeading eyebrow="PATIENT 360°" title="Patient not found" description="Could not load the requested synthetic patient record." action={<Link className="secondary-button" href="/patients"><ChevronLeft/>Back to patients</Link>}/><ErrorBanner error={error||'Patient record not found.'} retry={reload}/></>;

 const p=data.patient;
 const risk=data.risk_overview||{};
 const visitSummary=data.visit_summary||{};
 const visits=asList<any>(data.visits);
 const preds=asList<any>(risk.predictions);
 const interventions=asList<any>(data.interventions);
 const feedback=asList<any>(data.feedback);
 const notes=asList<any>(data.notes);
 const timeline=asList<any>(data.timeline);
 const displayName=p.patient_name||p.patient_id;
 const totalVisits=Number(visitSummary.total_visits??p.visit_count??visits.length??0);
 const customerLabel=visitSummary.customer_label||(totalVisits>=2?`Returning Customer · ${totalVisits} Visits`:totalVisits===1?'New Customer · Visit #1':'New Customer');

 return <>
  <PageHeading eyebrow="PATIENT 360° PROFILE" title={displayName} description={`ID: ${p.patient_id} · ${customerLabel} · Status: ${String(p.status||'discharged').replaceAll('_',' ')}${p.disease_type?` · ${p.disease_type}`:''}`} action={<div className="heading-action"><Link className="secondary-button" href="/patients"><ChevronLeft/>All patients</Link>{canManage&&<button className="secondary-button" onClick={()=>setEditingName(true)}>Edit name / details</button>}{canManage&&<button className="secondary-button" disabled={busy} onClick={()=>void scoreNow()}><Activity/>Score &amp; save prediction</button>}{canManage&&<button className="primary-button" disabled={busy} onClick={openNewVisitModal}><Plus/>Record New Visit</button>}</div>}/>
  <div className="notice-callout"><ShieldCheck/><span>{data.notice}</span></div>

  <div className="helix-four-cards">
   <div className="helix-specialty-card mint"><div className="helix-card-top"><span className="helix-card-icon"><Gauge/></span><span className={`status-pill status-${risk.risk_category||'normal'}`}>{risk.risk_category||'normal'}</span></div><h3>{percent(risk.latest_probability)}</h3><p>Latest 30-day risk ({risk.model_name||'calibrated'} v{risk.model_version||'1.0.0'})</p></div>
   <div className="helix-specialty-card sky"><div className="helix-card-top"><span className="helix-card-icon"><CalendarDays/></span><span className={`status-pill ${totalVisits>=2?'status-completed':'status-pending'}`}>{totalVisits>=2?`Returning (${totalVisits})`:'New Customer'}</span></div><h3>{totalVisits} {totalVisits===1?'Visit':'Visits'}</h3><p>{visitSummary.latest_visit_date?`Latest: ${dateLabel(visitSummary.latest_visit_date)} · ${visitSummary.current_admission_status||'recorded'}`:'No hospital visits recorded yet'}</p></div>
   <div className="helix-specialty-card sage"><div className="helix-card-top"><span className="helix-card-icon"><Activity/></span></div><h3>{visitSummary.readmission_30d_count||0}</h3><p>30-day readmissions · {preds.length} saved predictions</p></div>
   <div className="helix-specialty-card cream"><div className="helix-card-top"><span className="helix-card-icon"><HeartPulse/></span></div><h3>{interventions.length} / {notes.length}</h3><p>Interventions assigned / clinician notes</p></div>
  </div>

  <div className="tab-list" role="tablist">
   {[['overview','Overview & Risk'],['visits',`Visits & Admissions (${visits.length})`],...(canManage?[['intelligence','Repeat-Visit Intelligence']]:[]),['interventions',`Interventions & Feedback (${interventions.length})`],['timeline',`Timeline (${timeline.length})`],['notes',`Clinician Notes (${notes.length})`]].map(([k,l])=><button key={k} role="tab" aria-selected={tab===k} className={tab===k?'tab-active':''} onClick={()=>setTab(k as any)}>{l}</button>)}
  </div>

  {tab==='overview'&&<div className="overview-grid">
   <section className="surface-card call-card">
    <div className="section-heading"><div><div className="eyebrow">PATIENT OVERVIEW &amp; CLINICAL INDICATORS</div><h2>{displayName}</h2><p>Stored synthetic demographics and discharge attributes</p></div></div>
    <div className="breakdown-row"><span>Patient name</span><b>{p.patient_name||'Not set (click Edit name)'}</b></div>
    <div className="breakdown-row"><span>Patient ID</span><b>{p.patient_id}</b></div>
    <div className="breakdown-row"><span>Age / Sex</span><b>{p.age} yrs · {p.sex}</b></div>
    <div className="breakdown-row"><span>Primary payer</span><b>{p.payer}</b></div>
    <div className="breakdown-row"><span>Condition / Disease</span><b>{p.disease_type||'—'}</b></div>
    <div className="breakdown-row"><span>Discharge date</span><b>{dateLabel(p.discharge_date)}</b></div>
    <div className="breakdown-row"><span>Discharge disposition</span><b>{String(p.discharge_disposition).replaceAll('_',' ')}</b></div>
    <div className="breakdown-row"><span>Length of stay</span><b>{p.length_of_stay_days} days</b></div>
    <div className="breakdown-row"><span>Prior admissions (12m) / ED visits (12m)</span><b>{p.prior_admissions_12m} / {p.ed_visits_12m}</b></div>
    <div className="breakdown-row"><span>Chronic conditions / Medications</span><b>{p.chronic_condition_count} / {p.medication_count}</b></div>
    <div className="breakdown-row"><span>Follow-up scheduled</span><b>{p.follow_up_scheduled?'Yes':'No'}</b></div>
    <div className="breakdown-row"><span>Total hospital visits</span><b>{totalVisits} ({totalVisits>=2?'Returning Customer':'New Customer'})</b></div>
    <div className="breakdown-row"><span>Latest visit / admission</span><b>{visitSummary.latest_visit_date?`${dateLabel(visitSummary.latest_visit_date)} (${visitSummary.current_admission_status||'recorded'})`:'—'}</b></div>
    <div className="breakdown-row"><span>Record created</span><b>{p.created_at?dateLabel(p.created_at):'Seeded dataset'}</b></div>
   </section>

   <section className="surface-card actions-card">
    <div className="section-heading"><div><div className="eyebrow">RISK HISTORY</div><h2>Prediction trend</h2><p>{preds.length?'Saved prediction scores over time':'Click Score & save prediction to record history'}</p></div></div>
    {preds.length?<>
     <div className="histogram" style={{height:'140px'}}>{preds.slice(0,8).reverse().map((pr:any,i:number)=><div className="histogram-col" key={pr.id||i}><span>{percent(pr.probability)}</span><i style={{height:`${Math.max(10,Math.round(pr.probability*100))}%`}}/><small>{dateLabel(pr.created_at)}</small></div>)}</div>
     <div className="table-wrap" style={{marginTop:'14px'}}><table><thead><tr><th>Date</th><th>Score</th><th>Tier</th><th>Version</th></tr></thead><tbody>{preds.map((pr:any)=><tr key={pr.id}><td>{dateLabel(pr.created_at)}</td><td><b>{percent(pr.probability)}</b></td><td>{pr.risk_tier}</td><td>v{pr.model_version}</td></tr>)}</tbody></table></div>
    </>:<EmptyState title="No saved predictions yet" detail="Use Score & save prediction above to persist a risk score for this patient." icon={Gauge}/>}
   </section>
  </div>}

  {tab==='visits'&&<section className="surface-card full-card">
   <div className="section-heading">
    <div>
     <div className="eyebrow">HOSPITAL VISIT HISTORY · {customerLabel.toUpperCase()}</div>
     <h2>Visits &amp; admissions ({visits.length})</h2>
     <p>Every hospital visit for {p.patient_id} is stored as a separate record in MongoDB (<code>patient_visits</code>).</p>
    </div>
    {canManage&&<button className="primary-button" disabled={busy} onClick={openNewVisitModal}><Plus/>Record New Visit</button>}
   </div>
   {visits.length?<div className="table-wrap" style={{marginTop:'14px'}}><table><thead><tr><th>Visit #</th><th>Visit ID</th><th>Visit date</th><th>Discharge date</th><th>Department &amp; reason</th><th>Status</th><th>Associated risk</th><th>Actions</th></tr></thead><tbody>{visits.map((v:any)=>{const latestPred=asList<any>(v.predictions)[0];return <tr key={v.visit_id}><td><b>Visit #{v.visit_number}</b>{v.is_30d_readmission&&<div><span className="status-pill status-high">30d readmission</span></div>}</td><td><code>{v.visit_id}</code></td><td>{dateLabel(v.visit_date)}</td><td>{dateLabel(v.discharge_date)}</td><td><b>{v.department||'General'}</b><div><small>{v.reason_for_visit}</small>{v.disease_type&&<small className="table-sub"> · {v.disease_type}</small>}</div></td><td><span className={`status-pill status-${v.admission_status||'admitted'}`}>{String(v.admission_status||'admitted').replaceAll('_',' ')}</span></td><td>{latestPred?<RiskMeter value={latestPred.probability}/>:<span className="table-sub">Not scored</span>}</td><td>{canManage&&<button className="small-action" disabled={busy} onClick={()=>void scoreNow(v.visit_id)}>Score visit</button>}</td></tr>})}</tbody></table></div>:<EmptyState title="No hospital visits recorded yet" detail="Click Record New Visit to add Visit #1 for this patient without duplicating their patient record." icon={CalendarDays}/>}
  </section>}

  {tab==='intelligence'&&canManage&&<div className="report-grid">
   <ErrorBanner error={rviError}/>
   <section className="surface-card full-card">
    <div className="section-heading"><div><div className="eyebrow">LONGITUDINAL PATTERN INTELLIGENCE</div><h2>Repeat-Visit Intelligence</h2><p>{rviData?.notice||'Evidence-backed longitudinal review of visits, conditions, intervention timing, and risk history.'}</p></div></div>
    {rviLoading?<div className="table-loading"><div/><div/><div/></div>:rviData?<>
     <div className="clinic-bento-grid" style={{marginTop:'14px'}}>
      <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">TOTAL</span></div><h3>{rviData.statistics?.total_hospital_visits??0}</h3><p>Total hospital visits ({rviData.statistics?.total_admissions??0} inpatient admissions)</p></div>
      <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">REPEAT</span></div><h3>{rviData.statistics?.subsequent_visits??0}</h3><p>Subsequent visits after index encounter</p></div>
      <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">30-DAY</span></div><h3>{rviData.statistics?.recorded_readmissions??0}</h3><p>Qualifying 30-day inpatient readmissions ({rviData.statistics?.undetermined_readmissions??0} undetermined)</p></div>
      <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">INTERVAL</span></div><h3>{rviData.statistics?.average_visit_interval_days!==null&&rviData.statistics?.average_visit_interval_days!==undefined?`${rviData.statistics.average_visit_interval_days}d`:'N/A'}</h3><p>Average days between recorded visits</p></div>
     </div>
     <p style={{fontSize:'12px',color:'var(--muted)',marginBottom:'16px'}}>{rviData.readmission_definition}</p>

     <div className="overview-grid">
      <section className="surface-card call-card">
       <div className="section-heading"><div><div className="eyebrow">PATTERN OBSERVATIONS</div><h3>Evidence-backed observations</h3><p>Observed patterns only — not medical diagnoses or causal findings.</p></div></div>
       {asList<any>(rviData.pattern_observations).length?asList<any>(rviData.pattern_observations).map((obs:any,idx:number)=><div className="history-item" key={idx}><span className="history-dot"/><div><b>{obs.description}</b><p><small>Method: {obs.calculation_method} · Supporting events: {obs.supporting_event_count}</small></p><p><small>Limitation: {obs.evidence_limitations}</small></p>{asList<string>(obs.relevant_visit_ids).length>0&&<small>Visits: {obs.relevant_visit_ids.join(', ')}</small>}</div></div>):<EmptyState title="No repeat-visit patterns detected yet" detail="Record additional visits, conditions, or interventions to surface longitudinal patterns." icon={Activity}/>}
      </section>

      <section className="surface-card actions-card">
       <div className="section-heading"><div><div className="eyebrow">RECURRING CONDITIONS</div><h3>Condition frequency</h3><p>{rviData.condition_patterns?.notice}</p></div></div>
       {asList<any>(rviData.condition_patterns?.conditions).length?<div className="outcome-bars">{asList<any>(rviData.condition_patterns?.conditions).map((c:any)=><div className="outcome-row" key={c.condition}><span>{c.condition} {c.is_recurring?'(Recurring)':''}</span><div className="outcome-track"><i className={c.is_recurring?'amber':'blue'} style={{width:`${Math.min(100,c.visit_count*25)}%`}}/></div><b className="tabular">{c.visit_count}</b></div>)}</div>:<EmptyState title="No recorded conditions" detail="No disease_type values were recorded on visits." icon={HeartPulse}/>}
      </section>
     </div>

     <div className="overview-grid" style={{marginTop:'18px'}}>
      <section className="surface-card call-card">
       <div className="section-heading"><div><div className="eyebrow">CARE COORDINATION TIMING</div><h3>Intervention gap analysis</h3><p>{rviData.intervention_gaps?.notice}</p></div><Link className="text-link" href="/interventions">Open interventions <ArrowRight/></Link></div>
       <div className="breakdown-row"><span>Pending before subsequent visit</span><b>{rviData.intervention_gaps?.pending_before_subsequent_visit_count??0}</b></div>
       <div className="breakdown-row"><span>Completed before subsequent visit</span><b>{rviData.intervention_gaps?.completed_before_subsequent_visit_count??0}</b></div>
       <div className="breakdown-row"><span>Missing recorded outcomes</span><b>{rviData.intervention_gaps?.missing_outcome_count??0}</b></div>
       {asList<any>(rviData.intervention_gaps?.gaps).length>0&&<div className="table-wrap" style={{marginTop:'12px'}}><table><thead><tr><th>Type</th><th>Status</th><th>Gap category</th><th>Observation</th></tr></thead><tbody>{asList<any>(rviData.intervention_gaps?.gaps).map((g:any)=><tr key={g.intervention_id}><td>{String(g.intervention_type).replaceAll('_',' ')}</td><td><span className={`status-pill status-${g.status}`}>{g.status}</span></td><td>{String(g.gap_category).replaceAll('_',' ')}</td><td><small>{g.observation}</small></td></tr>)}</tbody></table></div>}
      </section>

      <section className="surface-card actions-card">
       <div className="section-heading"><div><div className="eyebrow">PREDICTION COMPARISON</div><h3>Risk history over time</h3><p>{rviData.prediction_history?.notice}</p></div></div>
       {asList<any>(rviData.prediction_history?.items).length?<>
        <div className="histogram" style={{height:'130px'}}>{asList<any>(rviData.prediction_history?.items).slice(-8).map((pr:any,i:number)=><div className="histogram-col" key={pr.prediction_id||i}><span>{percent(pr.probability)}</span><i style={{height:`${Math.max(10,Math.round(pr.probability*100))}%`}}/><small>{dateLabel(pr.created_at)}</small></div>)}</div>
        <div className="table-wrap" style={{marginTop:'12px'}}><table><thead><tr><th>Date</th><th>Probability</th><th>Category</th><th>Change</th><th>Model</th></tr></thead><tbody>{asList<any>(rviData.prediction_history?.items).map((pr:any)=><tr key={pr.prediction_id}><td>{dateLabel(pr.created_at)}</td><td><b>{percent(pr.probability)}</b></td><td>{pr.risk_category}</td><td><small>{pr.risk_change_from_previous||'—'}</small></td><td>v{pr.model_version}</td></tr>)}</tbody></table></div>
       </>:<EmptyState title="No prediction history" detail="Score this patient to compare risk estimates over time." icon={Gauge}/>}
      </section>
     </div>

     <section className="surface-card full-card" style={{marginTop:'18px'}}>
      <div className="section-heading"><div><div className="eyebrow">PATIENT JOURNEY TIMELINE</div><h3>Chronological encounter &amp; care sequence</h3><p>Ordered chronologically from MongoDB records.</p></div></div>
      <div style={{marginTop:'12px'}}>{asList<any>(rviData.journey_timeline).map((ev:any,i:number)=><div className="history-item" key={i}><span className="history-dot"/><div><b>{ev.title}</b> <span className="status-pill status-pending">{ev.source_collection}</span><p>{ev.description}</p><small>{dateLabel(ev.timestamp)}</small></div></div>)}{!asList<any>(rviData.journey_timeline).length&&<EmptyState title="No journey events" detail="No events found for this patient."/>}</div>
     </section>
    </>:<EmptyState title="Repeat-Visit Intelligence unavailable" detail="Unable to load longitudinal intelligence." icon={Activity}/>}
   </section>
  </div>}

  {tab==='interventions'&&<div className="report-grid">
   <section className="surface-card full-card">
    <div className="section-heading"><div><h2>Interventions ({interventions.length})</h2><p>{canEditInterventions?'Manage interventions from Weekly call list or Interventions page.':'Assigned follow-up actions'}</p></div><Link className="text-link" href="/interventions">Open interventions <ArrowRight/></Link></div>
    {interventions.length?<div className="table-wrap" style={{marginTop:'12px'}}><table><thead><tr><th>Type</th><th>Status</th><th>Outcome</th><th>Completed</th><th>Notes</th></tr></thead><tbody>{interventions.map((it:any)=><tr key={it.id}><td>{String(it.intervention_type).replaceAll('_',' ')}</td><td><span className={`status-pill status-${it.status}`}>{it.status}</span></td><td>{it.outcome?String(it.outcome).replaceAll('_',' '):'—'}</td><td>{dateLabel(it.completion_date)}</td><td>{it.notes||'—'}</td></tr>)}</tbody></table></div>:<EmptyState title="No interventions assigned" detail="Create an intervention for this patient on the Weekly call list page."/>}
   </section>
   <section className="surface-card full-card">
    <div className="section-heading"><div><h2>Prediction feedback ({feedback.length})</h2><p>Clinician reviews linked to this patient’s predictions</p></div></div>
    {feedback.length?<div className="table-wrap" style={{marginTop:'12px'}}><table><thead><tr><th>Category</th><th>Status</th><th>Comments</th><th>Date</th></tr></thead><tbody>{feedback.map((fb:any)=><tr key={fb.id}><td>{String(fb.category).replaceAll('_',' ')}</td><td>{fb.review_status}</td><td>{fb.comments||'—'}</td><td>{dateLabel(fb.created_at)}</td></tr>)}</tbody></table></div>:<EmptyState title="No prediction feedback" detail="Feedback submitted for this patient’s predictions will appear here." icon={MessageSquareText}/>}
   </section>
  </div>}

  {tab==='timeline'&&<section className="surface-card full-card">
   <div className="section-heading"><div><div className="eyebrow">CHRONOLOGICAL EVENTS</div><h2>Patient timeline</h2><p>Built from real MongoDB records across patients, predictions, interventions, feedback, and notes.</p></div></div>
   <div style={{marginTop:'16px'}}>{timeline.map((ev:any,i:number)=><div className="history-item" key={i}><span className="history-dot"/><div><b>{ev.title}</b><span className="status-pill status-pending">{ev.source_collection}</span><p>{ev.description}</p><small>{dateLabel(ev.timestamp)}</small></div></div>)}{!timeline.length&&<EmptyState title="No timeline events" detail="No recorded events found."/>}</div>
  </section>}

  {tab==='notes'&&<section className="surface-card full-card">
   <div className="section-heading"><div><div className="eyebrow">CLINICIAN NOTES</div><h2>Patient notes</h2><p>Protected staff notes persisted in MongoDB (patient_notes).</p></div></div>
   <form className="stack-form" style={{margin:'16px 0'}} onSubmit={addNote}><label>Add a note <span className="label-hint">Do not include unnecessary personal health identifiers</span><textarea value={noteText} onChange={e=>setNoteText(e.target.value)} maxLength={1000} rows={3} required placeholder="Enter follow-up or clinical coordination note…"/></label><button className="primary-button" style={{alignSelf:'flex-start'}} disabled={busy}><Plus/>Save note</button></form>
   <div>{notes.map((n:any)=><div className="history-item" key={n.id}><span className="history-dot"/><div><b>{n.author_name}</b> <span className="status-pill status-pending">{n.author_role}</span><p>{n.content}</p><small>{dateLabel(n.created_at)}{n.updated_at&&n.updated_at!==n.created_at?` · edited ${dateLabel(n.updated_at)}`:''}</small>{(role==='admin'||n.author_id===staff.id)&&<button className="small-action" style={{marginLeft:'10px'}} onClick={()=>setEditingNote(n)}>Edit</button>}</div></div>)}{!notes.length&&<EmptyState title="No notes yet" detail="Add the first note above." icon={MessageSquareText}/>}</div>
  </section>}

  {showVisitModal&&<div className="modal-backdrop" onClick={()=>setShowVisitModal(false)}><section className="edit-modal" onClick={e=>e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">RECORD HOSPITAL VISIT · {p.patient_id}</div><h2>Visit #{totalVisits+1} for {displayName}</h2></div><button className="icon-button" aria-label="Close" onClick={()=>setShowVisitModal(false)}><X/></button></div><form className="stack-form" onSubmit={recordVisit}><div className="prediction-fields"><label>Visit / admission date<input name="visit_date" type="date" required defaultValue={new Date().toISOString().slice(0,10)}/></label><label>Admission status / visit type<select name="admission_status" defaultValue="normal_visit"><option value="normal_visit">Normal visit</option><option value="follow_up">Follow-up visit</option><option value="emergency">Emergency visit</option><option value="admitted">Admitted</option><option value="discharged">Discharged</option><option value="observation">Observation</option><option value="outpatient">Outpatient</option><option value="telehealth">Telehealth</option></select></label><label>Discharge date (optional)<input name="discharge_date" type="date"/></label><label>Department / hospital unit<input name="department" maxLength={100} placeholder="e.g. Cardiology"/></label><label>Condition / disease type<input name="disease_type" maxLength={100} defaultValue={p.disease_type||''} placeholder="e.g. Cardiovascular / Heart Failure"/></label><label>Length of stay (days, optional)<input name="length_of_stay_days" type="number" min={1} max={365} placeholder="e.g. 3"/></label></div><label>Reason for visit<input name="reason_for_visit" required minLength={2} maxLength={300} placeholder="e.g. Follow-up admission for shortness of breath"/></label><label>Discharge disposition (if discharged)<select name="discharge_disposition" defaultValue=""><option value="">None / still admitted</option>{['home','home_health','rehab','skilled_nursing','other'].map(d=><option key={d} value={d}>{d.replaceAll('_',' ')}</option>)}</select></label><button className="primary-button" disabled={busy}><Check/>{busy?'Saving visit…':`Save Visit #${totalVisits+1}`}</button></form></section></div>}
  {editingName&&<div className="modal-backdrop" onClick={()=>setEditingName(false)}><section className="edit-modal" onClick={e=>e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">EDIT PATIENT</div><h2>{p.patient_id}</h2></div><button className="icon-button" aria-label="Close" onClick={()=>setEditingName(false)}><X/></button></div><form className="stack-form" onSubmit={saveName}><label>Patient name<input name="patient_name" required minLength={2} maxLength={100} defaultValue={p.patient_name||''} placeholder="Enter patient name"/></label><label>Condition / disease type<input name="disease_type" maxLength={100} defaultValue={p.disease_type||''}/></label><label>Status<select name="status" defaultValue={p.status||'discharged'}>{['discharged','active','follow_up','inactive'].map(s=><option key={s} value={s}>{s.replaceAll('_',' ')}</option>)}</select></label><button className="primary-button" disabled={busy}><Check/>Save changes</button></form></section></div>}
  {editingNote&&<div className="modal-backdrop" onClick={()=>setEditingNote(null)}><section className="edit-modal" onClick={e=>e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">EDIT NOTE</div><h2>Update note</h2></div><button className="icon-button" aria-label="Close" onClick={()=>setEditingNote(null)}><X/></button></div><form className="stack-form" onSubmit={saveNoteEdit}><label>Note content<textarea name="content" required maxLength={1000} rows={4} defaultValue={editingNote.content}/></label><button className="primary-button" disabled={busy}><Check/>Save note</button></form></section></div>}
 </>;
}

 const interventionStatusTransitions: Record<string, string[]> = { pending: ['in_progress', 'completed', 'unreachable', 'cancelled'], in_progress: ['completed', 'unreachable', 'cancelled'], unreachable: ['in_progress', 'completed', 'cancelled'], completed: [], cancelled: [] }
 const interventionOutcomes = ['follow_up_scheduled', 'patient_reached_adherent', 'barriers_identified', 'declined_follow_up', 'unable_to_reach', 'cancelled_other']

 function CallListPage({role,onToast}:{role:Role;onToast:(v:string)=>void}) {
 const {data,loading,error,reload}=useApiData<unknown>('/api/prioritization/weekly-call-list');const rows=asList<Patient>(data);const {data:normalData,loading:normalLoading,reload:reloadNormal}=useApiData<unknown>('/api/prioritization/normal-records');const normalRows=asList<any>(normalData);const [search,setSearch]=useState('');const [selected,setSelected]=useState<Patient|null>(null);const [history,setHistory]=useState<unknown[]>([]);const [historyError,setHistoryError]=useState('');const [editingHistory,setEditingHistory]=useState<any>(null);
 const filtered=rows.filter(r=>r.patient_id?.toLowerCase().includes(search.trim().toLowerCase())).slice(0,50)
 async function openPatient(patient:Patient){setSelected(patient);setHistory([]);setHistoryError('');try{setHistory(asList(await api<unknown>(`/api/interventions/history/${encodeURIComponent(patient.patient_id)}`)))}catch(e){setHistoryError(e instanceof Error?e.message:'Unable to load history.')}}
 async function createIntervention(e:React.FormEvent<HTMLFormElement>){e.preventDefault();const form=new FormData(e.currentTarget);const notesVal=String(form.get('notes')||'').trim();try{await api('/api/interventions',{method:'POST',body:JSON.stringify({patient_id:selected?.patient_id,discharge_date:selected?.discharge_date,intervention_type:form.get('intervention_type'),status:'pending',...(notesVal?{notes:notesVal}:{})})});onToast('Intervention created.');e.currentTarget.reset();if(selected)void openPatient(selected);reload()}catch(err){onToast(err instanceof Error?err.message:'Unable to save intervention.')}}
 async function updateDrawerIntervention(e:React.FormEvent<HTMLFormElement>){e.preventDefault();if(!editingHistory?.id)return;const form=new FormData(e.currentTarget);const outcomeVal=String(form.get('outcome')||'').trim();const compDate=String(form.get('completion_date')||'').trim();const notesVal=String(form.get('notes')||'').trim();try{await api(`/api/interventions/${encodeURIComponent(editingHistory.id)}`,{method:'PATCH',body:JSON.stringify({status:form.get('status'),...(outcomeVal?{outcome:outcomeVal}:{}),...(compDate?{completion_date:compDate}:{}),...(notesVal?{notes:notesVal}:{})})});setEditingHistory(null);onToast('Intervention updated.');if(selected)void openPatient(selected);reload()}catch(err){onToast(err instanceof Error?err.message:'Unable to update intervention.')}}
 return <><PageHeading eyebrow="CARE COORDINATION" title="Weekly call list" description="Prioritized follow-ups to help your team coordinate care." action={<button className="secondary-button" onClick={()=>{reload();reloadNormal()}}><Activity />Refresh list</button>}/><div className="notice-callout"><AlertCircle /><span>Risk scores are model estimates—not diagnoses. Use professional judgment and established care protocols.</span></div><ErrorBanner error={error} retry={reload}/><section className="surface-card full-card"><div className="list-toolbar"><div><h2>Priority patients <span className="count-badge">{loading?'…':Math.min(rows.length,50)}</span></h2><p>Top 50 records from your weekly prioritization.</p></div><div className="filter-controls"><label className="search-box"><Search/><input aria-label="Search patient references" placeholder="Search patient reference" value={search} onChange={e=>setSearch(e.target.value)}/></label></div></div><div className="table-wrap"><table><thead><tr><th>Rank</th><th>Patient reference</th><th>Disease type</th><th>Discharge date</th><th>30-day estimated risk</th><th/></tr></thead><tbody>{filtered.map((row,i)=><tr key={row.patient_id||i} onClick={()=>void openPatient(row)} className="clickable-row"><td><span className="rank-pill">{row.rank??i+1}</span></td><td><Link className="patient-link" href={`/patients/${encodeURIComponent(row.patient_id)}`}>{row.patient_name||row.patient_id||'—'}</Link><small className="table-sub">{row.patient_id||'—'}</small></td><td>{row.disease_type||'General synthetic'}</td><td>{dateLabel(row.discharge_date)}</td><td><RiskMeter value={row.probability??row.readmission_probability??row.risk_probability??row.risk_score}/></td><td><ChevronRight className="row-chevron"/></td></tr>)}</tbody></table>{loading&&<div className="table-loading"><div/><div/><div/></div>}{!loading&&!filtered.length&&<EmptyState title={error?'Could not load the call list':search?'No matching patient references':'No priority records returned'} detail={error?'Try again when the service is available.':'The backend did not return any records for this list.'} icon={ClipboardList}/>}</div><div className="table-footer"><span>Showing {filtered.length} of up to 50 ranked records</span><span className="pagination"><button aria-label="Previous page" disabled><ChevronLeft/></button><b>1</b><button aria-label="Next page" disabled><ChevronRight/></button></span></div></section>
 <section className="surface-card full-card" style={{marginTop:'1.25rem'}}><div className="list-toolbar"><div><h2>Normal records (&lt; 30% risk) <span className="count-badge">{normalLoading?'…':normalRows.length}</span></h2><p>Synthetic predictions and 7-day records below 30% estimated readmission risk.</p></div></div><div className="table-wrap"><table><thead><tr><th>Patient name</th><th>Reference</th><th>Disease type</th><th>Source</th><th>Date</th><th>Estimated risk</th></tr></thead><tbody>{normalRows.map((row:any,i:number)=><tr key={`${row.patient_id}-${i}`}><td><span className="patient-link">{row.patient_name||'Synthetic Estimate'}</span></td><td>{row.patient_id||'—'}</td><td>{row.disease_type||'General synthetic'}</td><td>{String(row.source||'—').replaceAll('_',' ')}</td><td>{dateLabel(row.discharge_date)}</td><td><RiskMeter value={row.probability}/></td></tr>)}</tbody></table>{!normalLoading&&!normalRows.length&&<EmptyState title="No normal records below 30%" detail="Predictions scoring below 30% will appear here." icon={Check}/>}</div></section>{selected&&<div className="drawer-overlay" onClick={()=>setSelected(null)}><aside className="patient-drawer" onClick={e=>e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">PATIENT REFERENCE</div><h2>{selected.patient_name||selected.patient_id}</h2><p>Rank #{selected.rank} · {selected.disease_type||'General synthetic'} · Discharged {dateLabel(selected.discharge_date)}</p></div><button className="icon-button" aria-label="Close patient details" onClick={()=>setSelected(null)}><X/></button></div><div className="drawer-risk"><div><span>Estimated 30-day risk</span><b className="tabular">{percent(selected.probability??selected.readmission_probability??selected.risk_probability??selected.risk_score)}</b></div><RiskMeter value={selected.probability??selected.readmission_probability??selected.risk_probability??selected.risk_score}/><p>Model estimate for follow-up prioritization only. Not a clinical diagnosis.</p></div><div className="drawer-section"><div className="drawer-section-title"><h3>Intervention history</h3><span>{history.length} records</span></div><ErrorBanner error={historyError}/>{history.map((item:any,index)=><div className="history-item" key={item.id||index}><span className="history-dot"/><div><b>{String(item.intervention_type||'Care follow-up').replaceAll('_',' ')}</b><span className={`status-pill status-${item.status||'pending'}`}>{item.status||'recorded'}</span><p>{item.notes||item.outcome||'No additional notes.'}</p><small>{dateLabel(item.created_at||item.completion_date)}</small>{['admin','care_team'].includes(role)&&item.id&&<button type="button" className="small-action" onClick={()=>setEditingHistory(item)}>Update intervention</button>}</div></div>)}{!history.length&&!historyError&&<p className="inline-empty">No intervention history returned.</p>}{editingHistory&&['admin','care_team'].includes(role)&&<form className="stack-form drawer-edit-form" onSubmit={updateDrawerIntervention}><div className="drawer-section-title"><h3>Update intervention</h3><button type="button" className="icon-button" aria-label="Cancel intervention edit" onClick={()=>setEditingHistory(null)}><X/></button></div><label>Status<select name="status" defaultValue={editingHistory.status||'pending'}>{[editingHistory.status||'pending',...(interventionStatusTransitions[editingHistory.status||'pending']||[])].filter((value,index,array)=>array.indexOf(value)===index).map(value=><option key={value} value={value}>{value.replaceAll('_',' ')}</option>)}</select></label><label>Outcome (required when completed)<select name="outcome" defaultValue={editingHistory.outcome||''}><option value="">None</option>{interventionOutcomes.map(o=><option key={o} value={o}>{o.replaceAll('_',' ')}</option>)}</select></label><label>Completion date (required when completed)<input name="completion_date" type="date" defaultValue={editingHistory.completion_date?.slice(0,10)||''}/></label><label>Notes <span className="label-hint">No personal health information</span><textarea name="notes" defaultValue={editingHistory.notes||''} maxLength={300} rows={3}/></label><button className="primary-button" type="submit"><Check/>Save update</button></form>}</div>{['admin','care_team'].includes(role)&&<div className="drawer-section"><h3>Record an intervention</h3><form className="stack-form" onSubmit={createIntervention}><label>Intervention type<select name="intervention_type" required><option value="">Choose a type</option><option value="phone_call">Phone call</option><option value="follow_up_scheduling">Follow-up scheduling</option><option value="medication_reconciliation">Medication reconciliation</option><option value="home_health_referral">Home health referral</option></select></label><label>Notes <span className="label-hint">No personal health information</span><textarea name="notes" maxLength={300} rows={3} placeholder="Brief coordination note"/></label><button className="primary-button" type="submit"><Plus/>Create intervention</button></form></div>}</aside></div>}</>
}

const predictionFields=[{name:'age',label:'Age',type:'number',min:0,max:120},{name:'sex',label:'Sex',type:'select',options:['female','male']},{name:'payer',label:'Primary payer',type:'select',options:['Medicare','Medicaid','Private','Self-pay','Other']},{name:'prior_admissions_12m',label:'Prior admissions · 12 mo',type:'number',min:0,max:50},{name:'ed_visits_12m',label:'Emergency visits · 12 mo',type:'number',min:0,max:50},{name:'chronic_condition_count',label:'Chronic conditions',type:'number',min:0,max:100},{name:'length_of_stay_days',label:'Length of stay · days',type:'number',min:1,max:365},{name:'medication_count',label:'Medication count',type:'number',min:0,max:200},{name:'discharge_disposition',label:'Discharge disposition',type:'select',options:['home','home_health','rehab','skilled_nursing','other']},{name:'follow_up_scheduled',label:'Follow-up scheduled',type:'select',options:['1','0']}]
const diseaseOptions=['Cardiovascular / Heart Failure','Respiratory / COPD','Diabetes / Endocrine','Renal / Kidney','Post-Surgical Recovery','Infectious / Sepsis','Other Synthetic Condition']
function PredictionPage({onToast}:{onToast:(v:string)=>void}) {const [patientName,setPatientName]=useState('');const [diseaseType,setDiseaseType]=useState('');const [customDisease,setCustomDisease]=useState('');const [values,setValues]=useState<Record<string,string>>({age:'',sex:'',payer:'',prior_admissions_12m:'0',ed_visits_12m:'0',chronic_condition_count:'0',length_of_stay_days:'',medication_count:'',discharge_disposition:'',follow_up_scheduled:'0'});const [result,setResult]=useState<any>(null);const [busy,setBusy]=useState(false);const [error,setError]=useState('');async function predict(e:React.FormEvent<HTMLFormElement>){e.preventDefault();setBusy(true);setError('');const resolvedDisease=diseaseType==='Other Synthetic Condition'?customDisease.trim():diseaseType;const basePayload={...values,age:Number(values.age),prior_admissions_12m:Number(values.prior_admissions_12m),ed_visits_12m:Number(values.ed_visits_12m),chronic_condition_count:Number(values.chronic_condition_count),length_of_stay_days:Number(values.length_of_stay_days),medication_count:Number(values.medication_count),follow_up_scheduled:Number(values.follow_up_scheduled)};const predPayload={...basePayload,...(patientName.trim()?{patient_name:patientName.trim()}:{}),...(resolvedDisease?{disease_type:resolvedDisease}:{})};try{const [prediction,explanation]=await Promise.all([api<any>('/api/predictions/predict',{method:'POST',body:JSON.stringify(predPayload)}),api<any>('/api/explanations/predict',{method:'POST',body:JSON.stringify(basePayload)})]);setResult({prediction,explanation})}catch(err){setError(err instanceof Error?err.message:'Unable to generate prediction.');onToast('Prediction could not be generated.')}finally{setBusy(false)}}const prediction=result?.prediction||{};const explanation=result?.explanation||{};const score=prediction.probability??prediction.readmission_probability??prediction.risk_probability??prediction.score;const features=asList<any>(explanation.explanations??explanation.contributions??explanation.feature_contributions);return <><PageHeading eyebrow="MODEL WORKSPACE" title="Risk & explainability" description="Explore a model-estimated 30-day risk alongside contributing factors."/><div className="notice-callout"><ShieldCheck/><span><b>Synthetic prototype.</b> Predictions support workflow testing only and must never guide real patient care.</span></div><ErrorBanner error={error}/><div className="prediction-layout"><section className="surface-card prediction-form-card"><div className="section-heading"><div><div className="eyebrow">PREDICTION INPUT</div><h2>Patient profile</h2><p>Use synthetic or de-identified values only.</p></div><span className="section-icon"><Stethoscope/></span></div><form onSubmit={predict}><div className="prediction-fields"><label>Patient name (optional)<input type="text" maxLength={100} value={patientName} onChange={e=>setPatientName(e.target.value)} placeholder="e.g. Demo Patient 1"/></label><label>Disease / condition type<select value={diseaseType} onChange={e=>{setDiseaseType(e.target.value);if(e.target.value!=='Other Synthetic Condition')setCustomDisease('')}}><option value="">Select condition…</option>{diseaseOptions.map(d=><option key={d} value={d}>{d}</option>)}</select></label>{diseaseType==='Other Synthetic Condition'&&<label style={{gridColumn:'1 / -1'}}>What type of disease are you facing?<input type="text" required maxLength={100} value={customDisease} onChange={e=>setCustomDisease(e.target.value)} placeholder="Enter the disease or condition name"/></label>}{predictionFields.map(field=><label key={field.name}>{field.label}{field.type==='select'?<select required value={values[field.name]} onChange={e=>setValues({...values,[field.name]:e.target.value})}><option value="" disabled>Select…</option>{field.options?.map(option=><option key={option} value={option}>{field.name==='follow_up_scheduled'?(option==='1'?'Yes':'No'):option.replaceAll('_',' ')}</option>)}</select>:<input required type="number" min={field.min} max={field.max} value={values[field.name]} onChange={e=>setValues({...values,[field.name]:e.target.value})} placeholder="Enter value"/>}</label>)}</div><button className="primary-button predict-button" disabled={busy}>{busy?'Evaluating…':'Generate risk estimate'}<ArrowRight/></button></form></section><section className="surface-card prediction-result"><div className="section-heading"><div><div className="eyebrow">MODEL OUTPUT</div><h2>Risk estimate</h2><p>30-day readmission probability</p></div><span className="section-icon"><Gauge/></span></div>{result?<><div className="risk-result"><div className="risk-ring" style={{'--risk-pct':`${Math.round((typeof score==='number'?score*(score<=1?100:1):0)*3.6)}deg`} as React.CSSProperties}><div><b className="tabular">{percent(score)}</b><span>estimated</span></div></div><div className="risk-result-copy"><span className="status-pill status-pending">Model estimate</span><p>Interpret alongside appropriate clinical judgment. This is not a diagnosis or treatment recommendation.</p></div></div><div className="explanation-block"><h3>Directional feature contributions</h3>{features.length?features.slice(0,8).map((feature:any,i:number)=>{const value=Number(feature.average_log_odds_contribution??feature.contribution??feature.value??0);return <div className="feature-row" key={feature.feature||feature.name||i}><span>{String(feature.feature||feature.name||'Feature').replaceAll('_',' ')}</span><div className="feature-track"><i className={value<0?'negative':''} style={{width:`${Math.min(Math.abs(value)*100,100)}%`}}/></div><b>{value>0?'+':''}{number(value,2)}</b></div>}):<EmptyState title="No factor details returned" detail="The explanation service did not return feature contributions." icon={Activity}/>}</div><div className="data-notices">{(prediction.data_notice||prediction.notice)&&<p><AlertCircle/>{prediction.data_notice||prediction.notice}</p>}{(explanation.explanation_notice||explanation.notice)&&<p><AlertCircle/>{explanation.explanation_notice||explanation.notice}</p>}</div></>:<EmptyState title="Your result will appear here" detail="Complete the profile and generate a prediction to review the model estimate and its directional factors." icon={Gauge}/>}</section></div></>}

function InterventionsPage({role,onToast}:{role:Role;onToast:(v:string)=>void}) {const [refresh,setRefresh]=useState(0);const {data:summary,error:summaryError}=useApiData<Record<string,any>>('/api/interventions/outcomes/summary',refresh);const [patient,setPatient]=useState('');const [status,setStatus]=useState('');const query=`/api/interventions${patient||status?`?${patient?`patient_id=${encodeURIComponent(patient)}`:''}${patient&&status?'&':''}${status?`status=${encodeURIComponent(status)}`:''}`:''}`;const {data,loading,error,reload}=useApiData<unknown>(query,refresh);const rows=asList<any>(data);const canEdit=role==='admin'||role==='care_team';const [edit,setEdit]=useState<any>(null);const nextStatuses=interventionStatusTransitions[edit?.status||'pending']||[];const byStatus=(summary?.by_status as Record<string,number>|undefined)||{};async function save(e:React.FormEvent<HTMLFormElement>){e.preventDefault();const f=new FormData(e.currentTarget);const outcomeVal=String(f.get('outcome')||'').trim();const compDate=String(f.get('completion_date')||'').trim();const notesVal=String(f.get('notes')||'').trim();try{await api(`/api/interventions/${encodeURIComponent(String(edit.id))}`,{method:'PATCH',body:JSON.stringify({status:f.get('status'),...(outcomeVal?{outcome:outcomeVal}:{}),...(compDate?{completion_date:compDate}:{}),...(notesVal?{notes:notesVal}:{})})});setEdit(null);setRefresh(refresh+1);onToast('Intervention updated.')}catch(err){onToast(err instanceof Error?err.message:'Could not update intervention.')}}return <><PageHeading eyebrow="CARE COORDINATION" title="Interventions & outcomes" description="Review care coordination activity and recorded outcomes." action={<button className="secondary-button" onClick={()=>{reload();setRefresh(refresh+1)}}><Activity/>Refresh</button>}/><div className="notice-callout"><AlertCircle/><span>Outcome summaries describe recorded observations only. They do not establish causality or measure treatment effectiveness.</span></div><ErrorBanner error={summaryError}/><div className="metric-grid three-metrics"><MetricCard label="Pending" value={number(byStatus.pending)} detail="Awaiting follow-up" icon={CalendarDays} tint="amber"/><MetricCard label="In progress" value={number(byStatus.in_progress)} detail="Active interventions" icon={Activity} tint="blue"/><MetricCard label="Completed" value={number(byStatus.completed)} detail="Recorded as complete" icon={Check} tint="green"/></div><div className="summary-breakdowns">{[['By status',summary?.by_status],['By outcome',summary?.by_outcome],['By intervention type',summary?.by_intervention_type]].map(([title,data]:any)=><section className="surface-card breakdown-card" key={title}><h3>{title}</h3>{data&&typeof data==='object'&&Object.keys(data).length?Object.entries(data).map(([key,value])=><div className="breakdown-row" key={key}><span>{key.replaceAll('_',' ')}</span><b className="tabular">{number(value)}</b></div>):<p className="inline-empty">No breakdown data returned.</p>}</section>)}</div><section className="surface-card full-card"><div className="list-toolbar"><div><h2>Intervention records <span className="count-badge">{rows.length}</span></h2><p>Filter and review follow-up actions.</p></div><div className="filter-controls"><label className="search-box"><Search/><input aria-label="Filter by patient reference" placeholder="Patient reference" value={patient} onChange={e=>setPatient(e.target.value)}/></label><select aria-label="Filter by status" className="filter-select" value={status} onChange={e=>setStatus(e.target.value)}><option value="">All statuses</option>{['pending','in_progress','completed','unreachable','cancelled'].map(s=><option key={s}>{s}</option>)}</select></div></div><ErrorBanner error={error} retry={reload}/><div className="table-wrap"><table><thead><tr><th>Patient reference</th><th>Type</th><th>Status</th><th>Outcome</th><th>Created</th>{canEdit&&<th>Action</th>}</tr></thead><tbody>{rows.map((item:any,i)=><tr key={item.id||i}><td><span className="patient-link">{item.patient_id||'—'}</span></td><td>{String(item.intervention_type||'—').replaceAll('_',' ')}</td><td><span className={`status-pill status-${item.status||'pending'}`}>{String(item.status||'pending').replaceAll('_',' ')}</span></td><td>{item.outcome?String(item.outcome).replaceAll('_',' '):'—'}</td><td>{dateLabel(item.created_at)}</td>{canEdit&&<td><button className="small-action" onClick={()=>setEdit(item)}>Update</button></td>}</tr>)}</tbody></table>{!loading&&!rows.length&&<EmptyState title="No interventions found" detail={error?'Intervention records could not be loaded.':'Try a different filter or create an intervention from the weekly call list.'}/>}</div></section>{edit&&<div className="modal-backdrop" onClick={()=>setEdit(null)}><section className="edit-modal" onClick={e=>e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">UPDATE RECORD</div><h2>Intervention</h2></div><button className="icon-button" aria-label="Close" onClick={()=>setEdit(null)}><X/></button></div><form className="stack-form" onSubmit={save}><label>Status<select name="status" defaultValue={edit.status||'pending'}>{[edit.status||'pending',...nextStatuses].filter((value,index,array)=>array.indexOf(value)===index).map(s=><option key={s} value={s}>{s.replaceAll('_',' ')}</option>)}</select></label><label>Outcome (required when completed)<select name="outcome" defaultValue={edit.outcome||''}><option value="">None</option>{interventionOutcomes.map(o=><option key={o} value={o}>{o.replaceAll('_',' ')}</option>)}</select></label><label>Completion date (required when completed)<input name="completion_date" type="date" defaultValue={edit.completion_date?.slice(0,10)||''}/></label><label>Notes <span className="label-hint">No personal health information</span><textarea name="notes" defaultValue={edit.notes||''} maxLength={300} rows={3}/></label><button className="primary-button"><Check/>Save update</button></form></section></div>}</>}

function MonitoringPage({role,onToast}:{role:Role;onToast:(v:string)=>void}) {const [start,setStart]=useState('');const [end,setEnd]=useState('');const [active,setActive]=useState('summary');const [refresh,setRefresh]=useState(0);const qs=`${start||end?`?${start?`start_date=${start}`:''}${start&&end?'&':''}${end?`end_date=${end}`:''}`:''}`;const {data,error,reload}=useApiData<Record<string,any>>(`/api/monitoring/summary${qs}`,refresh);const {data:evaluation,error:evaluationError}=useApiData<unknown>('/api/reports/evaluation',refresh,active==='evaluation');const {data:fairness,error:fairnessError}=useApiData<unknown>('/api/reports/fairness',refresh,active==='fairness');const {data:feedback,loading:feedbackLoading,error:feedbackError,reload:reloadFeedback}=useApiData<unknown>('/api/prediction-feedback',refresh,active==='feedback');const [logsPage,setLogsPage]=useState(0);const pageSize=20;const {data:logs,loading:logsLoading,error:logsError}=useApiData<unknown>(`/api/monitoring/predictions?limit=${pageSize}&skip=${logsPage*pageSize}`,refresh,active==='logs');const {data:modelVersions,loading:versionsLoading,error:versionsError}=useApiData<unknown>('/api/model-versions',refresh,active==='versions');const {data:importJobs,loading:importsLoading,error:importsError}=useApiData<unknown>('/api/data-import-jobs',refresh,active==='imports');const [feedbackText,setFeedbackText]=useState('');const [feedbackType,setFeedbackType]=useState('');const [feedbackPrediction,setFeedbackPrediction]=useState('');const [feedbackUpdating,setFeedbackUpdating]=useState<string|null>(null);async function submitFeedback(e:React.FormEvent<HTMLFormElement>){e.preventDefault();try{await api('/api/prediction-feedback',{method:'POST',body:JSON.stringify({prediction_id:feedbackPrediction.trim(),category:feedbackType,comments:feedbackText})});setFeedbackText('');setFeedbackType('');setFeedbackPrediction('');reloadFeedback();onToast('Feedback submitted.')}catch(err){onToast(err instanceof Error?err.message:'Could not submit feedback.')}}async function updateFeedback(id:string,review_status:string){setFeedbackUpdating(id);try{await api(`/api/prediction-feedback/${encodeURIComponent(id)}/status`,{method:'PATCH',body:JSON.stringify({review_status})});await reloadFeedback();onToast('Feedback status updated.')}catch(err){onToast(err instanceof Error?err.message:'Could not update feedback status.')}finally{setFeedbackUpdating(null)}}const bins=asList<any>(data?.score_bins??data?.probability_histogram);const trend=asList<any>(data?.daily_series??data?.daily_trend);const scoreSummary=(data?.score_summary as Record<string,unknown>|undefined)||{};const modelList=asList<any>(data?.models);const warningCounts=(data?.data_quality_warning_counts as Record<string,number>|undefined)||{};const totalWarnings=Object.values(warningCounts).reduce((a,b)=>a+Number(b||0),0);const tabs=[['summary','Monitoring summary'],['evaluation','Evaluation report'],['fairness','Fairness report'],['feedback','Prediction feedback'],['versions','Model versions'],['imports','Data import jobs'],...(role==='admin'?[['logs','Prediction logs']]:[])];const logRows=asList<any>(logs);const logTotal=Number((logs as any)?.total??logRows.length);return <><PageHeading eyebrow="MODEL OVERSIGHT" title="Monitoring & reports" description="Review prediction activity, data quality, and model performance signals."/><div className="date-filter"><div><CalendarDays/><span>Date range</span></div><label>From<input aria-label="Start date" type="date" value={start} onChange={e=>setStart(e.target.value)}/></label><label>To<input aria-label="End date" type="date" value={end} onChange={e=>setEnd(e.target.value)}/></label><button className="secondary-button" onClick={()=>setRefresh(refresh+1)}>Apply filters</button></div><div className="tab-list" role="tablist">{tabs.map(([key,label])=><button role="tab" aria-selected={active===key} className={active===key?'tab-active':''} key={key} onClick={()=>setActive(key)}>{label}</button>)}</div>{active==='summary'&&<><ErrorBanner error={error} retry={reload}/><div className="metric-grid four-metrics"><MetricCard label="Predictions" value={number(data?.total_predictions??data?.prediction_count)} detail="In selected period" icon={Activity} tint="blue"/><MetricCard label="Mean score" value={percent(scoreSummary.mean_probability??data?.mean_score)} detail="30-day estimate" icon={Gauge} tint="teal"/><MetricCard label="Lowest score" value={percent(scoreSummary.min_probability??data?.min_score)} detail="Observed range" icon={ArrowDownRight} tint="green"/><MetricCard label="Highest score" value={percent(scoreSummary.max_probability??data?.max_score)} detail="Observed range" icon={ArrowUpRight} tint="amber"/></div><div className="report-grid"><section className="surface-card chart-card"><div className="section-heading"><div><div className="eyebrow">DISTRIBUTION</div><h2>Probability histogram</h2><p>Prediction counts across five score bands.</p></div><span className="section-icon"><Gauge/></span></div>{bins.length?<div className="histogram">{bins.slice(0,5).map((bin:any,i:number)=>{const value=Number(bin.count??bin.value??0);const max=Math.max(...bins.map((b:any)=>Number(b.count??b.value??0)),1);return <div className="histogram-col" key={i}><span>{value}</span><i style={{height:`${Math.max(8,value/max*100)}%`}}/><small>{bin.label??bin.bin??`${i*20}–${(i+1)*20}%`}</small></div>})}</div>:<EmptyState title="No distribution data" detail="A histogram will appear when prediction records are available." icon={Activity}/>}</section><section className="surface-card chart-card"><div className="section-heading"><div><div className="eyebrow">ACTIVITY</div><h2>Daily prediction trend</h2><p>Prediction volume over time.</p></div><span className="section-icon"><CalendarDays/></span></div>{trend.length?<div className="trend-list">{trend.slice(-7).map((day:any,i:number)=><div className="trend-row" key={day.date||i}><span>{dateLabel(day.date)}</span><div><i style={{width:`${Math.max(3,Number(day.prediction_count??day.count??0)*6)}%`}}/></div><b className="tabular">{number(day.prediction_count??day.count)}</b></div>)}</div>:<EmptyState title="No trend data" detail="Daily activity appears here when predictions are recorded." icon={Activity}/>}</section></div><div className="report-grid"><section className="surface-card breakdown-card"><h3>Model version counts</h3>{modelList.length?modelList.map((m:any,i:number)=><div className="breakdown-row" key={i}><span>{m.model_name} · v{m.model_version}</span><b className="tabular">{number(m.count)}</b></div>):<p className="inline-empty">No model-version activity reported.</p>}</section><section className="surface-card breakdown-card"><h3>Data quality & failures</h3><p className="warning-line"><AlertCircle/>Data-quality warnings <b className="tabular">{number(totalWarnings)}</b></p><p className="warning-line"><AlertCircle/>Prediction failures <b className="tabular">{number(data?.prediction_failures)}</b></p><p className="warning-line"><AlertCircle/>Validation failures <b className="tabular">{number(data?.validation_failures)}</b></p>{Object.entries(warningCounts).map(([k,v])=><p className="warning-detail" key={k}>{k.replaceAll('_',' ')}: {number(v)}</p>)}</section></div></>}{active==='evaluation'&&<><ErrorBanner error={evaluationError}/><ReportPanel data={evaluation} title="Evaluation report" icon={FileChartColumn}/></>}{active==='fairness'&&<><ErrorBanner error={fairnessError}/><ReportPanel data={fairness} title="Fairness report" icon={Users}/></>}{active==='versions'&&<><ErrorBanner error={versionsError}/><DataTable title="Model versions" rows={asList<any>(modelVersions)} loading={versionsLoading} columns={['model_name','version','status','created_at']}/></>}{active==='imports'&&<><ErrorBanner error={importsError}/><DataTable title="Data import jobs" rows={asList<any>(importJobs)} loading={importsLoading} columns={['job_id','dataset_label','status','total_rows_read','submitted_at']}/></>}{active==='feedback'&&<><section className="surface-card feedback-compose"><div><div className="eyebrow">MODEL REVIEW</div><h2>Share prediction feedback</h2><p>Submit quality or workflow feedback linked to a prediction ID.</p></div><form onSubmit={submitFeedback}><label className="feedback-field-label">Prediction ID <span>Required</span><input aria-label="Prediction ID" required value={feedbackPrediction} onChange={e=>setFeedbackPrediction(e.target.value)} maxLength={64} placeholder="Paste prediction ID from Prediction logs"/></label><select aria-label="Feedback category" required value={feedbackType} onChange={e=>setFeedbackType(e.target.value)}><option value="">Choose category</option>{['calibrated_appropriateness','overestimated_risk','underestimated_risk','data_quality_concern','other'].map(v=><option key={v} value={v}>{v.replaceAll('_',' ')}</option>)}</select><textarea aria-label="Feedback details" value={feedbackText} onChange={e=>setFeedbackText(e.target.value)} maxLength={500} placeholder="Describe the issue without including personal health information." required/><button className="primary-button"><MessageSquareText/>Submit feedback</button></form></section><ErrorBanner error={feedbackError} retry={reloadFeedback}/><FeedbackTable rows={asList<any>(feedback)} loading={feedbackLoading} role={role} updating={feedbackUpdating} onStatusChange={updateFeedback}/></>}{active==='logs'&&role==='admin'&&<><ErrorBanner error={logsError}/><DataTable title="Prediction logs" rows={logRows} loading={logsLoading} columns={['created_at','id','model_name','model_version','probability']}/><div className="pagination-controls"><button className="secondary-button" disabled={logsPage===0||logsLoading} onClick={()=>setLogsPage(logsPage-1)}><ChevronLeft/>Previous</button><span>Page {logsPage+1} · {number(logTotal)} records</span><button className="secondary-button" disabled={logsLoading||logRows.length<pageSize} onClick={()=>setLogsPage(logsPage+1)}>Next<ChevronRight/></button></div></>}</>}
function FeedbackTable({rows,loading,role,updating,onStatusChange}:{rows:any[];loading:boolean;role:Role;updating:string|null;onStatusChange:(id:string,status:string)=>void}){const feedbackTransitions:Record<string,string[]>={submitted:['acknowledged','resolved'],acknowledged:['resolved'],resolved:[]};return <section className="surface-card full-card"><div className="section-heading"><div><h2>Submitted feedback <span className="count-badge">{rows.length}</span></h2><p>Review model and workflow feedback from staff.</p></div></div><div className="table-wrap"><table><thead><tr><th>Submitted</th><th>Prediction</th><th>Category</th><th>Feedback</th><th>Status</th></tr></thead><tbody>{rows.map((row,i)=>{const id=String(row.id??row.feedback_id??'');const current=String(row.review_status??row.status??'submitted');const allowedNext=feedbackTransitions[current]||[];return <tr key={id||i}><td>{dateLabel(row.created_at)}</td><td>{String(row.prediction_id??'—')}</td><td>{String(row.category??row.feedback_type??'—').replaceAll('_',' ')}</td><td className="feedback-comment">{String(row.comments??row.feedback??'—')}</td><td>{role==='admin'&&id&&allowedNext.length?<select aria-label={`Update feedback ${id} status`} value={current} disabled={updating===id} onChange={e=>onStatusChange(id,e.target.value)}>{[current,...allowedNext].map(status=><option key={status} value={status}>{status.replaceAll('_',' ')}</option>)}</select>:<span className="status-pill status-pending">{current.replaceAll('_',' ')}</span>}</td></tr>})}</tbody></table>{loading&&<div className="table-loading"><div/><div/><div/></div>}{!loading&&!rows.length&&<EmptyState title="No feedback submitted" detail="Feedback will appear here when a staff member sends it." icon={MessageSquareText}/>}</div></section>}
function ReportPanel({data,title,icon:Icon}:{data:unknown;title:string;icon:React.ElementType}){return <section className="surface-card report-data"><div className="section-heading"><div><div className="eyebrow">MODEL OVERSIGHT</div><h2>{title}</h2></div><span className="section-icon"><Icon/></span></div>{data?<pre>{JSON.stringify(data,null,2)}</pre>:<EmptyState title="Report unavailable" detail="The report service did not return content." icon={FileChartColumn}/>}</section>}
function DataTable({title,rows,loading,columns}:{title:string;rows:any[];loading:boolean;columns:string[]}){return <section className="surface-card full-card"><div className="section-heading"><div><h2>{title}</h2><p>Records returned by the ReadmitAI service.</p></div></div><div className="table-wrap"><table><thead><tr>{columns.map(c=><th key={c}>{c.replaceAll('_',' ')}</th>)}</tr></thead><tbody>{rows.map((row,i)=><tr key={row.id||i}>{columns.map(c=><td key={c}>{String(row[c]??'—')}</td>)}</tr>)}</tbody></table>{!loading&&!rows.length&&<EmptyState title="No records found" detail="No records were returned for this view."/>}</div></section>}

function AdminPage({onToast}:{onToast:(v:string)=>void}) {const [tab,setTab]=useState('users');const [refresh,setRefresh]=useState(0);const endpoints:Record<string,string>={users:'/api/auth/users',models:'/api/model-versions',imports:'/api/data-import-jobs',audit:'/api/audit/events'};const {data,loading,error,reload}=useApiData<unknown>(endpoints[tab],refresh);const rows=asList<any>(data);const [auditSearch,setAuditSearch]=useState('');const visibleRows=tab==='audit'&&auditSearch.trim()?rows.filter(row=>['event_type','resource_type','resource_id','status'].some(key=>String(row[key]??'').toLowerCase().includes(auditSearch.trim().toLowerCase()))):rows;const [showCreate,setShowCreate]=useState(false);const [newUser,setNewUser]=useState({email:'',name:'',role:'clinician',password:''});const [busy,setBusy]=useState(false);async function createUser(e:React.FormEvent<HTMLFormElement>){e.preventDefault();setBusy(true);try{await api('/api/auth/users',{method:'POST',body:JSON.stringify(newUser)});setShowCreate(false);setNewUser({email:'',name:'',role:'clinician',password:''});setRefresh(refresh+1);onToast('Staff account created.')}catch(err){onToast(err instanceof Error?err.message:'Unable to create staff account.')}finally{setBusy(false)}}async function updateUser(id:string,kind:'status'|'role',value:string|boolean){try{await api(`/api/auth/users/${encodeURIComponent(id)}/${kind}`,{method:'PATCH',body:JSON.stringify(kind==='status'?{is_active:value}:{role:value})});setRefresh(refresh+1);onToast('Staff record updated.')}catch(err){onToast(err instanceof Error?err.message:'Unable to update staff record.')}}async function seed(){try{await api('/api/data-import-jobs/run-synthetic-seed',{method:'POST'});setRefresh(refresh+1);onToast('Synthetic seed job completed.')}catch(err){onToast(err instanceof Error?err.message:'Could not start seed job.')}}const columns:Record<string,string[]>={users:['name','email_normalized','role','is_active'],models:['model_name','version','status','created_at'],imports:['job_id','dataset_label','status','total_rows_read','submitted_at'],audit:['created_at','event_type','resource_type','resource_id','status']};return <><PageHeading eyebrow="SYSTEM MANAGEMENT" title="Admin console" description="Manage staff access, model versions, imports, and audit history." action={<button className="secondary-button" onClick={()=>setRefresh(refresh+1)}><Activity/>Refresh records</button>}/><div className="tab-list" role="tablist">{[['users','Staff users'],['models','Model versions'],['imports','Data import jobs'],['audit','Audit events']].map(([key,label])=><button role="tab" aria-selected={tab===key} className={tab===key?'tab-active':''} key={key} onClick={()=>setTab(key)}>{label}</button>)}</div><ErrorBanner error={error} retry={reload}/>{tab==='imports'&&<div className="admin-action-card surface-card"><div><span className="section-icon"><Sparkles/></span><h2>Seed synthetic data</h2><p>Run the backend’s synthetic seed job for development and evaluation.</p></div><button className="primary-button" onClick={seed}><Plus/>Run synthetic seed</button></div>}<section className="surface-card full-card"><div className="list-toolbar"><div><h2>{tab==='users'?'Staff directory':tab==='models'?'Model registry':tab==='imports'?'Import job history':'Audit event log'} <span className="count-badge">{rows.length}</span></h2><p>{tab==='users'?'Staff access is provisioned by administrators.':'Latest records returned by the service.'}</p></div>{tab==='audit'&&<label className="audit-search"><Search/><input aria-label="Search audit events" value={auditSearch} onChange={e=>setAuditSearch(e.target.value)} placeholder="Filter audit events"/></label>}{tab==='users'&&<button className="primary-button" onClick={()=>setShowCreate(true)}><Plus/>Add staff user</button>}{tab==='models'&&<button className="primary-button" onClick={()=>setShowCreate(true)}><Plus/>Register model</button>}</div><div className="table-wrap"><table><thead><tr>{(columns[tab]||[]).map(c=><th key={c}>{c.replaceAll('_',' ')}</th>)}{(tab==='users'||tab==='models')&&<th>Manage</th>}</tr></thead><tbody>{visibleRows.map((row:any,i:number)=><tr key={row.id||i}>{(columns[tab]||[]).map(c=><td key={c}>{c==='is_active'?<span className={`status-pill ${row[c]?'status-completed':'status-cancelled'}`}>{row[c]?'Active':'Inactive'}</span>:String(row[c]??'—')}</td>)}{tab==='users'&&<td><div className="admin-row-actions"><select aria-label={`Change role for ${row.email_normalized||row.email}`} value={row.role} onChange={e=>void updateUser(String(row.id), 'role',e.target.value)}>{['admin','clinician','care_team'].map(r=><option key={r}>{r}</option>)}</select><button className="small-action" onClick={()=>void updateUser(String(row.id),'status',!row.is_active)}>{row.is_active?'Deactivate':'Activate'}</button></div></td>}{tab==='models'&&<td><select aria-label={`Change lifecycle status for ${row.model_name||row.version}`} value={row.status||''} onChange={async e=>{try{await api(`/api/model-versions/${encodeURIComponent(String(row.id))}/status`,{method:'PATCH',body:JSON.stringify({status:e.target.value})});setRefresh(refresh+1);onToast('Model lifecycle updated.')}catch(err){onToast(err instanceof Error?err.message:'Unable to update model.')}}}><option value="" disabled>Change status…</option>{[row.status||'draft',...(modelTransitions[String(row.status||'draft')]||[])].filter((v,idx,arr)=>arr.indexOf(v)===idx).map(s=><option key={s} value={s}>{s}</option>)}</select></td>}</tr>)}</tbody></table>{loading&&<div className="table-loading"><div/><div/><div/></div>}{!loading&&!rows.length&&<EmptyState title="No records available" detail={error?'Records could not be loaded.':'The service has not returned records for this section.'} icon={tab==='audit'?ShieldCheck:Users}/>}</div></section>{showCreate&&<div className="modal-backdrop" onClick={()=>setShowCreate(false)}><section className="edit-modal" role="dialog" aria-modal="true" aria-labelledby="admin-modal-title" onClick={e=>e.stopPropagation()}><div className="drawer-head"><div><div className="eyebrow">ADMIN CONSOLE</div><h2 id="admin-modal-title">{tab==='users'?'Add staff user':'Register model version'}</h2></div><button className="icon-button" aria-label="Close" onClick={()=>setShowCreate(false)}><X/></button></div>{tab==='users'?<form className="stack-form" onSubmit={createUser}><label>Full name<input required value={newUser.name} onChange={e=>setNewUser({...newUser,name:e.target.value})}/></label><label>Work email<input type="email" required value={newUser.email} onChange={e=>setNewUser({...newUser,email:e.target.value})}/></label><label>Temporary password<input type="password" required minLength={8} autoComplete="new-password" value={newUser.password} onChange={e=>setNewUser({...newUser,password:e.target.value})}/><small>Use a unique temporary password and share it securely.</small></label><label>Role<select value={newUser.role} onChange={e=>setNewUser({...newUser,role:e.target.value})}>{['admin','clinician','care_team'].map(r=><option key={r}>{r}</option>)}</select></label><button className="primary-button" disabled={busy}>{busy?'Creating…':'Create staff account'}</button></form>:<RegisterModel onSaved={()=>{setShowCreate(false);setRefresh(refresh+1);onToast('Model version registered.')}} onToast={onToast}/>}</section></div>}</>}
function RegisterModel({onSaved,onToast}:{onSaved:()=>void;onToast:(v:string)=>void}){async function save(e:React.FormEvent<HTMLFormElement>){e.preventDefault();const f=new FormData(e.currentTarget);const notesVal=String(f.get('notes')||'').trim();try{await api('/api/model-versions',{method:'POST',body:JSON.stringify({model_name:f.get('model_name'),version:f.get('version'),status:f.get('status')||'draft',...(notesVal?{notes:notesVal}:{})})});onSaved()}catch(err){onToast(err instanceof Error?err.message:'Unable to register model.')}}return <form className="stack-form" onSubmit={save}><label>Model name<input name="model_name" defaultValue="readmission_model_calibrated" required/></label><label>Version<input name="version" placeholder="1.0.0" required/></label><label>Initial status<select name="status" defaultValue="draft"><option value="draft">draft</option><option value="active">active</option></select></label><label>Notes<textarea name="notes" rows={3} maxLength={500}/></label><button className="primary-button">Register model version</button></form>}
function AccessDenied(){return <div className="access-denied surface-card"><span className="denied-icon"><ShieldCheck/></span><div className="eyebrow">RESTRICTED WORKSPACE</div><h1>You don’t have access to this view.</h1><p>Your current staff role does not include permission to open this section. Contact your organization administrator if you believe this is a mistake.</p><Link href="/" className="primary-button">Return to overview <ArrowRight/></Link></div>}

function RepeatVisitAnalyticsPage(){
 const [startDate,setStartDate]=useState('');
 const [endDate,setEndDate]=useState('');
 const [condition,setCondition]=useState('');
 const [minVisits,setMinVisits]=useState('1');
 const [windowDays,setWindowDays]=useState('30');
 const [intStatus,setIntStatus]=useState('');
 const qs=new URLSearchParams({min_visits:minVisits||'1',readmission_window_days:windowDays||'30',limit:'50'});
 if(startDate)qs.set('start_date',startDate);
 if(endDate)qs.set('end_date',endDate);
 if(condition.trim())qs.set('condition',condition.trim());
 if(intStatus)qs.set('intervention_status',intStatus);
 const {data,loading,error,reload}=useApiData<Record<string,any>>(`/api/analytics/repeat-visit-overview?${qs.toString()}`);
 const rows=asList<any>(data?.patients);
 const freqDist=asList<any>(data?.visit_frequency_distribution);
 const repConds=asList<any>(data?.repeated_conditions);
 const gapBreak=asList<any>(data?.intervention_gap_breakdown);
 const readmBuckets=asList<any>(data?.readmission_timeline_buckets);
 const monthlyTrends=asList<any>(data?.visit_trends_by_month);

 return <>
  <PageHeading eyebrow="LONGITUDINAL ANALYTICS" title="Repeat-Visit Intelligence" description="Analyze multi-visit patient cohorts, recurring recorded conditions, care coordination timing gaps, and qualifying readmissions." action={<button className="secondary-button" onClick={reload}><Activity/>Refresh analytics</button>}/>
  <div className="notice-callout"><ShieldCheck/><span>{data?.notice||'Synthetic-data analytics only. Predictions are excluded from actual readmission counts.'}</span></div>
  <ErrorBanner error={error} retry={reload}/>

  <section className="surface-card full-card" style={{marginBottom:'18px'}}>
   <div className="filter-controls" style={{flexWrap:'wrap'}}>
    <label>Start date<input type="date" className="filter-select" value={startDate} onChange={e=>setStartDate(e.target.value)}/></label>
    <label>End date<input type="date" className="filter-select" value={endDate} onChange={e=>setEndDate(e.target.value)}/></label>
    <label>Condition<input placeholder="Filter condition…" className="filter-select" value={condition} onChange={e=>setCondition(e.target.value)}/></label>
    <label>Min visits<select className="filter-select" value={minVisits} onChange={e=>setMinVisits(e.target.value)}><option value="1">1+ visits</option><option value="2">2+ visits</option><option value="3">3+ visits</option></select></label>
    <label>Readmission window<select className="filter-select" value={windowDays} onChange={e=>setWindowDays(e.target.value)}><option value="30">30 days</option><option value="14">14 days</option><option value="7">7 days</option></select></label>
    <label>Intervention status<select className="filter-select" value={intStatus} onChange={e=>setIntStatus(e.target.value)}><option value="">All statuses</option><option value="pending">Pending</option><option value="in_progress">In progress</option><option value="completed">Completed</option><option value="unreachable">Unreachable</option></select></label>
   </div>
  </section>

  <div className="clinic-bento-grid">
   <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">COHORT</span></div><h3>{loading?'—':number(data?.patients_with_multiple_visits)} Repeat</h3><p>Patients with 2+ visits (of {loading?'—':number(data?.patients_with_visits)} with visits)</p></div>
   <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">VISITS</span></div><h3>{loading?'—':number(data?.total_subsequent_visits)} Subsequent</h3><p>{loading?'—':number(data?.total_visits_in_scope)} total visits in scope</p></div>
   <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">{windowDays}D READM</span></div><h3>{loading?'—':number(data?.confirmed_qualifying_readmissions)} Confirmed</h3><p>{loading?'—':number(data?.undetermined_encounters)} undetermined (missing dates)</p></div>
   <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index">GAPS</span></div><h3>{loading?'—':number(data?.patients_with_pending_intervention_gaps)} Patients</h3><p>Pending interventions before subsequent visit</p></div>
  </div>

  <div className="overview-grid">
   <section className="surface-card call-card">
    <div className="section-heading"><div><div className="eyebrow">VISIT FREQUENCY</div><h2>Repeat-visit distribution</h2></div></div>
    <div className="outcome-bars">{freqDist.map((f:any)=><OutcomeBar key={f.label} label={f.label} value={f.count} tint="blue"/>)}</div>
    <div className="section-heading" style={{marginTop:'20px'}}><div><div className="eyebrow">READMISSION TIMELINE</div><h2>Days from prior discharge</h2></div></div>
    <div className="outcome-bars">{readmBuckets.map((b:any)=><OutcomeBar key={b.bucket} label={b.bucket} value={b.count} tint="amber"/>)}</div>
   </section>

   <section className="surface-card actions-card">
    <div className="section-heading"><div><div className="eyebrow">CONDITIONS &amp; GAPS</div><h2>Recurring recorded conditions</h2></div></div>
    {repConds.length?<div className="outcome-bars">{repConds.map((c:any)=><OutcomeBar key={c.condition} label={c.condition} value={c.visit_count} tint="green"/>)}</div>:<EmptyState title="No repeated conditions" detail="No recurring disease_type values in this filter." icon={HeartPulse}/>}
    <div className="section-heading" style={{marginTop:'20px'}}><div><div className="eyebrow">INTERVENTION GAPS</div><h2>Coordination timing breakdown</h2></div></div>
    <div className="outcome-bars">{gapBreak.map((g:any)=><OutcomeBar key={g.category} label={String(g.category).replaceAll('_',' ')} value={g.count} tint="amber"/>)}</div>
   </section>
  </div>

  {monthlyTrends.length>0&&<section className="surface-card full-card" style={{marginTop:'18px'}}>
   <div className="section-heading"><div><div className="eyebrow">VISIT TRENDS</div><h2>Monthly visit volume</h2></div></div>
   <div className="histogram" style={{height:'140px'}}>{monthlyTrends.slice(-12).map((m:any)=><div className="histogram-col" key={m.month}><span>{m.visit_count}</span><i style={{height:`${Math.min(100,Math.max(12,m.visit_count*15))}%`}}/><small>{m.month}</small></div>)}</div>
  </section>}

  <section className="surface-card full-card" style={{marginTop:'18px'}}>
   <div className="section-heading"><div><div className="eyebrow">PATIENT DRILL-DOWN</div><h2>Patients matching filter <span className="count-badge">{loading?'…':data?.total_matching_patients??rows.length}</span></h2><p>Click any patient to open their Patient 360° &amp; Repeat-Visit Intelligence profile.</p></div></div>
   {rows.length?<div className="table-wrap" style={{marginTop:'12px'}}><table><thead><tr><th>Patient</th><th>Total visits</th><th>Subsequent</th><th>{windowDays}d readmissions</th><th>Top condition</th><th>Pending gaps</th><th>Latest risk</th><th>Action</th></tr></thead><tbody>{rows.map((r:any)=><tr key={r.patient_id}><td><Link className="patient-link" href={`/patients/${encodeURIComponent(r.patient_id)}`}>{r.patient_name||r.patient_id}</Link><small className="table-sub">{r.patient_id}</small></td><td><b>{r.total_visits}</b></td><td>{r.subsequent_visits}</td><td>{r.qualifying_readmissions}</td><td>{r.most_common_condition||'—'}</td><td>{r.pending_before_subsequent_visit}</td><td><RiskMeter value={r.latest_risk_probability}/></td><td><Link className="small-action" href={`/patients/${encodeURIComponent(r.patient_id)}`}>Open 360°</Link></td></tr>)}</tbody></table></div>:<EmptyState title="No patients match the selected filters" detail="Adjust date range, condition, or minimum visit count." icon={Users}/>}
  </section>
 </>;
}
