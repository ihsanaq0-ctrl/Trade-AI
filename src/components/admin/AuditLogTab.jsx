import React, { useState, useEffect, useCallback } from 'react'
import { Clock, RefreshCw } from 'lucide-react'
import api from '../../api'
import { useToast } from '../../hooks/useToast'
import { S } from './adminStyles'

export default function AuditLogTab({ headers }) {
  const toast = useToast()
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [actionFilter, setActionFilter] = useState('')
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: '30', action: actionFilter })
      const res = await api.get(`/api/admin/audit?${qs.toString()}`, { headers })
      const list = Array.isArray(res) ? res : (Array.isArray(res?.items) ? res.items : [])
      setItems(list)
      setTotal(Array.isArray(res) ? list.length : Number(res?.total || 0))
    } catch (e) {
      toast.error(e.message)
    } finally {
      setLoading(false)
    }
  }, [headers, page, actionFilter, toast])

  useEffect(() => {
    load()
  }, [load])

  const totalPages = Math.max(1, Math.ceil(total / 30))

  return (
    <div style={S.card}>
      <div style={S.headerRow}>
        <div>
          <h2 style={S.cardTitle}><Clock size={16} color="#94a3b8" /> Immutable Audit Journal</h2>
          <p style={{ ...S.cardHint, marginBottom: 0 }}>
            Append-only PostgreSQL security trail recording actor, action, target, reason, IP, and timestamp.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
          <select style={S.select} value={actionFilter} onChange={e => { setActionFilter(e.target.value); setPage(1) }}>
            <option value="">All Actions</option>
            <option value="KILL_SWITCH_ON">KILL_SWITCH_ON</option>
            <option value="KILL_SWITCH_OFF">KILL_SWITCH_OFF</option>
            <option value="UPDATE_PLATFORM_CONFIG">UPDATE_PLATFORM_CONFIG</option>
            <option value="SET_USER_PLAN">SET_USER_PLAN</option>
            <option value="SET_USER_ROLE">SET_USER_ROLE</option>
            <option value="SUSPEND_USER">SUSPEND_USER</option>
            <option value="ISSUE_LICENSE">ISSUE_LICENSE</option>
            <option value="REVOKE_LICENSE">REVOKE_LICENSE</option>
            <option value="FORCE_STOP_BOT">FORCE_STOP_BOT</option>
            <option value="ADD_STRATEGY">ADD_STRATEGY</option>
            <option value="REMOVE_STRATEGY">REMOVE_STRATEGY</option>
            <option value="ENABLE_STRATEGY">ENABLE_STRATEGY</option>
            <option value="DISABLE_STRATEGY">DISABLE_STRATEGY</option>
          </select>
          <button type="button" style={S.secondaryBtn} onClick={load}><RefreshCw size={13} /> Refresh</button>
        </div>
      </div>

      <div style={S.tableWrap}>
        <table style={S.table}>
          <thead>
            <tr>
              <th style={S.th}>Timestamp</th>
              <th style={S.th}>Actor</th>
              <th style={S.th}>Action</th>
              <th style={S.th}>Target</th>
              <th style={S.th}>Reason / Details</th>
              <th style={S.th}>IP</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={6} style={S.td}>Loading audit logs...</td></tr>
            ) : items.length === 0 ? (
              <tr><td colSpan={6} style={S.td}>No audit entries recorded yet.</td></tr>
            ) : items.map(a => {
              const act = String(a.action || '')
              const isDanger = act.includes('REMOVE') || act.includes('SUSPEND') || act.includes('KILL_SWITCH_ON') || act.includes('REVOKE') || act.includes('DISABLE')
              return (
                <tr key={a.id}>
                  <td style={{ ...S.td, color: '#6b7a8d', fontSize: 12, whiteSpace: 'nowrap' }}>
                    {a.created_at ? new Date(a.created_at).toLocaleString() : '—'}
                  </td>
                  <td style={S.td}>{a.actor_email || 'admin'}</td>
                  <td style={S.td}>
                    <span style={S.tag(
                      isDanger ? 'rgba(244, 63, 94, 0.16)' : 'rgba(16, 185, 129, 0.16)',
                      isDanger ? '#fda4af' : '#34d399'
                    )}>
                      {act}
                    </span>
                  </td>
                  <td style={S.td}>
                    <code>{a.target_id || a.strategy_name || '—'}</code>
                  </td>
                  <td style={{ ...S.td, maxWidth: '300px' }}>
                    <div>{a.reason || '—'}</div>
                  </td>
                  <td style={{ ...S.td, color: '#6b7a8d', fontSize: 12 }}>{a.ip_address || '—'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <div style={S.paginationRow}>
        <span>{total.toLocaleString()} entries (Page {page} / {totalPages})</span>
        <div style={{ display: 'flex', gap: '8px' }}>
          <button type="button" style={S.secondaryBtn} disabled={page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))}>Prev</button>
          <button type="button" style={S.secondaryBtn} disabled={page >= totalPages} onClick={() => setPage(p => Math.min(totalPages, p + 1))}>Next</button>
        </div>
      </div>
    </div>
  )
}
