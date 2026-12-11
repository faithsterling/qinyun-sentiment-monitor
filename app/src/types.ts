export interface Scheme {
  id: number
  name: string
  keywords: string[]
  platforms: string[]
  region: string
  dimensions: string[]
  risk_config_version: number
  report_frequency: string
  report_window_start?: string
  report_window_end?: string
  station_alert: boolean
  enabled: boolean
  created_by: string
  updated_by: string
  created_at: string
  updated_at: string
}

export interface Author {
  id: number
  external_id: string
  nickname?: string
  level?: string
  note?: string
  is_focus: boolean
  extra: Record<string, unknown>
}

export interface Advice {
  id?: number
  content: string
  reason: string
  created_at?: string
}

export interface Sentiment {
  id: number
  sentiment_id: number
  source_channel: string
  source_platform: string
  source_unique_id: string
  content_type: string
  media_type: string
  title?: string
  content: string
  url?: string
  publish_time?: string
  received_time: string
  raw_payload: Record<string, unknown>
  author?: Author
  scheme_id?: number
  scheme_name?: string
  is_sentiment: boolean
  sentiment_polarity: string
  risk_level: string
  risk_color?: string | null
  risk_color_value?: string | null
  ai_risk_level: string
  risk_reviewed: boolean
  reviewed_by?: string
  reviewed_at?: string
  risk_reason: string
  status: string
  disposition_by?: string | null
  disposition_by_name?: string | null
  disposition_at?: string | null
  focus_state: 'inherit' | 'focus' | 'hidden'
  is_focus: boolean
  model_version: string
  risk_version: number
  created_at: string
  updated_at: string
  advices: Advice[]
  tag_names?: string[]
}

export interface DispositionRecord {
  id: number
  sentiment_id: number
  ai_risk_level: string
  new_risk_level: string
  status: string
  operator_username: string
  operator_name: string
  note: string
  created_at: string
}

export interface Platform {
  id: number
  code: string
  name: string
  enabled: boolean
  is_reserved: boolean
  connection_status: string
  config: Record<string, unknown>
}

export interface RiskLevel {
  id: number
  code: string
  name: string
  color: string
  color_value?: string | null
  description: string
  version: number
  builtin: boolean
  effective_at: string
}

export interface BusinessTag {
  id: number
  name: string
  remark?: string
  builtin: boolean
  used_count: number
}

export interface Report {
  id: number
  name: string
  report_type: string
  scheme_id?: number
  scheme_name: string
  window_start: string
  window_end: string
  status: string
  created_at: string
}

export interface ReportFacts {
  scheme_name: string
  window_start: string
  window_end: string
  total: number
  risk: Record<string, number>
  status_counts: Record<string, number>
  channels: Record<string, number>
  content_types: Record<string, number>
  business_tags: Record<string, number>
  trend: { date: string; count: number }[]
  hotwords: { word: string; count: number }[]
  comparison?: { previous_total: number; delta: number; percentage?: number } | null
  representatives: {
    sentiment_id: number
    content: string
    risk_level: string
    risk_color?: string | null
    risk_color_value?: string | null
    status: string
    source_channel: string
    author?: string
    created_at: string
  }[]
}

export interface ReportChapter {
  title: string
  paragraphs: string[]
}

export interface ReportPreview extends Report {
  total: number
  facts: ReportFacts
  chapters: ReportChapter[]
  evidence_sentiment_ids: number[]
}

export interface DashboardData {
  total: number
  pending: number
  processed: number
  processed_today: number
  processed_rate: number
  archived: number
  ignored: number
  risk: Record<string, number>
  comparison: Record<string, number>
  channels: Record<string, number>
  trend: { label: string; value: number; sensitive: number }[]
  hotwords: { word: string; count: number }[]
  recent: Sentiment[]
  info: { total: number; sensitive: number; non_sensitive: number; neutral: number }
  alerts: { count: number; sensitive_rate: number }
  runtime: {
    source: string
    received_today: number
    last_received_at?: string
    filtered_count: number
    last_sync?: { status: string; message: string; finished_at?: string }
  }
  model: { mode: string; status: string; latest_error_at?: string }
  range: { start: string; end: string }
}

export interface TrendData {
  trend: { label: string; value: number; sensitive: number }[]
  insight: string
  current_sensitive: number
  previous_sensitive: number
  range: string
}

export interface User {
  id: number
  username: string
  name: string
  department: string
  role: string
  role_name?: string
  permissions?: string[]
  active: boolean
  must_change_password?: boolean
  last_login?: string | null
  created_at?: string | null
}

export interface Role {
  id: number
  code: string
  name: string
  description: string
  builtin: boolean
  permissions: string[]
  permission_names: string[]
  account_count: number
}

export interface Notice {
  id: number
  sentiment_id: number
  title: string
  content: string
  is_read: boolean
  created_at: string
}

export interface ModelStatus {
  mode: string
  name: string
  prompt_version: string
  total_calls: number
  failed_calls: number
  latest_status?: string
  latest_latency_ms?: number
  latest_call_at?: string
}

export interface OperationLog {
  id: number
  action: string
  target: string
  target_sentiment_id?: number
  detail: string
  operator: string
  operator_account?: string
  created_at: string
}
