import { useEffect, useState } from 'react'
import { Button, Card, Col, Radio, Row, Select, Space, Table, Tag, Tooltip, message } from 'antd'
import { QuestionCircleOutlined, ReloadOutlined, SyncOutlined } from '@ant-design/icons'
import { Area, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip as ChartTooltip, XAxis, YAxis } from 'recharts'
import { post, request } from '../api'
import type { DashboardData, RiskLevel, Scheme, Sentiment, TrendData } from '../types'
import { EmptyState, RiskBadge, StatusBadge } from '../components/Ui'
import { SecondRangePicker } from '../components/DateTime'
import { formatDateTime } from '../utils/dateTime'

interface Props {
  onOpenSentiment: (item: Sentiment) => void
  onNavigate: (page: string) => void
}

const timeOptions = [['24h', '近24小时'], ['7d', '近7日'], ['30d', '近30日'], ['custom', '自定义']]
const hotPeriods = [{ value: 'hour', label: '小时' }, { value: 'day', label: '日' }, { value: 'month', label: '月' }, { value: 'year', label: '年' }]
const trendPeriods = [{ value: '24h', label: '过去24小时' }, { value: '7d', label: '近7天' }, { value: 'month', label: '当月' }, { value: 'year', label: '当年' }]
const defaultFilters = { scheme_id: '', source_channel: '', range: '7d', risk_level: '', start: '', end: '' }

function Hint({ text }: { text: string }) {
  return <Tooltip title={text} color="#fff" overlayInnerStyle={{ color: '#1F2329', maxWidth: 320, lineHeight: 1.7 }}><QuestionCircleOutlined className="hint-icon" /></Tooltip>
}

function CardTitle({ title, hint }: { title: string; hint: string }) {
  return <span className="card-title-inline">{title}<Hint text={hint} /></span>
}

// 看板使用独立走势周期和真实环比数据。
export default function Dashboard({ onOpenSentiment, onNavigate }: Props) {
  const [data, setData] = useState<DashboardData | null>(null)
  const [schemes, setSchemes] = useState<Scheme[]>([])
  const [levels, setLevels] = useState<RiskLevel[]>([])
  const [filters, setFilters] = useState(defaultFilters)
  const [appliedRange, setAppliedRange] = useState('7d')
  const [trendRange, setTrendRange] = useState('7d')
  const [trend, setTrend] = useState<TrendData['trend']>([])
  const [insight, setInsight] = useState('')
  const [hotPeriod, setHotPeriod] = useState('hour')
  const [hotwords, setHotwords] = useState<{ word: string; count: number }[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [messageApi, contextHolder] = message.useMessage()

  const loadHotwords = async (current = filters) => {
    const params = new URLSearchParams({ period: hotPeriod })
    if (current.scheme_id) params.set('scheme_id', current.scheme_id)
    if (current.source_channel) params.set('source_channel', current.source_channel)
    if (current.risk_level) params.set('risk_level', current.risk_level)
    if (current.start) params.set('start', current.start)
    if (current.end) params.set('end', current.end)
    const result = await request<{ items: { word: string; count: number }[] }>(`/hotwords?${params.toString()}`)
    setHotwords(result.items)
  }

  const loadTrend = async (current = filters, period = trendRange) => {
    const params = new URLSearchParams({ range: period })
    if (current.scheme_id) params.set('scheme_id', current.scheme_id)
    if (current.source_channel) params.set('source_channel', current.source_channel)
    if (current.risk_level) params.set('risk_level', current.risk_level)
    const result = await request<TrendData>(`/trend?${params.toString()}`)
    setTrend(result.trend)
    setInsight(result.insight)
  }

  const load = async (current = filters, showLoading = false) => {
    if (showLoading) setLoading(true)
    setError('')
    const params = new URLSearchParams()
    if (current.scheme_id) params.set('scheme_id', current.scheme_id)
    if (current.source_channel) params.set('source_channel', current.source_channel)
    if (current.risk_level) params.set('risk_level', current.risk_level)
    if (current.range !== 'custom') params.set('range', current.range)
    if (current.start) params.set('start', current.start)
    if (current.end) params.set('end', current.end)
    try {
      setData(await request<DashboardData>(`/dashboard?${params.toString()}`))
      setAppliedRange(current.range)
      await Promise.all([loadHotwords(current), loadTrend(current)])
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setLoading(false) }
  }

  useEffect(() => {
    request<Scheme[]>('/schemes').then(setSchemes)
    request<RiskLevel[]>('/risk-levels').then(setLevels)
    load()
  }, [])
  useEffect(() => { loadTrend().catch((e) => setError(e.message)) }, [trendRange])
  useEffect(() => { loadHotwords().catch((e) => setError(e.message)) }, [hotPeriod])

  const sync = async () => {
    setSyncing(true)
    try {
      const result = await post<{ message: string }>('/sync/shark', {})
      messageApi.success(result.message)
      await load()
    } catch (e) {
      messageApi.error(e instanceof Error ? e.message : String(e))
      await load()
    } finally { setSyncing(false) }
  }

  const reset = () => {
    setFilters(defaultFilters)
    setHotPeriod('hour')
    load(defaultFilters, true)
  }

  const levelHint = (name: string) => {
    const description = levels.find((level) => level.name === name)?.description || '系统依据当前风险判定规则进行分类。'
    return `系统根据“${description}”，将符合上述条件的内容判别为${name}。`
  }

  const comparisonText = (name: string) => {
    const delta = data?.comparison?.[name] ?? 0
    const label = appliedRange === '24h' ? '前24小时' : appliedRange === '7d' ? '前7日' : appliedRange === '30d' ? '前30日' : '上一周期'
    return `较${label} ${delta > 0 ? '+' : ''}${delta}`
  }

  const trendTotals = trend.reduce((totals, point) => ({
    value: totals.value + point.value,
    sensitive: totals.sensitive + point.sensitive,
  }), { value: 0, sensitive: 0 })
  const maxHotword = Math.max(1, ...hotwords.map((item) => item.count))
  const middleHotword = Math.round(maxHotword / 2)

  return (
    <div className="dashboard-page">
      {contextHolder}
      <div className="page-title-row">
        <div><h2>舆情看板</h2><p>数据源：内部平台「鲨鱼书店 / 鲨鱼阅读」 · 主动推送与手动增量同步</p></div>
        <Space wrap>
          <span className="model-pill"><span className="status-dot" />模型接入状态：{data?.model.status || '连接中'}<Hint text="表示后端模型服务当前的配置与连接状态，不代表每条内容都已成功判别。" /></span>
          <Button icon={<SyncOutlined />} loading={syncing} onClick={sync}>立即同步</Button>
        </Space>
      </div>

      <Card className="filter-card" bordered={false}>
        <div className="filter-group"><span className="filter-label">监控方案<Hint text="只统计所选监控方案关联的信息，全部方案表示不限方案。" /></span><Select style={{ minWidth: 220 }} value={filters.scheme_id} onChange={(value) => setFilters({ ...filters, scheme_id: value })} options={[{ value: '', label: '全部方案' }, ...schemes.map((s) => ({ value: String(s.id), label: s.name }))]} /></div>
        <div className="filter-group"><span className="filter-label">信息来源<Hint text="内部信息来自鲨鱼主动推送，外部信息来自外部聚合适配器。" /></span><Select style={{ minWidth: 180 }} value={filters.source_channel} onChange={(value) => setFilters({ ...filters, source_channel: value })} options={[{ value: '', label: '全部来源' }, { value: 'shark', label: '内部信息' }, { value: 'gravity', label: '外部信息' }]} /></div>
        <div className="filter-group"><span className="filter-label">监测时间<Hint text="按系统接收信息的时间筛选，也可以选择自定义起止时间。" /></span><Radio.Group optionType="button" buttonStyle="solid" value={filters.range} onChange={(e) => setFilters({ ...filters, range: e.target.value })} options={timeOptions.map(([value, label]) => ({ value, label }))} />{filters.range === 'custom' && <SecondRangePicker start={filters.start} end={filters.end} onChange={(start, end) => setFilters({ ...filters, start, end })} />}</div>
        <div className="filter-group"><span className="filter-label">风险等级<Hint text="按当前舆情的风险等级筛选，包括 AI 判别后经过人工复核调整的结果。" /></span><Select style={{ minWidth: 160 }} value={filters.risk_level} onChange={(value) => setFilters({ ...filters, risk_level: value })} options={[{ value: '', label: '全部等级' }, ...levels.map((level) => ({ value: level.name, label: level.name }))]} /></div>
        <Space className="filter-actions"><Button onClick={reset} icon={<ReloadOutlined />}>重置筛选条件</Button><Button type="primary" loading={loading} onClick={() => load(filters, true)}>查询</Button></Space>
      </Card>
      {error && <div className="error-banner">{error}</div>}
      <div className="dashboard-scroll">

      <Row gutter={[16, 16]} className="metric-section">
        {Object.entries(data?.risk || {}).map(([name, count], index) => <Col xs={12} md={6} key={name}><Card bordered={false} className={`risk-kpi risk-${index}`}><span>{name}<Hint text={levelHint(name)} /></span><strong>{count}</strong><small>{comparisonText(name)}</small></Card></Col>)}
        <Col xs={12} md={6}><Card bordered={false} className="risk-kpi risk-success"><span>今日已处置<Hint text="今天被标记为已处理或已归档的舆情数量；处置率为当前筛选范围内这两类记录占全部舆情的比例。" /></span><strong>{data?.processed_today ?? 0}</strong><small>处置率 {data?.processed_rate ?? 0}%</small></Card></Col>
      </Row>

      <Row gutter={[16, 16]} className="metric-section">
        <Col xs={24} md={12} xl={8}><Card bordered={false} className="equal-card info-card compact-info-card" title={<CardTitle title="信息总量" hint="当前筛选范围内接收的原始信息总数，不等同于最终形成的舆情数量。" />}><div className="kpi2"><div><strong className="metric-blue">{data?.info.total ?? 0}</strong><span>总量<Hint text="当前筛选范围内的原始接入记录总数。" /></span></div><div><strong className="metric-red">{data?.info.sensitive ?? 0}</strong><span>敏感<Hint text="模型或来源平台判别为存在负面风险、需要关注的信息数量。" /></span></div><div><strong className="metric-green">{data?.info.non_sensitive ?? 0}</strong><span>非敏感<Hint text="判别为正面、普通资讯或未呈现明确风险的信息数量。" /></span></div><div><strong className="metric-gray">{data?.info.neutral ?? 0}</strong><span>中性<Hint text="客观讨论或尚未形成敏感、非敏感分类结果的信息数量。" /></span></div></div></Card></Col>
        <Col xs={24} md={12} xl={8}><Card bordered={false} className="equal-card info-card compact-info-card" title={<CardTitle title="预警信息" hint="进入舆情列表并触发站内预警的记录统计，只保留站内提醒。" />}><div className="kpi2 two"><div><strong className="metric-red">{data?.alerts.count ?? 0}</strong><span>预警量<Hint text="当前筛选范围内形成舆情并触发站内预警的数量。" /></span></div><div><strong className="metric-orange">{data?.alerts.sensitive_rate ?? 0}%</strong><span>敏感占比<Hint text="敏感记录数 ÷ 原始接入记录总数 × 100%。" /></span></div></div><p className="muted">仅保留站内预警提醒</p></Card></Col>
        <Col xs={24} md={24} xl={8}><Card bordered={false} className="equal-card info-card compact-info-card runtime-compact-card" title={<CardTitle title="接入与运行状态" hint="展示数据接入、过滤和同步的实际运行记录。" />} extra={<Tag color="green">{data?.model.status || '连接中'}</Tag>}><div className="runtime-columns"><div className="runtime-column"><div><span>数据源</span><strong>{data?.runtime.source || '鲨鱼阅读 / 鲨鱼书店'}</strong></div><div><span>接入方式</span><strong>主动推送 · 手动增量同步</strong></div><div><span>最近接收</span><strong>{formatDateTime(data?.runtime.last_received_at)}</strong></div></div><div className="runtime-column"><div><span>今日采集</span><strong className="metric-blue">{data?.runtime.received_today ?? 0} 条</strong></div><div><span>交集过滤</span><strong className="metric-orange">{data?.runtime.filtered_count ?? 0} 条</strong></div><div><span>最近同步</span><strong>{data?.runtime.last_sync ? `${data.runtime.last_sync.status} · ${formatDateTime(data.runtime.last_sync.finished_at)}` : '尚未手动同步'}</strong></div></div></div></Card></Col>
      </Row>

      <Row gutter={[16, 16]} className="metric-section">
        <Col xs={24} xl={14}><Card bordered={false} className="equal-card trend-card" title={<CardTitle title="信息发布走势" hint="分别统计全量信息和敏感信息，支持独立切换走势周期。" />} extra={<Space size={18}><div className="trend-totals"><span className="metric-blue">全量信息 <strong>{trendTotals.value}</strong></span><span className="metric-red">敏感信息 <strong>{trendTotals.sensitive}</strong></span></div><Radio.Group size="small" optionType="button" value={trendRange} onChange={(e) => setTrendRange(e.target.value)} options={trendPeriods} /></Space>}><div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><ComposedChart data={trend} margin={{ top: 12, right: 16, bottom: 0, left: 0 }}><CartesianGrid strokeDasharray="3 3" stroke="#E8EEF5" /><XAxis dataKey="label" tickLine={false} axisLine={false} /><YAxis allowDecimals={false} tickLine={false} axisLine={false} /><ChartTooltip /><Legend verticalAlign="top" /><Area type="monotone" dataKey="value" name="全量信息" stroke="#1677FF" strokeWidth={2} fill="#1677FF" fillOpacity={0.12} /><Line type="monotone" dataKey="sensitive" name="敏感信息" stroke="#F04438" strokeWidth={2.5} dot={{ r: 3, fill: '#F04438', stroke: '#FFFFFF', strokeWidth: 1 }} activeDot={{ r: 5 }} /></ComposedChart></ResponsiveContainer></div><p className="trend-insight">{insight}</p></Card></Col>
        <Col xs={24} xl={10}><Card bordered={false} className="equal-card trend-card hotword-card" title={<CardTitle title="高频热词" hint="统计当前方案关键词在信息正文中的出现频次，并按选择的时间范围重新汇总。" />} extra={<Radio.Group size="small" optionType="button" value={hotPeriod} onChange={(e) => setHotPeriod(e.target.value)} options={hotPeriods} />}><div className="hotword-wrap">{hotwords.map((item) => <Tag key={item.word}>{item.word} {item.count}</Tag>)}</div><div className="hotword-bars">{hotwords.map((item) => <div className="hotword-bar-row" key={item.word}><span className="hotword-bar-label">{item.word}</span><div className="hotword-bar-track"><i style={{ width: `${item.count / maxHotword * 100}%` }} /></div><strong>{item.count}条</strong></div>)}</div><div className="hotword-axis"><span>0条</span><span>{middleHotword}条</span><span>{maxHotword}条</span></div></Card></Col>
      </Row>

      <Card bordered={false} title={<CardTitle title="待处理舆情" hint="当前筛选范围内仍需运营跟进的信息，按接收时间倒序展示。" />} extra={<Button type="link" onClick={() => onNavigate('sentiments')}>查看全部</Button>}>
        <Table<Sentiment>
          rowKey="sentiment_id" size="middle" pagination={false}
          dataSource={data?.recent || []}
          columns={[
            { title: '风险等级', dataIndex: 'risk_level', render: (value, item) => <RiskBadge level={value} color={item.risk_color} colorValue={item.risk_color_value} /> },
            { title: '内容摘要', dataIndex: 'content', render: (value) => <span className="content-cell">{value}</span> },
            { title: '来源', dataIndex: 'source_channel', render: (value) => value === 'shark' ? '内部信息' : '外部信息' },
            { title: '命中方案', dataIndex: 'scheme_name', render: (value) => value },
            { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={value} /> },
            { title: '操作', key: 'action', render: (_, item) => <Button type="link" onClick={() => onOpenSentiment(item)}>去处置</Button> },
          ]}
          locale={{ emptyText: <EmptyState title="暂无待处理舆情" detail="当前筛选范围内没有记录。" /> }}
        />
      </Card>
      </div>
    </div>
  )
}
