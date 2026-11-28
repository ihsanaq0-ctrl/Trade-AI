-- Trade-AI — Migration 008: Enterprise Operations Control Plane & Million-User Scale Indexes
-- Idempotent and safe to run on existing Supabase databases.

-- 1. Extend profiles with server-controlled RBAC role & suspension state
ALTER TABLE public.profiles
  ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'user';

ALTER TABLE public.profiles DROP CONSTRAINT IF EXISTS profiles_role_check;
ALTER TABLE public.profiles ADD CONSTRAINT profiles_role_check
  CHECK (role IN ('user', 'admin', 'superadmin'));

ALTER TABLE public.profiles
  ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS suspended_reason TEXT DEFAULT '',
  ADD COLUMN IF NOT EXISTS suspended_at TIMESTAMPTZ;

-- Upgrade trigger to prevent client-side escalation on plan, role, or suspension fields
CREATE OR REPLACE FUNCTION public.prevent_client_privilege_escalation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = public
AS $$
BEGIN
  IF current_setting('request.jwt.claim.role', true) IN ('authenticated', 'anon') THEN
    IF (NEW.plan IS DISTINCT FROM OLD.plan)
       OR (NEW.role IS DISTINCT FROM OLD.role)
       OR (NEW.is_suspended IS DISTINCT FROM OLD.is_suspended)
       OR (NEW.suspended_reason IS DISTINCT FROM OLD.suspended_reason)
       OR (NEW.suspended_at IS DISTINCT FROM OLD.suspended_at) THEN
      RAISE EXCEPTION 'Unauthorized: privileged account fields can only be modified by server administration';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_client_plan_escalation ON public.profiles;
DROP TRIGGER IF EXISTS trg_prevent_client_privilege_escalation ON public.profiles;
CREATE TRIGGER trg_prevent_client_privilege_escalation
  BEFORE UPDATE ON public.profiles
  FOR EACH ROW
  EXECUTE FUNCTION public.prevent_client_privilege_escalation();

-- 2. Shared singleton platform control-plane settings (multi-worker safe)
CREATE TABLE IF NOT EXISTS public.platform_settings (
  id TEXT PRIMARY KEY DEFAULT 'global',
  maintenance_mode BOOLEAN NOT NULL DEFAULT FALSE,
  kill_switch_active BOOLEAN NOT NULL DEFAULT FALSE,
  global_max_lot DECIMAL NOT NULL DEFAULT 10.0,
  disabled_strategies TEXT[] NOT NULL DEFAULT '{}',
  plan_limits JSONB NOT NULL DEFAULT '{"free": 1, "pro": 3, "elite": 99}'::jsonb,
  announcement_enabled BOOLEAN NOT NULL DEFAULT FALSE,
  announcement_level TEXT NOT NULL DEFAULT 'info' CHECK (announcement_level IN ('info', 'warn', 'critical')),
  announcement_text TEXT NOT NULL DEFAULT '',
  updated_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.platform_settings ENABLE ROW LEVEL SECURITY;

INSERT INTO public.platform_settings (id)
VALUES ('global')
ON CONFLICT (id) DO NOTHING;

-- 3. Immutable database audit log for all privileged admin actions
CREATE TABLE IF NOT EXISTS public.admin_audit_logs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_id UUID,
  actor_email TEXT NOT NULL,
  action TEXT NOT NULL,
  target_type TEXT NOT NULL,
  target_id TEXT DEFAULT '',
  reason TEXT DEFAULT '',
  details JSONB NOT NULL DEFAULT '{}'::jsonb,
  ip_address TEXT DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.admin_audit_logs ENABLE ROW LEVEL SECURITY;

-- 4. Scale indexes for O(1) counts & keyset/range pagination across millions of rows
CREATE INDEX IF NOT EXISTS idx_profiles_created_at ON public.profiles(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_profiles_plan ON public.profiles(plan);
CREATE INDEX IF NOT EXISTS idx_profiles_suspended ON public.profiles(is_suspended) WHERE is_suspended = TRUE;
CREATE INDEX IF NOT EXISTS idx_bot_settings_status ON public.bot_settings(status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_trades_status_opened_at ON public.trades(status, opened_at DESC);
CREATE INDEX IF NOT EXISTS idx_trades_strategy_opened_at ON public.trades(strategy, opened_at DESC);
CREATE INDEX IF NOT EXISTS idx_subscriptions_status_created ON public.subscriptions(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_admin_audit_logs_created ON public.admin_audit_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_admin_audit_logs_action ON public.admin_audit_logs(action, created_at DESC);
