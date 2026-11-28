import { useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { supabase } from '../supabase'

export function useLogout(session) {
  const navigate = useNavigate()

  return useCallback(async () => {
    try {
      const uid = session?.user?.id
      if (uid) {
        localStorage.removeItem(`trade_profile_name_${uid}`)
        localStorage.removeItem(`trade_bot_risk_defaults_${uid}`)
      }
      localStorage.removeItem('trade_profile_name')
      localStorage.removeItem('favPairs')
      localStorage.removeItem('tradeai_active_uid')
      localStorage.removeItem('finance_market_api_key')
      localStorage.removeItem('finance_market_provider')
    } catch {
      // ignore storage errors
    }
    await supabase.auth.signOut().catch(() => {})
    navigate('/login')
  }, [session?.user?.id, navigate])
}
