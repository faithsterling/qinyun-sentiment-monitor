import { useEffect, useState } from 'react'
import { Button, Card, Input, Select, Space } from 'antd'
import PageTable from '../components/PageTable'
import { Search } from 'lucide-react'
import { request } from '../api'
import type { OperationLog, Sentiment } from '../types'
import { SecondRangePicker } from '../components/DateTime'
import { formatDateTime } from '../utils/dateTime'

interface Props {
  onOpenSentiment: (item: Sentiment) => void
}

const initial = { keyword: '', action: '', operator: '', start: '', end: '' }

export default function Logs({ onOpenSentiment }: Props) {
  const [items, setItems] = useState<OperationLog[]>([])
  const [allItems, setAllItems] = useState<OperationLog[]>([])
  const [draft, setDraft] = useState(initial)
  const [applied, setApplied] = useState(initial)
  const [error, setError] = useState('')

  const load = () => {
    const params = new URLSearchParams()
    if (applied.keyword) params.set('keyword', applied.keyword)
    if (applied.action) params.set('action', applied.action)
    if (applied.operator) params.set('operator', applied.operator)
    if (applied.start) params.set('start', applied.start)
    if (applied.end) params.set('end', applied.end)
    request<OperationLog[]>(`/logs?${params.toString()}`).then(setItems).catch((e) => setError(e.message))
  }
  useEffect(() => { load() }, [applied])
  useEffect(() => { request<OperationLog[]>('/logs').then(setAllItems) }, [])

  const open = async (item: OperationLog) => {
    if (!item.target_sentiment_id) return
    try {
      const sentiment = await request<Sentiment>(`/sentiments/${item.target_sentiment_id}`)
      onOpenSentiment(sentiment)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  const actionTypes = Array.from(new Set(allItems.map((item) => item.action))).sort()

  return (
    <div>
      <div className="page-title-row"><div><h2>操作日志</h2><p>按对象、类型、时间和操作人检索关键操作，舆情对象直接展示内容摘要并可点击回溯。</p></div></div>
      <Card bordered={false} className="toolbar-card"><Space wrap>
        <Input prefix={<Search size={15} />} allowClear value={draft.keyword} onChange={(e) => setDraft({ ...draft, keyword: e.target.value })} placeholder="按操作对象或内容摘要模糊检索" style={{ width: 250 }} />
        <Select value={draft.action} onChange={(value) => setDraft({ ...draft, action: value })} options={[{ value: '', label: '全部操作类型' }, ...actionTypes.map((action) => ({ value: action, label: action }))]} />
        <Input allowClear value={draft.operator} onChange={(e) => setDraft({ ...draft, operator: e.target.value })} placeholder="按操作人模糊检索" style={{ width: 190 }} />
        <SecondRangePicker start={draft.start} end={draft.end} onChange={(start, end) => setDraft({ ...draft, start, end })} />
        <Button type="primary" onClick={() => setApplied({ ...draft })}>筛选</Button>
        <Button onClick={() => { setDraft(initial); setApplied(initial) }}>重置筛选条件</Button>
      </Space></Card>
      {error && <div className="error-banner">{error}</div>}
      <Card bordered={false}>
        <PageTable<OperationLog>
          rowKey="id" dataSource={items} pagination={{ pageSize: 20 }}
          columns={[
            { title: '操作对象', dataIndex: 'target', render: (value, item) => item.target_sentiment_id ? <Button type="link" className="log-object-link" onClick={() => open(item)}>{value}</Button> : <span className="content-cell">{value}</span> },
            { title: '操作类型', dataIndex: 'action', width: 180 },
            { title: '操作时间', dataIndex: 'created_at', width: 185, render: (value) => <span className="table-time">{formatDateTime(value)}</span> },
            { title: '操作人', key: 'operator', width: 150, render: (_, item) => <>{item.operator}{item.operator_account && <div className="muted">{item.operator_account}</div>}</> },
          ]}
        />
      </Card>
    </div>
  )
}
