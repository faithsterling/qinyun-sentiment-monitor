import { useEffect, useState } from 'react'
import { Button, Card, Col, Input, Row, Select, Space, message } from 'antd'
import PageTable from '../components/PageTable'
import { Download, Eye, FilePlus2 } from 'lucide-react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { downloadFile, post, request } from '../api'
import type { Report, ReportPreview, Scheme } from '../types'
import { EmptyState, Field, Modal, RiskBadge, StatusBadge } from '../components/Ui'
import { SecondRangePicker } from '../components/DateTime'
import { formatDateTime } from '../utils/dateTime'

const emptyFilters = { report_type: '', scheme_id: '', keyword: '', start: '', end: '' }

function reportParams(filters: typeof emptyFilters) {
  const params = new URLSearchParams()
  if (filters.report_type) params.set('report_type', filters.report_type)
  if (filters.scheme_id) params.set('scheme_id', filters.scheme_id)
  if (filters.keyword) params.set('keyword', filters.keyword)
  if (filters.start) params.set('start', filters.start)
  if (filters.end) params.set('end', filters.end)
  return params.toString()
}

// 报告页面统一使用秒级时间选择与显示组件。
export default function Reports() {
  const [items, setItems] = useState<Report[]>([])
  const [schemes, setSchemes] = useState<Scheme[]>([])
  const [showForm, setShowForm] = useState(false)
  const [preview, setPreview] = useState<ReportPreview | null>(null)
  const [generating, setGenerating] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [form, setForm] = useState({ name: '', report_type: '临时报告', scheme_id: '', window_start: '', window_end: '' })
  const [filters, setFilters] = useState(emptyFilters)
  const [appliedFilters, setAppliedFilters] = useState(emptyFilters)
  const [error, setError] = useState('')
  const [messageApi, contextHolder] = message.useMessage()

  const load = () => {
    request<Report[]>(`/reports?${reportParams(appliedFilters)}`).then(setItems).catch((e) => setError(e.message))
  }
  useEffect(() => { load(); request<Scheme[]>('/schemes').then(setSchemes) }, [appliedFilters])

  const exportItems = async () => {
    setExporting(true); setError('')
    try {
      await downloadFile(`/reports/export?${reportParams(appliedFilters)}`, '舆情报告筛选结果.xlsx')
      messageApi.success('已按当前筛选条件导出报告清单')
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setExporting(false) }
  }

  const create = async () => {
    setError(''); setGenerating(true)
    try {
      await post('/reports', { ...form, report_type: '临时报告', scheme_id: form.scheme_id ? Number(form.scheme_id) : null })
      setShowForm(false); setForm({ name: '', report_type: '临时报告', scheme_id: '', window_start: '', window_end: '' }); load()
      messageApi.success('临时分析报告已生成')
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setGenerating(false) }
  }

  return (
    <div>
      {contextHolder}
      <div className="page-title-row"><div>
        <h2>报告中心</h2>
        <p>周期报告按策略生成，临时报告手动生成；内容为舆情分析、风险研判和处置建议。</p>
        <Button className="page-title-action" type="primary" onClick={() => setShowForm(true)}><FilePlus2 size={16} /> 生成新临时报告</Button>
        <p className="report-temp-note">生成临时报告，可能包含周期性报告中的部分数据，请注意人工鉴别。</p>
      </div></div>
      <Card bordered={false} className="toolbar-card"><Space wrap>
        <Input allowClear value={filters.keyword} onChange={(e) => setFilters({ ...filters, keyword: e.target.value })} placeholder="按报告名称模糊检索" style={{ width: 240 }} />
        <Select value={filters.report_type} onChange={(value) => setFilters({ ...filters, report_type: value })} options={[{ value: '', label: '全部类型' }, ...['日报', '周报', '月报', '临时报告'].map((x) => ({ value: x, label: x }))]} />
        <Select value={filters.scheme_id} onChange={(value) => setFilters({ ...filters, scheme_id: value })} options={[{ value: '', label: '全部来源方案' }, ...schemes.map((s) => ({ value: String(s.id), label: s.name }))]} />
        <SecondRangePicker start={filters.start} end={filters.end} onChange={(start, end) => setFilters({ ...filters, start, end })} />
        <Button type="primary" onClick={() => setAppliedFilters({ ...filters })}>筛选</Button>
        <Button onClick={() => { setFilters(emptyFilters); setAppliedFilters(emptyFilters) }}>重置筛选条件</Button>
        <Button className="btn-export" loading={exporting} onClick={exportItems}><Download size={14} /> 导出所选信息</Button>
      </Space></Card>
      {error && <div className="error-banner">{error}</div>}
      <Card bordered={false}>
        <PageTable<Report>
          rowKey="id" dataSource={items} pagination={{ pageSize: 15, hideOnSinglePage: true }}
          locale={{ emptyText: <EmptyState title="还没有生成过报告" detail="选择来源方案和统计时间窗口后生成分析报告。" /> }}
          columns={[
            { title: '报告名称', dataIndex: 'name', render: (value) => <strong>{value}</strong> },
            { title: '类型', dataIndex: 'report_type', width: 90 },
            { title: '来源方案', dataIndex: 'scheme_name', width: 150 },
            { title: '统计窗口', key: 'window', width: 370, render: (_, item) => <span className="table-time">{formatDateTime(item.window_start)} ~ {formatDateTime(item.window_end)}</span> },
            { title: '生成时间', dataIndex: 'created_at', width: 180, render: (value) => <span className="table-time">{formatDateTime(value)}</span> },
            { title: '状态', dataIndex: 'status', width: 85 },
            { title: '操作', key: 'action', width: 180, render: (_, item) => <Space><Button type="link" onClick={() => request<ReportPreview>(`/reports/${item.id}`).then(setPreview)}><Eye size={14} /> 预览</Button><Button type="link" onClick={() => downloadFile(`/reports/${item.id}/download`, `${item.name}.docx`)}><Download size={14} /> 导出 Word</Button></Space> },
          ]}
        />
      </Card>

      {showForm && <Modal title="生成新临时报告" onClose={() => setShowForm(false)}>
        <Field label="报告名称（选填）"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="默认按来源方案和日期命名" /></Field>
        <Field label="报告类型"><Input value="临时报告" disabled /></Field>
        <Field label="来源方案"><Select style={{ width: '100%' }} value={form.scheme_id} onChange={(value) => setForm({ ...form, scheme_id: value })} options={[{ value: '', label: '全部方案' }, ...schemes.map((s) => ({ value: String(s.id), label: s.name }))]} /></Field>
        <Field label="统计时间窗口（精确到秒）"><SecondRangePicker start={form.window_start} end={form.window_end} style={{ width: '100%' }} onChange={(start, end) => setForm({ ...form, window_start: start, window_end: end })} /></Field>
        <p className="muted">报告仅基于窗口内真实舆情和统计数据生成；无数据时不生成，未提供的数据不作推测。</p>
        <div className="modal-actions"><Button onClick={() => setShowForm(false)}>取消</Button><Button type="primary" loading={generating} onClick={create}>生成临时报告</Button></div>
      </Modal>}

      {preview && <Modal title={preview.name} onClose={() => setPreview(null)} wide>
        <div className="report-preview">
          <div className="detail-meta"><span>来源方案：{preview.scheme_name}</span><span>统计窗口：{formatDateTime(preview.window_start)} 至 {formatDateTime(preview.window_end)}</span><span>舆情总量：{preview.total} 条</span></div>
          <p className="muted">本报告由 AI 基于系统真实统计和代表性原文生成，请复核后使用。</p>
          <Row gutter={[12, 12]} className="metric-section">{Object.entries(preview.facts.risk).map(([name, count]) => <Col xs={8} md={4} key={name}><Card size="small"><span>{name}</span><strong className="report-metric">{count}</strong></Card></Col>)}</Row>
          <Card size="small" title="舆情走势" className="report-chart"><div className="chart-wrap small"><ResponsiveContainer width="100%" height="100%"><LineChart data={preview.facts.trend}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="date" /><YAxis allowDecimals={false} /><Tooltip /><Line dataKey="count" name="舆情量" stroke="#1677FF" strokeWidth={3} dot={false} /></LineChart></ResponsiveContainer></div></Card>
          <Card size="small" title="处置情况"><Space wrap>{Object.entries(preview.facts.status_counts).map(([name, count]) => <span key={name}>{name} <strong>{count}</strong> 条</span>)}</Space>{preview.facts.comparison && <p className="muted">上一周期 {preview.facts.comparison.previous_total} 条，变化 {preview.facts.comparison.delta >= 0 ? '+' : ''}{preview.facts.comparison.delta} 条{preview.facts.comparison.percentage == null ? '，暂无百分比基期' : `（${preview.facts.comparison.percentage}%）`}</p>}</Card>
          {preview.chapters.map((chapter) => <section className="report-chapter" key={chapter.title}><h3>{chapter.title}</h3>{chapter.paragraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}</section>)}
          <section className="report-chapter"><h3>代表性原文</h3>{preview.facts.representatives.slice(0, 8).map((item) => <div className="representative-item" key={item.sentiment_id}><Space><RiskBadge level={item.risk_level} color={item.risk_color} colorValue={item.risk_color_value} /><StatusBadge status={item.status} /><span className="muted">舆情 #{item.sentiment_id} · {formatDateTime(item.created_at)}</span></Space><p>{item.content}</p></div>)}</section>
        </div>
      </Modal>}
    </div>
  )
}
