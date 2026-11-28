-- Trade-AI — Migration 007: Audit Consolidation (Idempotent)
-- Safe to run on an existing Supabase database.
-- 1. Allow built-in and valid custom snake_case strategies in bot_settings
-- 2. Allow nullable account_id on bot_settings so bots can be saved before connecting
-- 3. Ensure trades.ticket index & bot_events RLS policy exist
-- 4. Make handle_new_user() idempotent (ON CONFLICT DO NOTHING)

ALTER TABLE public.bot_settings ALTER COLUMN account_id DROP NOT NULL;

ALTER TABLE public.bot_settings DROP CONSTRAINT IF EXISTS bot_settings_strategy_check;
ALTER TABLE public.bot_settings ADD CONSTRAINT bot_settings_strategy_check
  CHECK (strategy ~ '^[a-z][a-z0-9_]{1,49}$');

ALTER TABLE public.profiles DROP CONSTRAINT IF EXISTS profiles_plan_check;
ALTER TABLE public.profiles ADD CONSTRAINT profiles_plan_check
  CHECK (plan IN ('free', 'pro', 'elite'));

CREATE INDEX IF NOT EXISTS idx_trades_ticket ON public.trades(ticket);

CREATE TABLE IF NOT EXISTS public.bot_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  bot_id UUID REFERENCES public.bot_settings(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  message TEXT,
  positions_closed INT DEFAULT 0,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.bot_events ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Users can view own bot events" ON public.bot_events;
CREATE POLICY "Users can view own bot events" ON public.bot_events FOR SELECT
  USING (EXISTS (SELECT 1 FROM public.bot_settings b WHERE b.id = bot_id AND b.user_id = auth.uid()));

DROP POLICY IF EXISTS "Users can insert own profile" ON public.profiles;
CREATE POLICY "Users can insert own profile" ON public.profiles FOR INSERT WITH CHECK (auth.uid() = id);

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
