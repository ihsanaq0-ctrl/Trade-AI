-- Trade-AI Canonical Database Schema (Aligned with Live Production Schema)
-- Run in Supabase SQL Editor for fresh deployments.
-- Safe and idempotent to re-run.

-- 1. Profiles table (extends auth.users)
CREATE TABLE IF NOT EXISTS public.profiles (
  id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  name TEXT,
  email TEXT,
  plan TEXT DEFAULT 'free' CHECK (plan IN ('free', 'pro', 'elite')),
  role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin', 'superadmin')),
  is_suspended BOOLEAN NOT NULL DEFAULT FALSE,
  suspended_reason TEXT DEFAULT '',
  suspended_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Accounts table (broker connections)
CREATE TABLE IF NOT EXISTS public.accounts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  nickname TEXT DEFAULT '',
  broker TEXT DEFAULT 'mt5',
  login TEXT NOT NULL,
  password TEXT DEFAULT '',
  server TEXT NOT NULL,
  account_type TEXT DEFAULT 'demo' CHECK (account_type IN ('demo', 'live')),
  color TEXT DEFAULT '#00d4ff',
  balance DECIMAL DEFAULT 0,
  equity DECIMAL DEFAULT 0,
  profit DECIMAL DEFAULT 0,
  status TEXT DEFAULT 'disconnected' CHECK (status IN ('connected', 'disconnected', 'error')),
  connected_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE(user_id, login, server)
);

-- 3. Bot settings table
CREATE TABLE IF NOT EXISTS public.bot_settings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  account_id UUID REFERENCES public.accounts(id) ON DELETE SET NULL,
  strategy TEXT NOT NULL CHECK (strategy ~ '^[a-z][a-z0-9_]{1,49}$'),
  status TEXT DEFAULT 'stopped' CHECK (status IN ('running', 'stopped', 'error')),
  pair TEXT DEFAULT 'EURUSD',
  timeframe TEXT DEFAULT 'H1',
  lot_size DECIMAL DEFAULT 0.01,
  take_profit DECIMAL DEFAULT 50,
  stop_loss DECIMAL DEFAULT 25,
  max_trades INT DEFAULT 1,
  max_daily_loss DECIMAL DEFAULT 100,
  config JSONB DEFAULT '{}',
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. Trades table (matches live backend column names: symbol, direction, volume, ticket, reason)
CREATE TABLE IF NOT EXISTS public.trades (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  account_id UUID REFERENCES public.accounts(id) ON DELETE SET NULL,
  bot_id UUID REFERENCES public.bot_settings(id) ON DELETE SET NULL,
  strategy TEXT,
  symbol TEXT NOT NULL,
  direction TEXT NOT NULL CHECK (direction IN ('buy', 'sell')),
  volume DECIMAL DEFAULT 0.01,
  open_price DECIMAL NOT NULL,
  close_price DECIMAL,
  stop_loss DECIMAL,
  take_profit DECIMAL,
  profit DECIMAL,
  pips DECIMAL,
  ticket TEXT,
  reason TEXT,
  metadata JSONB DEFAULT '{}',
  status TEXT DEFAULT 'open' CHECK (status IN ('open', 'closed', 'cancelled')),
  opened_at TIMESTAMPTZ DEFAULT NOW(),
  closed_at TIMESTAMPTZ
);

-- 5. Bot events table (drawdown halt & engine audit events)
CREATE TABLE IF NOT EXISTS public.bot_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  bot_id UUID REFERENCES public.bot_settings(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  message TEXT,
  positions_closed INT DEFAULT 0,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 6. Subscriptions table (Gumroad / owner licenses)
CREATE TABLE IF NOT EXISTS public.subscriptions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  gumroad_license_key TEXT UNIQUE NOT NULL,
  gumroad_product_id TEXT,
  plan TEXT DEFAULT 'pro' CHECK (plan IN ('free', 'pro', 'elite')),
  status TEXT DEFAULT 'active' CHECK (status IN ('active', 'expired', 'cancelled')),
  current_period_start TIMESTAMPTZ,
  current_period_end TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_accounts_user_id ON public.accounts(user_id);
CREATE INDEX IF NOT EXISTS idx_bot_settings_user_id ON public.bot_settings(user_id);
CREATE INDEX IF NOT EXISTS idx_bot_settings_account_id ON public.bot_settings(account_id);
CREATE INDEX IF NOT EXISTS idx_trades_user_id ON public.trades(user_id);
CREATE INDEX IF NOT EXISTS idx_trades_account_id ON public.trades(account_id);
CREATE INDEX IF NOT EXISTS idx_trades_bot_id ON public.trades(bot_id);
CREATE INDEX IF NOT EXISTS idx_trades_ticket ON public.trades(ticket);
CREATE INDEX IF NOT EXISTS idx_trades_opened_at ON public.trades(opened_at DESC);
CREATE INDEX IF NOT EXISTS idx_bot_events_bot_id ON public.bot_events(bot_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_user_id ON public.subscriptions(user_id);

-- Enable Row Level Security
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.bot_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.trades ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.bot_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.subscriptions ENABLE ROW LEVEL SECURITY;

-- RLS Policies
DROP POLICY IF EXISTS "Users can view own profile" ON public.profiles;
CREATE POLICY "Users can view own profile" ON public.profiles FOR SELECT USING (auth.uid() = id);
DROP POLICY IF EXISTS "Users can insert own profile" ON public.profiles;
CREATE POLICY "Users can insert own profile" ON public.profiles FOR INSERT WITH CHECK (auth.uid() = id);
DROP POLICY IF EXISTS "Users can update own profile" ON public.profiles;
CREATE POLICY "Users can update own profile" ON public.profiles FOR UPDATE USING (auth.uid() = id) WITH CHECK (auth.uid() = id);

DROP POLICY IF EXISTS "Users can view own accounts" ON public.accounts;
CREATE POLICY "Users can view own accounts" ON public.accounts FOR SELECT USING (auth.uid() = user_id);
DROP POLICY IF EXISTS "Users can insert own accounts" ON public.accounts;
CREATE POLICY "Users can insert own accounts" ON public.accounts FOR INSERT WITH CHECK (auth.uid() = user_id);
DROP POLICY IF EXISTS "Users can update own accounts" ON public.accounts;
CREATE POLICY "Users can update own accounts" ON public.accounts FOR UPDATE USING (auth.uid() = user_id);
DROP POLICY IF EXISTS "Users can delete own accounts" ON public.accounts;
CREATE POLICY "Users can delete own accounts" ON public.accounts FOR DELETE USING (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users can view own bot settings" ON public.bot_settings;
CREATE POLICY "Users can view own bot settings" ON public.bot_settings FOR SELECT USING (auth.uid() = user_id);
DROP POLICY IF EXISTS "Users can insert own bot settings" ON public.bot_settings;
CREATE POLICY "Users can insert own bot settings" ON public.bot_settings FOR INSERT WITH CHECK (auth.uid() = user_id);
DROP POLICY IF EXISTS "Users can update own bot settings" ON public.bot_settings;
CREATE POLICY "Users can update own bot settings" ON public.bot_settings FOR UPDATE USING (auth.uid() = user_id);
DROP POLICY IF EXISTS "Users can delete own bot settings" ON public.bot_settings;
CREATE POLICY "Users can delete own bot settings" ON public.bot_settings FOR DELETE USING (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users can view own trades" ON public.trades;
CREATE POLICY "Users can view own trades" ON public.trades FOR SELECT USING (auth.uid() = user_id);
DROP POLICY IF EXISTS "Users can insert own trades" ON public.trades;
CREATE POLICY "Users can insert own trades" ON public.trades FOR INSERT WITH CHECK (auth.uid() = user_id);
DROP POLICY IF EXISTS "Users can update own trades" ON public.trades;
CREATE POLICY "Users can update own trades" ON public.trades FOR UPDATE USING (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users can view own bot events" ON public.bot_events;
CREATE POLICY "Users can view own bot events" ON public.bot_events FOR SELECT
  USING (EXISTS (SELECT 1 FROM public.bot_settings b WHERE b.id = bot_id AND b.user_id = auth.uid()));

DROP POLICY IF EXISTS "Users can view own subscriptions" ON public.subscriptions;
CREATE POLICY "Users can view own subscriptions" ON public.subscriptions FOR SELECT USING (auth.uid() = user_id);

-- Auto-create profile on signup (idempotent)
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = public
AS $$
BEGIN
  INSERT INTO public.profiles (id, name, email)
  VALUES (
    NEW.id,
    COALESCE(NEW.raw_user_meta_data->>'full_name', NEW.email),
    NEW.email
  )
  ON CONFLICT (id) DO NOTHING;
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
  AFTER INSERT ON auth.users
  FOR EACH ROW
  EXECUTE FUNCTION public.handle_new_user();

-- Prevent client-side privilege escalation on profiles.plan / role / suspension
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

-- 7. Shared singleton platform settings & immutable admin audit trail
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

INSERT INTO public.platform_settings (id) VALUES ('global') ON CONFLICT (id) DO NOTHING;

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

CREATE INDEX IF NOT EXISTS idx_profiles_created_at ON public.profiles(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_profiles_plan ON public.profiles(plan);
CREATE INDEX IF NOT EXISTS idx_profiles_suspended ON public.profiles(is_suspended) WHERE is_suspended = TRUE;
CREATE INDEX IF NOT EXISTS idx_bot_settings_status ON public.bot_settings(status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_trades_status_opened_at ON public.trades(status, opened_at DESC);
CREATE INDEX IF NOT EXISTS idx_trades_strategy_opened_at ON public.trades(strategy, opened_at DESC);
CREATE INDEX IF NOT EXISTS idx_subscriptions_status_created ON public.subscriptions(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_admin_audit_logs_created ON public.admin_audit_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_admin_audit_logs_action ON public.admin_audit_logs(action, created_at DESC);
