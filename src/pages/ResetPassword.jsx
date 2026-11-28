import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Activity, Lock, Eye, EyeOff, CheckCircle } from 'lucide-react'
import { supabase } from '../supabase'
import ThreeBackground from '../components/ThreeBackground'

export default function ResetPassword({ session, onComplete }) {
  const navigate = useNavigate()
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPass, setShowPass] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  useEffect(() => {
    const hash = window.location.hash || ''
    const search = window.location.search || ''
    const params = new URLSearchParams(hash.startsWith('#') ? hash.slice(1) : search)
    const errDesc = params.get('error_description')
    if (errDesc) {
      setError(decodeURIComponent(errDesc.replace(/\+/g, ' ')))
    }
  }, [])

  const handleUpdatePassword = async (e) => {
    e.preventDefault()
    setError('')
    setSuccess('')

    if (!password || password.length < 6) {
      setError('Password must be at least 6 characters.')
      return
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }

    setLoading(true)
    try {
      const { error: updErr } = await supabase.auth.updateUser({ password })
      if (updErr) {
        setError(updErr.message || 'Unable to reset password. Your reset link may have expired.')
        return
      }
      setSuccess('Password updated successfully! Redirecting...')
      if (onComplete) onComplete()
      setTimeout(() => {
        navigate(session ? '/dashboard' : '/login', { replace: true })
      }, 1500)
    } catch (err) {
      setError(err?.message || 'Unable to reset password.')
    } finally {
      setLoading(false)
    }
  }

  const inputStyle = {
    width: '100%', padding: '12px 42px',
    background: '#0a0e17', border: '1px solid #1e2d3d',
    borderRadius: '10px', color: '#fff', fontSize: '14px',
    outline: 'none', boxSizing: 'border-box',
  }

  const iconStyle = {
    position: 'absolute', left: '14px', top: '50%', transform: 'translateY(-50%)'
  }

  return (
    <div style={{
      minHeight: '100vh', background: '#0a0e17',
      display: 'flex', alignItems: 'center',
      justifyContent: 'center', padding: '20px', position: 'relative'
    }}>
      <ThreeBackground />
      <div style={{
        width: '100%', maxWidth: '420px',
        background: '#0d1117', border: '1px solid #1e2d3d',
        borderRadius: '20px', padding: '40px',
        position: 'relative', zIndex: 1
      }}>
        <div style={{ textAlign: 'center', marginBottom: '28px' }}>
          <div style={{
            width: '56px', height: '56px',
            background: 'linear-gradient(135deg, #00d4ff, #0066ff)',
            borderRadius: '16px', display: 'flex',
            alignItems: 'center', justifyContent: 'center',
            margin: '0 auto 16px'
          }}>
            <Activity size={28} color="white" />
          </div>
          <h1 style={{ fontSize: '22px', fontWeight: '700', color: '#fff', marginBottom: '6px' }}>
            Set New Password
          </h1>
          <p style={{ color: '#6b7a8d', fontSize: '13px' }}>
            Enter a new password for your Trade-AI account
          </p>
        </div>

        {error && (
          <div style={{
            background: 'rgba(255,71,87,0.1)', border: '1px solid rgba(255,71,87,0.3)',
            borderRadius: '8px', padding: '10px 14px',
            color: '#ff4757', fontSize: '13px', marginBottom: '16px',
          }}>
            {error}
          </div>
        )}

        {success && (
          <div style={{
            background: 'rgba(0,255,136,0.1)', border: '1px solid rgba(0,255,136,0.3)',
            borderRadius: '8px', padding: '10px 14px',
            color: '#00ff88', fontSize: '13px', marginBottom: '16px',
            display: 'flex', alignItems: 'center', gap: '8px'
          }}>
            <CheckCircle size={14} /> {success}
          </div>
        )}

        {!session && !error && (
          <div style={{
            background: 'rgba(59, 91, 245, 0.1)', border: '1px solid rgba(59, 91, 245, 0.3)',
            borderRadius: '8px', padding: '10px 14px',
            color: '#93c5fd', fontSize: '12.5px', marginBottom: '16px',
          }}>
            Open the password reset link directly from your email inbox to authorize updating your password.
          </div>
        )}

        <form onSubmit={handleUpdatePassword}>
          <div style={{ marginBottom: '16px' }}>
            <label style={{ fontSize: '13px', color: '#6b7a8d', marginBottom: '8px', display: 'block' }}>
              New Password
            </label>
            <div style={{ position: 'relative' }}>
              <Lock size={16} color="#4a90a4" style={iconStyle} />
              <input
                type={showPass ? 'text' : 'password'}
                value={password}
                onChange={e => setPassword(e.target.value)}
                placeholder="At least 6 characters"
                style={inputStyle}
              />
              <button
                type="button"
                onClick={() => setShowPass(!showPass)}
                style={{
                  position: 'absolute', right: '14px', top: '50%',
                  transform: 'translateY(-50%)', background: 'none',
                  border: 'none', cursor: 'pointer', color: '#4a90a4'
                }}
              >
                {showPass ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>

          <div style={{ marginBottom: '24px' }}>
            <label style={{ fontSize: '13px', color: '#6b7a8d', marginBottom: '8px', display: 'block' }}>
              Confirm New Password
            </label>
            <div style={{ position: 'relative' }}>
              <Lock size={16} color="#4a90a4" style={iconStyle} />
              <input
                type={showPass ? 'text' : 'password'}
                value={confirmPassword}
                onChange={e => setConfirmPassword(e.target.value)}
                placeholder="Re-enter password"
                style={inputStyle}
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            style={{
              width: '100%', padding: '13px',
              background: loading ? '#1e2d3d' : 'linear-gradient(135deg, #00d4ff, #0066ff)',
              border: 'none', borderRadius: '10px',
              color: '#fff', fontSize: '14px', fontWeight: '600',
              cursor: loading ? 'not-allowed' : 'pointer',
              marginBottom: '12px',
            }}
          >
            {loading ? 'Updating Password...' : 'Update Password'}
          </button>

          <button
            type="button"
            onClick={() => navigate('/login')}
            style={{
              width: '100%', padding: '10px',
              background: 'transparent', border: '1px solid #1e2d3d',
              borderRadius: '10px', color: '#94a3b8', fontSize: '13px',
              cursor: 'pointer'
            }}
          >
            Back to Sign In
          </button>
        </form>
      </div>
    </div>
  )
}
