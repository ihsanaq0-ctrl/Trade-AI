import { BrowserRouter as Router, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { Suspense, lazy, useEffect, useState, useCallback } from 'react'
import { supabase } from './supabase'
import Sidebar from './components/Sidebar'
import Navbar from './components/Navbar'
import ErrorBoundary from './components/ErrorBoundary'
import Dashboard from './pages/Dashboard'
import Markets from './pages/Markets'
import Bot from './pages/Bot'
import Analytics from './pages/Analytics'
import Accounts from './pages/Accounts'
import Settings from './pages/Settings'
import Profile from './pages/Profile'
import Pricing from './pages/Pricing'
import Login from './pages/Login'
import ResetPassword from './pages/ResetPassword'
import ConnectionBanner from './components/ConnectionBanner'
import { ToastProvider } from './components/Toast'
import api from './api'
import './index.css'

// Big-firm isolation: Operations Console lives in a separate lazy-loaded chunk
// so regular users' browsers never download admin console UI code.
const Admin = lazy(() => import('./pages/Admin'))

function ProtectedRoute({ session, children }) {
  if (!session) {
    return <Navigate to="/login" replace />
  }
  return children
}

function AdminRoute({ session, isOwner, planLoaded, children }) {
  if (!session) return <Navigate to="/login" replace />
  if (!planLoaded) return null
  if (!isOwner) return <Navigate to="/dashboard" replace />
  return children
}

// Clear stale unscoped or cross-user browser localStorage whenever user ID switches
function syncUserLocalStorage(userId) {
  try {
    const prevUid = localStorage.getItem('tradeai_active_uid')
    if (prevUid && userId && prevUid !== userId) {
      localStorage.removeItem('trade_profile_name')
      localStorage.removeItem('favPairs')
      localStorage.removeItem('trade_bot_risk_defaults')
    }
    if (userId) {
      localStorage.setItem('tradeai_active_uid', userId)
    } else {
      localStorage.removeItem('tradeai_active_uid')
      localStorage.removeItem('trade_profile_name')
      localStorage.removeItem('favPairs')
      localStorage.removeItem('finance_market_api_key')
      localStorage.removeItem('finance_market_provider')
    }
  } catch {
    // ignore storage errors
  }
}

function Layout() {
  const location = useLocation()
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(true)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [userPlan, setUserPlan] = useState('free')
  const [isOwner, setIsOwner] = useState(false)
  const [planLoaded, setPlanLoaded] = useState(false)
  const [suspendedState, setSuspendedState] = useState({ suspended: false, reason: '' })
  const [isPasswordRecovery, setIsPasswordRecovery] = useState(() => {
    const hash = typeof window !== 'undefined' ? window.location.hash || '' : ''
    return hash.includes('type=recovery')
  })

  const isAuthPage = location.pathname === '/login' || location.pathname === '/reset-password'

  const fetchUserPlan = useCallback(async (activeSession) => {
    if (!activeSession?.access_token) {
      setUserPlan('free')
      setIsOwner(false)
      setSuspendedState({ suspended: false, reason: '' })
      setPlanLoaded(true)
      return
    }
    try {
      const res = await api.get('/api/payments/license', {
        headers: { Authorization: `Bearer ${activeSession.access_token}` },
      })
      setUserPlan((res?.plan || 'free').toLowerCase())
      setIsOwner(Boolean(res?.is_owner))
      setSuspendedState({
        suspended: Boolean(res?.suspended),
        reason: res?.suspended_reason || '',
      })
    } catch {
      setUserPlan('free')
      setIsOwner(false)
      setSuspendedState({ suspended: false, reason: '' })
    } finally {
      setPlanLoaded(true)
    }
  }, [])

  useEffect(() => {
    supabase.auth.getSession().then(({ data: { session: activeSession } }) => {
      syncUserLocalStorage(activeSession?.user?.id || null)
      setSession(activeSession || null)
      setLoading(false)
      fetchUserPlan(activeSession)
    }).catch((err) => {
      console.error('Session retrieval error:', err)
      setSession(null)
      setPlanLoaded(true)
      setLoading(false)
    })

    const { data: { subscription } } = supabase.auth.onAuthStateChange((event, newSession) => {
      if (event === 'PASSWORD_RECOVERY') {
        setIsPasswordRecovery(true)
      }
      syncUserLocalStorage(newSession?.user?.id || null)
      setSession(newSession || null)
      fetchUserPlan(newSession)
    })

    return () => subscription.unsubscribe()
  }, [fetchUserPlan])

  if (loading) {
    return (
      <div style={{
        display: 'flex', alignItems: 'center',
        justifyContent: 'center', height: '100vh',
        background: '#0c0e15', flexDirection: 'column', gap: '16px',
      }}>
        <div style={{
          width: '44px', height: '44px',
          background: 'linear-gradient(135deg, #3b5bf5, #8b5cf6)',
          borderRadius: '12px', animation: 'pulseGlow 1.5s infinite',
        }} />
        <p style={{ color: '#94a3b8', fontSize: '13px', fontWeight: 500 }}>Loading Trading Platform...</p>
      </div>
    )
  }

  if (isPasswordRecovery && location.pathname !== '/reset-password') {
    return <Navigate to="/reset-password" replace />
  }

  if (session && suspendedState.suspended) {
    return (
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        minHeight: '100vh', background: '#0c0e15', padding: '24px', color: '#e2e8f0',
      }}>
        <div style={{
          maxWidth: '460px', width: '100%', background: '#111827',
          border: '1px solid rgba(244, 63, 94, 0.35)', borderRadius: '16px',
          padding: '28px', textAlign: 'center',
        }}>
          <h2 style={{ margin: '0 0 10px 0', color: '#fda4af', fontSize: '20px' }}>Account Suspended</h2>
          <p style={{ margin: '0 0 20px 0', color: '#94a3b8', fontSize: '13.5px', lineHeight: '1.6' }}>
            {suspendedState.reason || 'Your account access has been suspended by platform administration.'}
          </p>
          <button
            type="button"
            onClick={() => supabase.auth.signOut()}
            style={{
              padding: '10px 20px', borderRadius: '10px', border: 'none',
              background: '#e11d48', color: '#ffffff', fontWeight: 600,
              fontSize: '13px', cursor: 'pointer',
            }}
          >
            Sign Out
          </button>
        </div>
      </div>
    )
  }

  const uidKey = session?.user?.id || 'guest'

  return (
    <div style={{ display: 'flex', height: '100vh', background: '#0c0e15', overflow: 'hidden' }}>
      {!isAuthPage && session && (
        <Sidebar
          key={`sidebar-${uidKey}`}
          session={session}
          userPlan={userPlan}
          isOwner={isOwner}
          mobileOpen={mobileOpen}
          onCloseMobile={() => setMobileOpen(false)}
        />
      )}

      <div style={{
        flex: 1,
        overflow: 'auto',
        display: 'flex',
        flexDirection: 'column',
        minWidth: 0,
      }}>
        {!isAuthPage && session && (
          <>
            <Navbar
              key={`navbar-${uidKey}`}
              session={session}
              userPlan={userPlan}
              onToggleMobileSidebar={() => setMobileOpen(!mobileOpen)}
            />
            <ConnectionBanner key={`conn-${uidKey}`} />
          </>
        )}

        <Routes>
          <Route path="/" element={<Navigate to={session ? '/dashboard' : '/login'} replace />} />
          <Route path="/login" element={!session ? <Login /> : <Navigate to="/dashboard" replace />} />
          <Route path="/reset-password" element={<ResetPassword session={session} onComplete={() => setIsPasswordRecovery(false)} />} />

          <Route path="/dashboard" element={<ProtectedRoute session={session}><Dashboard key={uidKey} session={session} /></ProtectedRoute>} />
          <Route path="/markets" element={<ProtectedRoute session={session}><Markets key={uidKey} session={session} /></ProtectedRoute>} />
          <Route path="/bot" element={<ProtectedRoute session={session}><Bot key={uidKey} session={session} userPlan={userPlan} /></ProtectedRoute>} />
          <Route path="/analytics" element={<ProtectedRoute session={session}><Analytics key={uidKey} session={session} /></ProtectedRoute>} />
          <Route path="/accounts" element={<ProtectedRoute session={session}><Accounts key={uidKey} session={session} /></ProtectedRoute>} />
          <Route path="/settings" element={<ProtectedRoute session={session}><Settings key={uidKey} session={session} /></ProtectedRoute>} />
          <Route path="/profile" element={<ProtectedRoute session={session}><Profile key={uidKey} session={session} userPlan={userPlan} /></ProtectedRoute>} />
          <Route path="/pricing" element={<ProtectedRoute session={session}><Pricing key={uidKey} session={session} userPlan={userPlan} isOwner={isOwner} onPlanUpdated={() => fetchUserPlan(session)} /></ProtectedRoute>} />
          <Route
            path="/ops-console"
            element={(
              <AdminRoute session={session} isOwner={isOwner} planLoaded={planLoaded}>
                <Suspense fallback={<div style={{ padding: 32, color: '#94a3b8' }}>Loading Operations Console...</div>}>
                  <Admin key={uidKey} session={session} />
                </Suspense>
              </AdminRoute>
            )}
          />
          <Route path="/admin" element={<Navigate to={isOwner ? '/ops-console' : '/dashboard'} replace />} />

          <Route path="*" element={<Navigate to={session ? '/dashboard' : '/login'} replace />} />
        </Routes>
      </div>
    </div>
  )
}

function App() {
  return (
    <ErrorBoundary>
      <ToastProvider>
        <Router>
          <Layout />
        </Router>
      </ToastProvider>
    </ErrorBoundary>
  )
}

export default App
