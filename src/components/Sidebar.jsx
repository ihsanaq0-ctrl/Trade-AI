import { useState } from 'react'
import { NavLink, Link, useLocation } from 'react-router-dom'
import {
  LayoutDashboard, Briefcase, TrendingUp,
  BarChart2, Sparkles, HelpCircle, ShieldCheck,
  Settings, LogOut, X, Crown, ArrowUpRight
} from 'lucide-react'
import { useLogout } from '../hooks/useLogout'

const primaryNav = [
  { path: '/dashboard', icon: LayoutDashboard, label: 'Dashboard' },
  { path: '/accounts', icon: Briefcase, label: 'Broker Accounts' },
  { path: '/markets', icon: TrendingUp, label: 'Markets' },
  { path: '/analytics', icon: BarChart2, label: 'Analytics' },
  { path: '/bot', icon: Sparkles, label: 'AI Bots' },
  { path: '/pricing', icon: Crown, label: 'Plans & Upgrade' },
]

export default function Sidebar({ session, userPlan = 'free', isOwner = false, mobileOpen, onCloseMobile }) {
  const location = useLocation()
  const handleLogout = useLogout(session)
  const [showHelpModal, setShowHelpModal] = useState(false)

  const navItems = isOwner
    ? [...primaryNav, { path: '/ops-console', icon: ShieldCheck, label: 'Ops Console' }]
    : primaryNav

  const plan = (userPlan || 'free').toLowerCase()
  const planMeta = plan === 'elite'
    ? {
        title: 'ELITE VIP',
        desc: 'All AI desks & unlimited bots unlocked',
        color: '#f59e0b',
        bg: 'linear-gradient(135deg, rgba(245, 158, 11, 0.12), rgba(234, 88, 12, 0.08))',
        border: 'rgba(245, 158, 11, 0.35)',
        cta: 'View Plan'
      }
    : plan === 'pro'
    ? {
        title: 'PRO TRADER',
        desc: 'PipStep Reversal EA & 3 bots unlocked',
        color: '#00d4ff',
        bg: 'linear-gradient(135deg, rgba(0, 212, 255, 0.12), rgba(59, 91, 245, 0.08))',
        border: 'rgba(0, 212, 255, 0.35)',
        cta: 'Manage Plan'
      }
    : {
        title: 'FREE PLAN',
        desc: '1 active bot · Upgrade to unlock PipStep EA',
        color: '#10b981',
        bg: 'linear-gradient(135deg, rgba(16, 185, 129, 0.08), rgba(59, 91, 245, 0.08))',
        border: 'rgba(59, 91, 245, 0.3)',
        cta: 'Upgrade to Pro'
      }

  return (
    <>
      {mobileOpen && (
        <div
          onClick={onCloseMobile}
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(0,0,0,0.6)',
            backdropFilter: 'blur(3px)',
            zIndex: 90
          }}
        />
      )}

      <aside
        className={`sidebar-container ${mobileOpen ? 'mobile-open' : ''}`}
        style={{
          width: '240px',
          height: '100vh',
          background: '#0c0e15',
          borderRight: '1px solid #1c2233',
          display: 'flex',
          flexDirection: 'column',
          flexShrink: 0,
          position: 'sticky',
          top: 0,
          zIndex: 100,
          overflowY: 'auto'
        }}
      >
        {/* Brand Header */}
        <div style={{
          padding: '24px 20px 20px 20px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <div style={{
              width: '32px',
              height: '32px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              position: 'relative'
            }}>
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none">
                <path d="M12 3L2 21H22L12 3Z" fill="#f8fafc" />
                <path d="M12 8L5.5 19.5H18.5L12 8Z" fill="#3b5bf5" />
              </svg>
            </div>
            <div>
              <div style={{
                fontWeight: '800',
                fontSize: '17px',
                color: '#ffffff',
                letterSpacing: '-0.3px',
                lineHeight: 1.1
              }}>
                Trade-AI
              </div>
              <div style={{
                fontSize: '9px',
                fontWeight: '700',
                color: '#3b5bf5',
                letterSpacing: '1.2px',
                marginTop: '1px'
              }}>
                TRADING PLATFORM
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            className="mobile-close-btn"
            style={{
              display: 'none',
              background: 'none',
              border: 'none',
              color: '#94a3b8',
              cursor: 'pointer'
            }}
            aria-label="Close sidebar"
          >
            <X size={20} />
          </button>
        </div>

        {/* Navigation Menu */}
        <nav style={{ flex: 1, padding: '10px 14px', display: 'flex', flexDirection: 'column', gap: '3px' }}>
          {navItems.map(({ path, icon: Icon, label }) => {
            const isCurrent = location.pathname === path.split('?')[0] && (
              !path.includes('?') || location.search === path.substring(path.indexOf('?'))
            )

            return (
              <NavLink
                key={path}
                to={path}
                onClick={onCloseMobile}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '12px',
                  padding: '9px 14px',
                  borderRadius: '12px',
                  textDecoration: 'none',
                  color: isCurrent ? '#ffffff' : '#8590a6',
                  background: isCurrent
                    ? 'linear-gradient(135deg, #3b5bf5, #4f46e5)'
                    : 'transparent',
                  fontWeight: isCurrent ? '600' : '500',
                  fontSize: '13px',
                  boxShadow: isCurrent ? '0 4px 14px rgba(59, 91, 245, 0.35)' : 'none',
                  transition: 'all 0.15s ease'
                }}
                onMouseEnter={(e) => {
                  if (!isCurrent) {
                    e.currentTarget.style.color = '#ffffff'
                    e.currentTarget.style.background = 'rgba(255, 255, 255, 0.04)'
                  }
                }}
                onMouseLeave={(e) => {
                  if (!isCurrent) {
                    e.currentTarget.style.color = '#8590a6'
                    e.currentTarget.style.background = 'transparent'
                  }
                }}
              >
                <Icon size={17} strokeWidth={isCurrent ? 2.3 : 1.8} />
                <span>{label}</span>
              </NavLink>
            )
          })}
        </nav>

        {/* Clickable Dynamic Plan Badge Card */}
        <div style={{ padding: '0 14px', marginBottom: '14px' }}>
          <Link
            to="/pricing?plan=pro"
            onClick={onCloseMobile}
            style={{
              display: 'block',
              textDecoration: 'none',
              background: planMeta.bg,
              border: `1px solid ${planMeta.border}`,
              borderRadius: '12px',
              padding: '14px 16px',
              cursor: 'pointer',
              transition: 'transform 0.15s ease, border-color 0.15s ease'
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.transform = 'translateY(-1px)'
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.transform = 'translateY(0)'
            }}
          >
            <div style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: '4px'
            }}>
              <span style={{
                fontSize: '11px',
                color: planMeta.color,
                fontWeight: '800',
                letterSpacing: '0.5px'
              }}>
                {planMeta.title}
              </span>
              <ArrowUpRight size={13} color={planMeta.color} />
            </div>
            <div style={{
              fontSize: '11.5px',
              color: '#94a3b8',
              lineHeight: 1.4,
              marginBottom: '8px'
            }}>
              {planMeta.desc}
            </div>
            <div style={{
              display: 'inline-block',
              fontSize: '11px',
              fontWeight: 700,
              color: '#ffffff',
              background: plan === 'free' ? '#3b5bf5' : 'rgba(255,255,255,0.08)',
              padding: '4px 10px',
              borderRadius: '6px'
            }}>
              {planMeta.cta} →
            </div>
          </Link>
        </div>

        {/* Bottom Auxiliary Links */}
        <div style={{
          padding: '12px 14px 20px 14px',
          borderTop: '1px solid #1c2233',
          display: 'flex',
          flexDirection: 'column',
          gap: '2px'
        }}>
          <button
            type="button"
            onClick={() => setShowHelpModal(true)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '12px',
              padding: '8px 14px',
              borderRadius: '10px',
              border: 'none',
              background: 'transparent',
              color: '#8590a6',
              fontSize: '13px',
              fontWeight: '500',
              cursor: 'pointer',
              textAlign: 'left'
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.color = '#ffffff'
              e.currentTarget.style.background = 'rgba(255, 255, 255, 0.04)'
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.color = '#8590a6'
              e.currentTarget.style.background = 'transparent'
            }}
          >
            <HelpCircle size={16} />
            <span>Help &amp; Quick Guide</span>
          </button>

          <NavLink
            to="/settings"
            onClick={onCloseMobile}
            style={({ isActive }) => ({
              display: 'flex',
              alignItems: 'center',
              gap: '12px',
              padding: '8px 14px',
              borderRadius: '10px',
              textDecoration: 'none',
              color: isActive ? '#ffffff' : '#8590a6',
              background: isActive ? 'rgba(59, 91, 245, 0.15)' : 'transparent',
              fontSize: '13px',
              fontWeight: '500'
            })}
          >
            <Settings size={16} />
            <span>Settings</span>
          </NavLink>

          <button
            type="button"
            onClick={handleLogout}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '12px',
              padding: '8px 14px',
              borderRadius: '10px',
              border: 'none',
              background: 'transparent',
              color: '#f43f5e',
              fontSize: '13px',
              fontWeight: '500',
              cursor: 'pointer',
              textAlign: 'left',
              marginTop: '4px'
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = 'rgba(244, 63, 94, 0.08)'
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'transparent'
            }}
          >
            <LogOut size={16} />
            <span>Logout</span>
          </button>
        </div>
      </aside>

      {/* Quick Help Modal */}
      {showHelpModal && (
        <div
          onClick={() => setShowHelpModal(false)}
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(0,0,0,0.68)',
            backdropFilter: 'blur(4px)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '16px',
            zIndex: 9999
          }}
        >
          <div
            onClick={e => e.stopPropagation()}
            style={{
              width: '100%',
              maxWidth: '480px',
              background: '#131722',
              border: '1px solid #252d43',
              borderRadius: '16px',
              padding: '24px',
              color: '#f8fafc',
              boxShadow: '0 24px 48px rgba(0,0,0,0.6)'
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <HelpCircle size={18} color="#3b5bf5" />
                <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 700 }}>Trade-AI Quick Start Guide</h3>
              </div>
              <button
                type="button"
                onClick={() => setShowHelpModal(false)}
                style={{ background: 'none', border: 'none', color: '#64748b', cursor: 'pointer' }}
              >
                <X size={18} />
              </button>
            </div>
            <ol style={{ margin: 0, paddingLeft: '18px', color: '#cbd5e1', fontSize: '13px', lineHeight: 1.7 }}>
              <li>Open MetaTrader 5 Desktop and log into your broker account.</li>
              <li>Enable <strong>Algo Trading</strong> in the MT5 toolbar (<code>Ctrl+E</code>) so bots can place orders.</li>
              <li>Go to <strong>Broker Accounts</strong> in this app, register the matching login/server, and click <strong>Connect</strong>.</li>
              <li>Open <strong>AI Bots</strong> to configure pairs, risk limits, and start strategies, or use <strong>Markets</strong> for manual execution.</li>
            </ol>
          </div>
        </div>
      )}
    </>
  )
}
