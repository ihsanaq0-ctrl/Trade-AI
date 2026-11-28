export const BUILTIN_STRATEGIES = [
  { name: 'smart_money', title: 'Smart Money Mode', risk: 'Medium', description: 'Order blocks, fair value gaps & liquidity sweeps' },
  { name: 'mmc_mirror', title: 'MMC Mirror', risk: 'Medium', description: '50% equilibrium continuation strategy, XAUUSD M5' },
  { name: 'classic', title: 'Classic Mode', risk: 'Low', description: 'Trend-following EMA 20/50 cross with MACD confirmation' },
  { name: 'full_confluence', title: 'Full Confluence', risk: 'Low', description: 'Multi-timeframe confirmation across H4/H1/M15' },
  { name: 'scalp_pyramid', title: 'Scalp Pyramid', risk: 'High', description: 'Aggressive momentum pyramid scaling on micro timeframes' },
  { name: 'scalp_fvg', title: 'Scalp (FVG)', risk: 'High', description: 'Rapid M1-M5 imbalance filling and mean reversion' },
  { name: 'signal_strength_hedge', title: 'Signal Strength Hedge', risk: 'High', description: 'Dynamic directional delta hedging across correlated pairs' },
  { name: 'nyao_scalper', title: 'Nyao Scalper (Trade Mgmt)', risk: 'Medium', description: 'Dynamic trailing stop, breakeven protection & partial take profit' },
  { name: 'trading_agents', title: 'TradingAgents Committee', risk: 'Adaptive', description: 'Rule-based multi-analyst committee: Technical, Macro, Sentiment & Risk' },
  { name: 'pipstep_reversal', title: 'PipStep Reversal EA', risk: 'Medium', description: 'BuyStop/SellStop straddle pair, step trailing SL & instant reversal on SL hit' },
]
