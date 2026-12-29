export interface BrokerInfo {
  id: string
  name: string
  category: string
  supported_modes: string[]
  active_mode: string
  connected: boolean
  sandbox: boolean
  supports_short: boolean
  has_credentials: boolean
  last_error?: string | null
  capabilities: Record<string, boolean>
  fee_profile: Record<string, number>
}

export interface Balance {
  asset: string
  free: number
  locked: number
}

export interface Position {
  id: string
  broker: string
  symbol: string
  side: 'BUY' | 'SELL'
  quantity: number
  entry_price: number
  current_price: number
  unrealized_pnl: number
  stop_loss?: number | null
  take_profit?: number | null
  trailing_stop_pct?: number | null
}

export interface OrderRecord {
  id: string
  broker: string
  symbol: string
  side: 'BUY' | 'SELL'
  order_type: string
  quantity: number
  price: number
  commission: number
  status: string
  created_at: string
  raw_json?: string
}

export interface SleeveInfo {
  sleeve_id: string
  broker_id: string
  strategy_id: string
  symbol: string
  interval: string
  poll_seconds: number
  cooldown_seconds: number
  trailing_stop_pct?: number | null
  order_type: string
  post_only: boolean
  running: boolean
  last_candle_ts?: number | null
}

export interface RiskSettings {
  risk_per_trade_pct: number
  max_position_pct: number
  max_open_positions: number
  max_daily_drawdown_pct: number
}

export interface NotificationSettings {
  enabled: boolean
  telegram_bot_token_set: boolean
  telegram_chat_id: string
  discord_webhook_set: boolean
  notify_on_order: boolean
  notify_on_sl_tp: boolean
  notify_on_risk_lock: boolean
}

export interface AiSettings {
  enabled: boolean
  provider: 'gemini' | 'openai_compatible' | string
  model: string
  api_key_set: boolean
  base_url: string
  min_confidence: number
}

export interface BrokerVerifyCheck {
  id: string
  ok: boolean
  detail: string
}

export interface BrokerVerifyReport {
  broker_id: string
  mode: string
  symbol: string
  overall_ok: boolean
  checks: BrokerVerifyCheck[]
}

export interface OptimizeResultRow {
  params: Record<string, number>
  return_pct: number
  net_profit: number
  sharpe_ratio: number
  win_rate_pct: number
  max_drawdown_pct: number
  total_trades: number
  total_fees: number
  profit_factor: number
}

export interface Candle {
  timestamp: number
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface StrategyInfo {
  id: string
  name: string
  description: string
  default_params: Record<string, number>
}

export interface BacktestComparisonRow {
  broker_id: string
  broker_name: string
  supports_short: boolean
  taker_fee_pct: number
  spread_bps: number
  final_equity: number
  net_profit: number
  return_pct: number
  total_fees: number
  total_trades: number
  win_rate_pct: number
  max_drawdown_pct: number
  sharpe_ratio: number
}

export interface BacktestResponse {
  result: {
    broker_id: string
    strategy_id: string
    symbol: string
    interval: string
    initial_capital: number
    final_equity: number
    net_profit: number
    return_pct: number
    total_fees: number
    total_trades: number
    winning_trades: number
    losing_trades: number
    win_rate_pct: number
    max_drawdown_pct: number
    sharpe_ratio: number
    profit_factor: number
    equity_curve: { timestamp: number; equity: number; price: number }[]
    trades: {
      side: string
      entry_time: number
      exit_time: number
      entry_price: number
      exit_price: number
      quantity: number
      gross_pnl: number
      fees: number
      net_pnl: number
      exit_reason: string
    }[]
  }
  comparison: BacktestComparisonRow[]
}

export interface BotStatus {
  running: boolean
  active_count?: number
  config: Record<string, unknown>
  sleeves?: SleeveInfo[]
  logs: { timestamp: string; level: string; message: string }[]
}

export interface CommandCenterOverview {
  broker: BrokerInfo
  timestamp: string
  bot_running: boolean
  bot_config: Record<string, unknown>
  sessions: {
    id: string
    label: string
    broker_id: string
    symbol: string
    status: string
    active: boolean
  }[]
  market_regime: { label: string; tone: 'bull' | 'bear' | 'neutral' }
  account: {
    equity: number
    cash_free: number
    locked_margin: number
    unrealized_pnl: number
    realized_pnl: number
    today_pnl: number
    today_pnl_pct: number
    cash_pct: number
    trades_pct: number
    open_positions_count: number
  }
  symbol_breakdown: { symbol: string; pnl: number }[]
  trade_quality: {
    win_rate_pct: number
    wins: number
    losses: number
    total_closed: number
    profit_factor: number | null
    expectancy: number
    avg_win: number
    avg_loss: number
  }
  how_trades_ended: {
    hit_target: number
    hit_stop: number
    closed_early: number
    total: number
    avg_hold_minutes: number
  }
  risk_limits: {
    risk_per_trade_usd: number
    risk_per_trade_pct: number
    max_trade_size_usd: number
    min_order_usd: number
    max_open_positions: number
  }
  equity_curve: {
    timestamp: number
    label: string
    equity: number
    delta: number
    delta_pct: number
  }[]
  activity: {
    window: string
    events_count: number
    active_agents: number
    total_agents: number
    last_event: string
    busiest_agent: string
    bars: { label: string; signals: number; orders: number; total: number }[]
  }
  closed_trade_results: {
    id: string
    symbol: string
    timestamp: string
    pnl: number
    running_total: number
    outcome: 'target' | 'stop' | 'early'
    hold_seconds: number
  }[]
  trades_tape: {
    id: string
    time: string
    timestamp: string
    tag: string
    symbol: string
    quantity: number
    price: number
    status: string
    realized_pnl: number | null
  }[]
}

const API_BASE = '/api'
export const API_TOKEN_STORAGE_KEY = 'mbtb_api_token'

export function getSavedApiToken(): string {
  try {
    return localStorage.getItem(API_TOKEN_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

export function setSavedApiToken(token: string): void {
  try {
    const trimmed = token.trim()
    if (trimmed) {
      localStorage.setItem(API_TOKEN_STORAGE_KEY, trimmed)
    } else {
      localStorage.removeItem(API_TOKEN_STORAGE_KEY)
    }
  } catch {
    // ignore storage quota errors
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const token = getSavedApiToken()
  const authHeaders: Record<string, string> = token ? { 'X-API-Key': token } : {}
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...authHeaders, ...(options?.headers || {}) },
    ...options,
  })
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const err = await res.json()
      detail = err.detail || detail
    } catch {
      // ignore
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export const api = {
  getBrokers: () =>
    request<{ brokers: BrokerInfo[]; config_export: Record<string, unknown> }>('/brokers'),

  configureBroker: (brokerId: string, body: Record<string, string>) =>
    request<{ broker: BrokerInfo }>(`/brokers/${brokerId}/configure`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  connectBroker: (brokerId: string) =>
    request<{ connected: boolean; broker: BrokerInfo }>(`/brokers/${brokerId}/connect`, {
      method: 'POST',
    }),

  disconnectBroker: (brokerId: string) =>
    request<{ broker: BrokerInfo }>(`/brokers/${brokerId}/disconnect`, {
      method: 'POST',
    }),

  verifyBroker: (brokerId: string, symbol?: string) =>
    request<{ report: BrokerVerifyReport; broker: BrokerInfo }>(`/brokers/${brokerId}/verify`, {
      method: 'POST',
      body: JSON.stringify(symbol ? { symbol } : {}),
    }),

  placeOcoOrder: (
    brokerId: string,
    payload: {
      symbol: string
      side: 'BUY' | 'SELL'
      quantity: number
      take_profit: number
      stop_loss: number
      stop_limit_price?: number
    }
  ) =>
    request<{ oco: Record<string, unknown> }>(`/brokers/${brokerId}/oco`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getAccount: (brokerId: string) =>
    request<{ broker: BrokerInfo; balances: Balance[]; positions: Position[]; markets: { symbol: string }[] }>(
      `/brokers/${brokerId}/account`
    ),

  getCandles: (brokerId: string, symbol: string, interval = '1h', limit = 100) =>
    request<{ candles: Candle[]; symbol: string; interval: string }>(
      `/brokers/${brokerId}/candles?symbol=${encodeURIComponent(symbol)}&interval=${interval}&limit=${limit}`
    ),

  placeOrder: (
    brokerId: string,
    payload: {
      symbol: string
      side: 'BUY' | 'SELL'
      order_type: 'MARKET' | 'LIMIT'
      quantity: number
      price?: number | null
      stop_loss?: number | null
      take_profit?: number | null
      trailing_stop_pct?: number | null
      post_only?: boolean
    }
  ) =>
    request<{ order: Record<string, unknown> }>(`/brokers/${brokerId}/orders`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  closePosition: (brokerId: string, positionId: string) =>
    request<{ order: Record<string, unknown> }>(`/brokers/${brokerId}/positions/${positionId}/close`, {
      method: 'POST',
    }),

  resetPaper: (brokerId: string, initialBalance = 10000) =>
    request<{ reset: boolean }>(`/brokers/${brokerId}/reset-paper`, {
      method: 'POST',
      body: JSON.stringify({ initial_balance: initialBalance }),
    }),

  getOrders: (brokerId?: string, limit = 50) =>
    request<{ orders: OrderRecord[] }>(
      `/orders?limit=${limit}${brokerId ? `&broker_id=${encodeURIComponent(brokerId)}` : ''}`
    ),

  getStrategies: () => request<{ strategies: StrategyInfo[] }>('/strategies'),

  runBacktest: (payload: {
    broker_id: string
    strategy_id: string
    symbol: string
    interval: string
    limit: number
    initial_capital: number
    risk_per_trade_pct: number
    params?: Record<string, number>
  }) =>
    request<BacktestResponse>('/backtest', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  optimizeBacktest: (payload: {
    broker_id: string
    strategy_id: string
    symbol: string
    interval: string
    limit: number
    initial_capital: number
    risk_per_trade_pct: number
  }) =>
    request<{
      strategy_id: string
      symbol: string
      interval: string
      tested: number
      top_results: OptimizeResultRow[]
    }>('/backtest/optimize', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getBotStatus: () => request<BotStatus>('/bot/status'),

  startBot: (payload: {
    broker_id: string
    strategy_id: string
    symbol: string
    interval: string
    poll_seconds: number
    cooldown_seconds?: number
    trailing_stop_pct?: number | null
    order_type?: 'MARKET' | 'LIMIT'
    post_only?: boolean
    params?: Record<string, number>
  }) =>
    request<BotStatus>('/bot/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  stepBot: (payload: {
    broker_id: string
    strategy_id: string
    symbol: string
    interval: string
    cooldown_seconds?: number
    trailing_stop_pct?: number | null
  }) =>
    request<{
      sleeve_id?: string
      signal: Record<string, unknown>
      order: Record<string, unknown> | null
      warning?: string | null
    }>('/bot/step', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  stopBot: (sleeveId?: string) =>
    request<BotStatus>('/bot/stop', {
      method: 'POST',
      body: JSON.stringify(sleeveId ? { sleeve_id: sleeveId } : {}),
    }),

  startAllBots: (brokerId = 'paper', interval = '15m') =>
    request<{ started_count: number; started: string[]; status: BotStatus }>('/bot/start-all', {
      method: 'POST',
      body: JSON.stringify({ broker_id: brokerId, interval }),
    }),

  emergencyStop: () =>
    request<{ stopped: boolean; stopped_count: number; status: BotStatus }>('/bot/emergency-stop', {
      method: 'POST',
    }),

  getRiskSettings: () => request<{ risk: RiskSettings }>('/settings/risk'),

  updateRiskSettings: (payload: Partial<RiskSettings>) =>
    request<{ risk: RiskSettings }>('/settings/risk', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  getNotificationSettings: () =>
    request<{ notifications: NotificationSettings }>('/settings/notifications'),

  updateNotificationSettings: (payload: Record<string, unknown>) =>
    request<{ notifications: NotificationSettings }>('/settings/notifications', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  testNotification: () => request<{ sent: boolean; channels?: Record<string, string> }>('/notifications/test', { method: 'POST' }),

  getAiSettings: () => request<{ ai: AiSettings }>('/settings/ai'),

  updateAiSettings: (payload: Record<string, unknown>) =>
    request<{ ai: AiSettings }>('/settings/ai', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  testAiSettings: () =>
    request<{ ok: boolean; provider?: string; model?: string; reply?: Record<string, unknown> }>(
      '/settings/ai/test',
      { method: 'POST' }
    ),

  getOrdersCsvUrl: (brokerId?: string) =>
    `${API_BASE}/export/orders.csv${brokerId ? `?broker_id=${encodeURIComponent(brokerId)}` : ''}`,

  getBacktestHistoryCsvUrl: () => `${API_BASE}/export/backtest-history.csv`,

  getCommandCenterOverview: (brokerId = 'paper', timeframe = '1D', activityWindow = '30m') =>
    request<CommandCenterOverview>(
      `/analytics/overview?broker_id=${encodeURIComponent(brokerId)}&timeframe=${encodeURIComponent(timeframe)}&activity_window=${encodeURIComponent(activityWindow)}`
    ),
}
