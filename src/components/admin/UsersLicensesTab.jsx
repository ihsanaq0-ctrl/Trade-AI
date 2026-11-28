import React, { useState, useEffect, useCallback } from 'react'
import { Search, Key, Ban, CheckCircle, Copy, XCircle } from 'lucide-react'
import api from '../../api'
import { useToast } from '../../hooks/useToast'
import { S } from './adminStyles'

export default function UsersLicensesTab({ headers, currentUserId, onRefreshOverview }) {
  const toast = useToast()

  // Users pagination & filters
  const [users, setUsers] = useState([])
  const [usersTotal, setUsersTotal] = useState(0)
  const [userPage, setUserPage] = useState(1)
  const [search, setSearch] = useState('')
  const [planFilter, setPlanFilter] = useState('')
  const [suspendedFilter, setSuspendedFilter] = useState('')
  const [loadingUsers, setLoadingUsers] = useState(true)

  // Licenses pagination & issuer
  const [licenses, setLicenses] = useState([])
  const [licensesTotal, setLicensesTotal] = useState(0)
  const [licPage, setLicPage] = useState(1)
  const [licEmail, setLicEmail] = useState('')
  const [licPlan, setLicPlan] = useState('pro')
  const [licReason, setLicReason] = useState('')
  const [issuing, setIssuing] = useState(false)
  const [issuedKey, setIssuedKey] = useState('')

  const loadUsers = useCallback(async () => {
    setLoadingUsers(true)
    try {
      const qs = new URLSearchParams({
        page: String(userPage),
        page_size: '20',
        search: search.trim(),
        plan: planFilter,
        suspended: suspendedFilter,
      })
      const res = await api.get(`/api/admin/users?${qs.toString()}`, { headers })
      setUsers(Array.isArray(res?.items) ? res.items : [])
      setUsersTotal(Number(res?.total || 0))
    } catch (e) {
      toast.error(`Failed loading users: ${e.message}`)
    } finally {
      setLoadingUsers(false)
    }
  }, [headers, userPage, search, planFilter, suspendedFilter, toast])

  const loadLicenses = useCallback(async () => {
    try {
      const qs = new URLSearchParams({ page: String(licPage), page_size: '15' })
      const res = await api.get(`/api/admin/licenses?${qs.toString()}`, { headers })
      setLicenses(Array.isArray(res?.items) ? res.items : [])
      setLicensesTotal(Number(res?.total || 0))
    } catch (e) {
      toast.error(`Failed loading licenses: ${e.message}`)
    }
  }, [headers, licPage, toast])

  useEffect(() => {
    loadUsers()
  }, [loadUsers])

  useEffect(() => {
    loadLicenses()
  }, [loadLicenses])

  const handlePlanChange = async (u, nextPlan) => {
    if (nextPlan === u.plan) return
    const reason = window.prompt(`Reason for changing ${u.email || u.id} to ${nextPlan.toUpperCase()}:`, 'Admin plan update')
    if (reason === null) return
    try {
      await api.fetch(`/api/admin/users/${u.id}/plan`, {
        method: 'PATCH',
        headers,
        body: JSON.stringify({ plan: nextPlan, reason }),
      })
      toast.success(`Updated ${u.email || u.id} to ${nextPlan.toUpperCase()}`)
      await Promise.all([loadUsers(), onRefreshOverview()])
    } catch (e) {
      toast.error(e.message)
    }
  }

  const handleRoleChange = async (u, nextRole) => {
    if (nextRole === (u.role || 'user')) return
    const reason = window.prompt(`Reason for changing role of ${u.email || u.id} to ${nextRole}:`, 'Admin RBAC change')
    if (reason === null) return
    try {
      await api.fetch(`/api/admin/users/${u.id}/role`, {
        method: 'PATCH',
        headers,
        body: JSON.stringify({ role: nextRole, reason }),
      })
      toast.success(`Role updated for ${u.email || u.id}`)
      await loadUsers()
    } catch (e) {
      toast.error(e.message)
    }
  }

  const handleToggleSuspend = async (u) => {
    const nextSuspended = !u.is_suspended
    const reason = window.prompt(
      nextSuspended ? `Suspend ${u.email || u.id}? Enter suspension reason:` : `Reinstate ${u.email || u.id}? Enter note:`,
      nextSuspended ? 'Policy / risk review suspension' : 'Account reinstated'
    )
    if (reason === null) return
    try {
      const res = await api.fetch(`/api/admin/users/${u.id}/suspend`, {
        method: 'PATCH',
        headers,
        body: JSON.stringify({ suspended: nextSuspended, reason }),
      })
      toast.success(
        nextSuspended
          ? `Suspended user (stopped ${res.stopped_bots || 0} active bots)`
          : 'User reinstated'
      )
      await Promise.all([loadUsers(), onRefreshOverview()])
    } catch (e) {
      toast.error(e.message)
    }
  }

  const handleIssueLicense = async (e) => {
    e.preventDefault()
    setIssuing(true)
    setIssuedKey('')
    try {
      const res = await api.post(
        '/api/admin/licenses/issue',
        {
          plan: licPlan,
          target_email: licEmail.trim(),
          reason: licReason.trim() || 'Ops Console license grant',
        },
        { headers }
      )
      setIssuedKey(res.license_key)
      toast.success(`Issued ${res.plan.toUpperCase()} license key`)
      setLicReason('')
      await Promise.all([loadLicenses(), loadUsers(), onRefreshOverview()])
    } catch (err) {
      toast.error(err.message)
    } finally {
      setIssuing(false)
    }
  }

  const handleRevokeLicense = async (sub) => {
    if (!window.confirm(`Revoke license ${sub.gumroad_license_key} for ${sub.owner_email}?`)) return
    try {
      await api.post(`/api/admin/licenses/${sub.id}/revoke`, { reason: 'Revoked from Ops Console' }, { headers })
      toast.success('License revoked')
      await Promise.all([loadLicenses(), loadUsers(), onRefreshOverview()])
    } catch (e) {
      toast.error(e.message)
    }
  }

  const userPages = Math.max(1, Math.ceil(usersTotal / 20))
  const licPages = Math.max(1, Math.ceil(licensesTotal / 15))

  return (
    <div>
      {/* Users Directory */}
      <div style={S.card}>
        <div style={S.headerRow}>
          <div>
            <h2 style={S.cardTitle}>Customer Directory & Access Control</h2>
            <p style={{ ...S.cardHint, marginBottom: 0 }}>
              Server-paginated lookup built for millions of accounts. Changes invalidate user RBAC caches immediately.
            </p>
          </div>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
            <div style={{ position: 'relative' }}>
              <Search size={14} color="#6b7a8d" style={{ position: 'absolute', left: 10, top: 10 }} />
              <input
                style={{ ...S.input, paddingLeft: '30px', width: '210px' }}
                placeholder="Search email or name..."
                value={search}
                onChange={e => { setSearch(e.target.value); setUserPage(1) }}
              />
            </div>
            <select style={S.select} value={planFilter} onChange={e => { setPlanFilter(e.target.value); setUserPage(1) }}>
              <option value="">All Plans</option>
              <option value="free">Free</option>
              <option value="pro">Pro</option>
              <option value="elite">Elite</option>
            </select>
            <select style={S.select} value={suspendedFilter} onChange={e => { setSuspendedFilter(e.target.value); setUserPage(1) }}>
              <option value="">All Status</option>
              <option value="false">Active Only</option>
              <option value="true">Suspended Only</option>
            </select>
          </div>
        </div>

        <div style={S.tableWrap}>
          <table style={S.table}>
            <thead>
              <tr>
                <th style={S.th}>User</th>
                <th style={S.th}>Plan</th>
                <th style={S.th}>Role</th>
                <th style={S.th}>Status</th>
                <th style={S.th}>Joined</th>
                <th style={S.th}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loadingUsers ? (
                <tr><td colSpan={6} style={S.td}>Loading users...</td></tr>
              ) : users.length === 0 ? (
                <tr><td colSpan={6} style={S.td}>No matching accounts found.</td></tr>
              ) : users.map(u => {
                const isSelf = u.id === currentUserId
                const isSuspended = Boolean(u.is_suspended)
                return (
                  <tr key={u.id}>
                    <td style={S.td}>
                      <div style={{ fontWeight: 600, color: '#f8fafc' }}>{u.email || 'No email'}</div>
                      <div style={{ fontSize: 11, color: '#6b7a8d' }}>{u.name || '—'} · <code>{String(u.id).slice(0, 8)}</code></div>
                    </td>
                    <td style={S.td}>
                      <select
                        style={S.select}
                        value={(u.plan || 'free').toLowerCase()}
                        onChange={e => handlePlanChange(u, e.target.value)}
                      >
                        <option value="free">free</option>
                        <option value="pro">pro</option>
                        <option value="elite">elite</option>
                      </select>
                    </td>
                    <td style={S.td}>
                      <select
                        style={S.select}
                        value={(u.role || 'user').toLowerCase()}
                        disabled={isSelf}
                        onChange={e => handleRoleChange(u, e.target.value)}
                      >
                        <option value="user">user</option>
                        <option value="admin">admin</option>
                        <option value="superadmin">superadmin</option>
                      </select>
                    </td>
                    <td style={S.td}>
                      {isSuspended ? (
                        <span style={S.tag('rgba(244, 63, 94, 0.16)', '#fda4af')} title={u.suspended_reason || ''}>
                          Suspended
                        </span>
                      ) : (
                        <span style={S.tag('rgba(16, 185, 129, 0.16)', '#34d399')}>Active</span>
                      )}
                    </td>
                    <td style={{ ...S.td, color: '#6b7a8d', fontSize: 12, whiteSpace: 'nowrap' }}>
                      {u.created_at ? new Date(u.created_at).toLocaleDateString() : '—'}
                    </td>
                    <td style={S.td}>
                      <div style={{ display: 'flex', gap: '6px' }}>
                        <button
                          type="button"
                          style={S.secondaryBtn}
                          onClick={() => setLicEmail(u.email || '')}
                          title="Prefill license form"
                        >
                          <Key size={12} /> Key
                        </button>
                        {!isSelf && (
                          <button
                            type="button"
                            style={isSuspended ? S.successBtn : S.dangerBtn}
                            onClick={() => handleToggleSuspend(u)}
                          >
                            {isSuspended ? <CheckCircle size={12} /> : <Ban size={12} />}
                            {isSuspended ? 'Reinstate' : 'Suspend'}
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>

        <div style={S.paginationRow}>
          <span>Showing {users.length} of {usersTotal.toLocaleString()} accounts (Page {userPage} / {userPages})</span>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button type="button" style={S.secondaryBtn} disabled={userPage <= 1} onClick={() => setUserPage(p => Math.max(1, p - 1))}>Prev</button>
            <button type="button" style={S.secondaryBtn} disabled={userPage >= userPages} onClick={() => setUserPage(p => Math.min(userPages, p + 1))}>Next</button>
          </div>
        </div>
      </div>

      {/* License Key Issuer & Subscriptions */}
      <div style={S.card}>
        <h2 style={S.cardTitle}><Key size={16} color="#00d4ff" /> Issue & Manage Subscription Licenses</h2>
        <p style={S.cardHint}>Generate Pro/Elite license keys directly or revoke existing Gumroad / admin-issued subscriptions.</p>

        <form onSubmit={handleIssueLicense} style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', marginBottom: '16px', alignItems: 'center' }}>
          <input
            style={{ ...S.input, maxWidth: '250px' }}
            placeholder="Target customer email (blank = self)"
            value={licEmail}
            onChange={e => setLicEmail(e.target.value)}
          />
          <select style={S.select} value={licPlan} onChange={e => setLicPlan(e.target.value)}>
            <option value="pro">Pro Trader</option>
            <option value="elite">Elite VIP</option>
          </select>
          <input
            style={{ ...S.input, maxWidth: '240px' }}
            placeholder="Audit reason (optional)"
            value={licReason}
            onChange={e => setLicReason(e.target.value)}
          />
          <button type="submit" style={S.primaryBtn} disabled={issuing}>
            <Key size={14} /> {issuing ? 'Issuing...' : 'Generate License Key'}
          </button>
        </form>

        {issuedKey && (
          <div style={{
            padding: '10px 14px',
            borderRadius: '10px',
            background: 'rgba(16, 185, 129, 0.1)',
            border: '1px solid rgba(16, 185, 129, 0.3)',
            marginBottom: '16px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '10px',
          }}>
            <span style={{ fontSize: 13 }}>
              Issued Key: <strong style={{ color: '#34d399', fontFamily: 'monospace' }}>{issuedKey}</strong>
            </span>
            <button
              type="button"
              style={S.secondaryBtn}
              onClick={() => { navigator.clipboard.writeText(issuedKey); toast.success('Copied key') }}
            >
              <Copy size={13} /> Copy
            </button>
          </div>
        )}

        <div style={S.tableWrap}>
          <table style={S.table}>
            <thead>
              <tr>
                <th style={S.th}>Customer</th>
                <th style={S.th}>License Key</th>
                <th style={S.th}>Plan</th>
                <th style={S.th}>Status</th>
                <th style={S.th}>Created</th>
                <th style={S.th}>Action</th>
              </tr>
            </thead>
            <tbody>
              {licenses.length === 0 ? (
                <tr><td colSpan={6} style={S.td}>No subscription records yet.</td></tr>
              ) : licenses.map(sub => (
                <tr key={sub.id}>
                  <td style={S.td}>{sub.owner_email}</td>
                  <td style={S.td}><code style={{ color: '#e2e8f0' }}>{sub.gumroad_license_key}</code></td>
                  <td style={S.td}><span style={S.tag('#1e2d3d', '#38bdf8')}>{String(sub.plan || '').toUpperCase()}</span></td>
                  <td style={S.td}>
                    <span style={S.tag(
                      sub.status === 'active' ? 'rgba(16, 185, 129, 0.16)' : 'rgba(244, 63, 94, 0.15)',
                      sub.status === 'active' ? '#34d399' : '#fda4af'
                    )}>
                      {sub.status}
                    </span>
                  </td>
                  <td style={{ ...S.td, color: '#6b7a8d', fontSize: 12 }}>
                    {sub.created_at ? new Date(sub.created_at).toLocaleString() : '—'}
                  </td>
                  <td style={S.td}>
                    {sub.status === 'active' ? (
                      <button type="button" style={S.dangerBtn} onClick={() => handleRevokeLicense(sub)}>
                        <XCircle size={12} /> Revoke
                      </button>
                    ) : <span style={{ color: '#475569' }}>—</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div style={S.paginationRow}>
          <span>{licensesTotal.toLocaleString()} total licenses (Page {licPage} / {licPages})</span>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button type="button" style={S.secondaryBtn} disabled={licPage <= 1} onClick={() => setLicPage(p => Math.max(1, p - 1))}>Prev</button>
            <button type="button" style={S.secondaryBtn} disabled={licPage >= licPages} onClick={() => setLicPage(p => Math.min(licPages, p + 1))}>Next</button>
          </div>
        </div>
      </div>
    </div>
  )
}
