import { useEffect, useMemo, useRef, useState } from 'react'
import { Button, Card, Checkbox, Input, Select, Space, Tabs, message } from 'antd'
import PageTable from '../components/PageTable'
import { Archive, Ban, Check, Clipboard, Clock3, Download, Plus, RotateCcw, Search, Sparkles } from 'lucide-react'
import { downloadFile, post, put, request } from '../api'
import type { BusinessTag, DispositionRecord, RiskLevel, Scheme, Sentiment } from '../types'
import { EmptyState, Field, Modal, RiskBadge, StatusBadge } from '../components/Ui'
import { SecondRangePicker } from '../components/DateTime'
import { formatDateTime } from '../utils/dateTime'

interface Props {
  selected: Sentiment | null
  onSelect: (item: Sentiment | null) => void
  history?: boolean
}

const emptyDraft = { q: '', risk: '', source: '', contentType: '', tagId: '', start: '', end: '' }
const statusTabs = [
  { key: 'all', label: '全部' },
  { key: 'pending', label: '待处理' },
  { key: 'processing', label: '后续跟进' },
  { key: 'pendingArchive', label: '待归档' },
  { key: 'archived', label: '已归档' },
  { key: 'ignored', label: '误报' },
]

const severityOrder = ['一般吐槽', '严重负面', '重大危机']

function riskActionLabel(level: string, aiLevel: string) {
  if (!severityOrder.includes(level) || !severityOrder.includes(aiLevel)) return `设为${level}`
  const difference = severityOrder.indexOf(level) - severityOrder.indexOf(aiLevel)
  if (difference === 0) return `维持${level}`
  return difference > 0 ? `升为${level}` : `降为${level}`
}

export default function Sentiments({ selected, onSelect, history = false }: Props) {
  const [items, setItems] = useState<Sentiment[]>([])
  const [allItems, setAllItems] = useState<Sentiment[]>([])
  const [schemes, setSchemes] = useState<Scheme[]>([])
  const [tags, setTags] = useState<BusinessTag[]>([])
  const [levels, setLevels] = useState<RiskLevel[]>([])
  const [draft, setDraft] = useState(emptyDraft)
  const [applied, setApplied] = useState(emptyDraft)
  const [schemeId, setSchemeId] = useState('')
  const [schemeSearch, setSchemeSearch] = useState('')
  const [statusTab, setStatusTab] = useState('all')
  const [archiveTab, setArchiveTab] = useState('archived')
  const [checked, setChecked] = useState<number[]>([])
  const [error, setError] = useState('')
  const [loadingAdvice, setLoadingAdvice] = useState(false)
  const [archiveTags, setArchiveTags] = useState<number[]>([])
  const [showArchiveModal, setShowArchiveModal] = useState(false)
  const [pendingRisk, setPendingRisk] = useState<string | null>(null)
  const [pendingStatus, setPendingStatus] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [showTagForm, setShowTagForm] = useState(false)
  const [newTagName, setNewTagName] = useState('')
  const [creatingTag, setCreatingTag] = useState(false)
  const [note, setNote] = useState('')
  const [confirmIgnore, setConfirmIgnore] = useState(false)
  const [batchConfirm, setBatchConfirm] = useState(false)
  const [batchLevel, setBatchLevel] = useState('')
  const [batchTag, setBatchTag] = useState('')
  const [authorHistory, setAuthorHistory] = useState<Sentiment[]>([])
  const [showAllAuthors, setShowAllAuthors] = useState(false)
  const [historyVisible, setHistoryVisible] = useState(false)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [lastDisposition, setLastDisposition] = useState<DispositionRecord | null>(null)
  const [messageApi, contextHolder] = message.useMessage()
  const loadSequence = useRef(0)

  const queryString = () => {
    const params = new URLSearchParams()
    if (applied.q) params.set('q', applied.q)
    if (applied.risk) params.set('risk_level', applied.risk)
    if (history) params.set('status', archiveTab === 'ignored' ? '已忽略' : '已归档')
    else if (statusTab === 'pending') params.set('status', '待处理')
    else if (statusTab === 'processing') params.set('status', '后续跟进')
    else if (statusTab === 'pendingArchive') params.set('status', '已处理')
    else if (statusTab === 'archived') params.set('status', '已归档')
    else if (statusTab === 'ignored') params.set('status', '已忽略')
    if (schemeId) params.set('scheme_id', schemeId)
    if (applied.source) params.set('source_channel', applied.source)
    if (applied.contentType) params.set('content_type', applied.contentType)
    if (applied.tagId) params.set('tag_id', applied.tagId)
    const dispositionTab = !history && ['processing', 'pendingArchive', 'archived', 'ignored'].includes(statusTab)
    if (dispositionTab) {
      params.set('sort', 'disposition')
      if (applied.start) params.set('operation_start', applied.start)
      if (applied.end) params.set('operation_end', applied.end)
    } else {
      if (applied.start) params.set('start', applied.start)
      if (applied.end) params.set('end', applied.end)
    }
    return params.toString()
  }

  const load = async () => {
    const sequence = ++loadSequence.current
    try {
      const result = await request<Sentiment[]>(`/sentiments?${queryString()}`)
      if (sequence === loadSequence.current) setItems(result)
    } catch (e) {
      if (sequence === loadSequence.current) setError(e instanceof Error ? e.message : String(e))
    }
  }
  useEffect(() => { load() }, [applied, schemeId, statusTab, history, archiveTab])
  useEffect(() => {
    request<Scheme[]>('/schemes').then(setSchemes)
    request<BusinessTag[]>('/tags').then(setTags)
    request<RiskLevel[]>('/risk-levels').then(setLevels)
    request<Sentiment[]>('/sentiments?limit=500').then(setAllItems)
  }, [])
  useEffect(() => {
    setAuthorHistory([])
    setShowAllAuthors(false)
    setHistoryVisible(false)
    setArchiveTags([])
    setPendingRisk(null)
    setPendingStatus(null)
  }, [selected?.sentiment_id])
  useEffect(() => {
    if (!selected) {
      setLastDisposition(null)
      return
    }
    let active = true
    request<DispositionRecord[]>(`/sentiments/${selected.sentiment_id}/disposition-history?limit=1`)
      .then((rows) => { if (active) setLastDisposition(rows[0] || null) })
      .catch(() => { if (active) setLastDisposition(null) })
    return () => { active = false }
  }, [selected?.sentiment_id, selected?.updated_at])

  const generate = async (item: Sentiment) => {
    setLoadingAdvice(true); setError('')
    try {
      const result = await post<{ advices: { content: string; reason: string }[] }>(`/sentiments/${item.sentiment_id}/advice`, { force: item.advices.length > 0 })
      onSelect({ ...item, advices: result.advices })
      load()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setLoadingAdvice(false) }
  }

  const copy = async (text: string) => {
    try { await navigator.clipboard.writeText(text); messageApi.success('已复制到剪贴板，可粘贴至目标平台手动发布') } catch { messageApi.error('复制失败，请手动选择文本复制') }
  }

  const createBusinessTag = async () => {
    setCreatingTag(true)
    setError('')
    try {
      const created = await post<BusinessTag>('/tags', { name: newTagName })
      setTags((current) => [...current, created])
      setArchiveTags((current) => [...current, created.id])
      setNewTagName('')
      setShowTagForm(false)
      messageApi.success('标签已新增并自动勾选')
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setCreatingTag(false)
    }
  }

  const updateStatus = async (item: Sentiment, nextStatus: string, tagIds: number[] = []) => {
    setError('')
    try {
      const updated = await post<Sentiment>(`/sentiments/${item.sentiment_id}/status`, {
        status: nextStatus, tag_ids: tagIds, note, confirm: nextStatus === '已忽略',
        risk_level: pendingRisk || undefined, disposition_status: '已处理',
      })
      const messages: Record<string, string> = { '后续跟进': '已标记为后续跟进', '已处理': '已标记为已处理', '已忽略': '已判为误报', '已归档': '归档成功', '待处理': '已恢复为待处理' }
      messageApi.success(messages[nextStatus] || '操作已成功')
      onSelect(updated); setNote(''); setArchiveTags([]); setPendingRisk(null); setPendingStatus(null); await load()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }

  const selectRisk = (riskLevel: string) => {
    setPendingRisk(riskLevel)
    setError('')
  }

  const submitDisposition = async () => {
    if (!selected || !pendingStatus) return
    setSubmitting(true)
    setError('')
    try {
      const updated = await post<Sentiment>(`/sentiments/${selected.sentiment_id}/submit`, {
        risk_level: pendingRisk || selected.risk_level,
        status: pendingStatus,
        note,
        confirm: pendingStatus === '已忽略',
      })
      const messages: Record<string, string> = { '后续跟进': '已保存为后续跟进', '已处理': '已保存为已处理', '已忽略': '已判为误报' }
      messageApi.success(messages[pendingStatus] || '提交成功')
      onSelect(updated)
      setPendingRisk(null)
      setPendingStatus(null)
      setNote('')
      await load()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setSubmitting(false)
    }
  }

  const toggleItemFocus = async (item: Sentiment) => {
    try {
      const updated = await put<Sentiment>(`/sentiments/${item.sentiment_id}/focus`, { is_focus: !item.is_focus })
      onSelect(updated); load()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }

  const toggleAuthorFocus = async (item: Sentiment) => {
    if (!item.author) return
    try {
      const result = await put<{ is_focus: boolean }>(`/authors/${item.author.id}/focus`, { is_focus: !item.author.is_focus })
      const nextFocus = item.focus_state === 'inherit' ? result.is_focus : item.is_focus
      onSelect({ ...item, is_focus: nextFocus, author: { ...item.author, is_focus: result.is_focus } })
      load()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }

  const loadAuthorHistory = async (item: Sentiment) => {
    if (historyVisible) {
      setHistoryVisible(false)
      return
    }
    if (!item.author) return
    setHistoryLoading(true)
    setError('')
    try {
      const result = await request<Sentiment[]>(`/authors/${item.author.id}/sentiments`)
      setAuthorHistory(result)
      setShowAllAuthors(false)
      setHistoryVisible(true)
      window.setTimeout(() => document.getElementById('author-history-panel')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 80)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setHistoryLoading(false)
    }
  }

  const batchIgnore = async () => {
    if (!batchConfirm) return
    for (const id of checked) {
      const item = items.find((row) => row.sentiment_id === id)
      if (item && !item.risk_reviewed) await post(`/sentiments/${id}/risk`, { risk_level: item.risk_level })
      await post(`/sentiments/${id}/status`, { status: '已忽略', confirm: true })
    }
    setChecked([]); setBatchConfirm(false); load()
  }
  const batchUpdateRisk = async () => {
    if (!batchLevel) return
    for (const id of checked) await post(`/sentiments/${id}/risk`, { risk_level: batchLevel })
    setChecked([]); setBatchLevel(''); load()
  }
  const batchArchive = async () => {
    if (!batchTag) return
    for (const id of checked) {
      const item = items.find((row) => row.sentiment_id === id)
      if (item && !item.risk_reviewed) await post(`/sentiments/${id}/risk`, { risk_level: item.risk_level })
      if (item && item.status !== '已处理') await post(`/sentiments/${id}/status`, { status: '已处理' })
      await post(`/sentiments/${id}/status`, { status: '已归档', tag_ids: [Number(batchTag)] })
    }
    setChecked([]); setBatchTag(''); load()
  }

  const schemeCounts = useMemo(() => Object.fromEntries(schemes.map((scheme) => [scheme.id, allItems.filter((item) => item.scheme_id === scheme.id).length])), [schemes, allItems])
  const visibleSchemes = schemes.filter((scheme) => !schemeSearch || scheme.name.includes(schemeSearch))
  const canArchive = selected && (pendingStatus || selected.status) === '已处理' && archiveTags.length > 0
  const canSubmit = Boolean(selected && pendingStatus && (pendingRisk || selected.risk_reviewed))

  const listContent = (
    <>
      <Card bordered={false} className="toolbar-card">
        <Space wrap size={10}>
          <Input prefix={<Search size={15} />} allowClear value={draft.q} onChange={(e) => setDraft({ ...draft, q: e.target.value })} placeholder="输入关键词检索舆情内容" style={{ width: 240 }} />
          <Select value={draft.risk} onChange={(value) => setDraft({ ...draft, risk: value })} options={[{ value: '', label: '全部风险等级' }, ...levels.map((l) => ({ value: l.name, label: l.name }))]} />
          <Select value={draft.source} onChange={(value) => setDraft({ ...draft, source: value })} options={[{ value: '', label: '全部来源' }, { value: 'shark', label: '内部信息' }, { value: 'gravity', label: '外部信息' }]} />
          <Select value={draft.contentType} onChange={(value) => setDraft({ ...draft, contentType: value })} options={[{ value: '', label: '全部内容' }, { value: 'post', label: '发帖内容监控' }, { value: 'comment', label: '评论监控' }]} />
          <Select value={draft.tagId} onChange={(value) => setDraft({ ...draft, tagId: value })} options={[{ value: '', label: '全部标签' }, ...tags.map((tag) => ({ value: String(tag.id), label: tag.name }))]} />
          <SecondRangePicker start={draft.start} end={draft.end} onChange={(start, end) => setDraft({ ...draft, start, end })} />
          <Button type="primary" onClick={() => setApplied({ ...draft })}>筛选</Button>
          <Button onClick={() => { setDraft(emptyDraft); setApplied(emptyDraft); setSchemeId(''); setStatusTab('all') }}>重置筛选条件</Button>
          <Button className="btn-export" icon={<Download size={15} />} onClick={() => downloadFile(`/sentiments/export?${queryString()}`, `舆情所选信息_${new Date().toISOString().slice(0, 10)}.xlsx`)}>导出所选信息</Button>
        </Space>
      </Card>
      {error && <div className="error-banner">{error}</div>}
      {!history && checked.length > 0 && <div className="batch-bar"><span>已选择 {checked.length} 条</span><Button onClick={() => setChecked([])}>取消选择</Button><Select value={batchLevel} onChange={setBatchLevel} placeholder="批量调整等级" options={levels.map((level) => ({ value: level.name, label: level.name }))} /><Button disabled={!batchLevel} onClick={batchUpdateRisk}>确认调级</Button><Select value={batchTag} onChange={setBatchTag} placeholder="选择归档标签" options={tags.map((tag) => ({ value: String(tag.id), label: tag.name }))} /><Button disabled={!batchTag} onClick={batchArchive}>批量归档</Button><Checkbox checked={batchConfirm} onChange={(e) => setBatchConfirm(e.target.checked)}>确认批量误报</Checkbox><Button danger disabled={!batchConfirm} onClick={batchIgnore}>判为误报忽略</Button></div>}
      <Card bordered={false}>
        <PageTable<Sentiment>
          rowKey="sentiment_id" dataSource={items} pagination={{ pageSize: 20, hideOnSinglePage: true }}
          rowSelection={history ? undefined : { selectedRowKeys: checked, onChange: (keys) => setChecked(keys as number[]) }}
          scroll={{ x: 1250 }}
          locale={{ emptyText: <EmptyState title={history ? '没有匹配的历史记录' : '没有匹配的舆情'} detail="可调整检索条件后重试。" /> }}
          columns={history ? [
            { title: '归档时间', dataIndex: 'updated_at', width: 175, render: (value) => <span className="table-time">{formatDateTime(value)}</span> },
            { title: '风险等级', dataIndex: 'risk_level', width: 110, render: (value, item) => <RiskBadge level={value} color={item.risk_color} colorValue={item.risk_color_value} /> },
            { title: '内容摘要', dataIndex: 'content', render: (value, item) => <Button type="link" className="table-content-link" onClick={() => onSelect(item)}>{value}</Button> },
            { title: '业务标签', key: 'tags', width: 150, render: (_, item) => item.tag_names?.length ? item.tag_names.join('、') : '未分类' },
            { title: '处置结果', dataIndex: 'status', width: 100, render: (value) => <StatusBadge status={value} /> },
            { title: '操作', key: 'action', width: 120, render: (_, item) => item.status === '已忽略' ? <Button type="link" onClick={() => updateStatus(item, '待处理')}><RotateCcw size={14} /> 撤销</Button> : <Button type="link" onClick={() => onSelect(item)}>查看</Button> },
          ] : [
            { title: '风险等级', dataIndex: 'risk_level', width: 105, render: (value, item) => <RiskBadge level={value} color={item.risk_color} colorValue={item.risk_color_value} /> },
            { title: '内容摘要', dataIndex: 'content', render: (value, item) => <Button type="link" className="table-content-link" onClick={() => onSelect(item)}>{item.is_focus && <span className="focus-tag">重点关注</span>}{value}</Button> },
            { title: '维度', dataIndex: 'content_type', width: 75, render: (value) => value === 'comment' ? '评论' : value === 'repost' ? '转发' : '帖子' },
            { title: '命中方案', dataIndex: 'scheme_name', width: 130, render: (value) => value },
            { title: '状态', dataIndex: 'status', width: 90, render: (value) => <StatusBadge status={value === '已处理' ? '待归档' : value} /> },
            ...(['processing', 'pendingArchive', 'archived', 'ignored'].includes(statusTab) ? [
              { title: '操作时间', dataIndex: 'disposition_at', width: 175, render: (value: string) => <span className="table-time">{formatDateTime(value)}</span> },
              { title: '处置人', dataIndex: 'disposition_by_name', width: 150, render: (value: string, item: Sentiment) => value || item.disposition_by || '—' },
            ] : []),
            { title: '采集时间', dataIndex: 'publish_time', width: 175, render: (_, item) => <span className="table-time">{formatDateTime(item.publish_time || item.received_time)}</span> },
            { title: '操作', key: 'action', width: 80, render: (_, item) => <Button type="link" onClick={() => onSelect(item)}>去处置</Button> },
          ]}
        />
      </Card>
    </>
  )

  return (
    <div>
      {contextHolder}
      <div className="page-title-row"><div><h2>{history ? '历史舆情回溯' : '舆情列表与检索'}</h2><p>{history ? '仅检索已完成归档的记录，误报记录单独管理。' : '进入列表的信息需要人工处理，点击“生成处理策略”后才调用模型。'}</p></div></div>
      {history ? <Tabs activeKey={archiveTab} onChange={setArchiveTab} items={[{ key: 'archived', label: '归档记录' }, { key: 'ignored', label: '误报记录' }]} /> : <Tabs activeKey={statusTab} onChange={setStatusTab} items={statusTabs} />}
      {!history ? <div className="sentiment-split">
        <aside className="scheme-tree"><Card bordered={false} title="方案列表"><Input allowClear prefix={<Search size={14} />} value={schemeSearch} onChange={(e) => setSchemeSearch(e.target.value)} placeholder="请输入方案名称" /><button className={!schemeId ? 'scheme-node active' : 'scheme-node'} onClick={() => setSchemeId('')}>全部方案 <span>{allItems.length}</span></button>{visibleSchemes.map((scheme) => <button key={scheme.id} className={schemeId === String(scheme.id) ? 'scheme-node active' : 'scheme-node'} onClick={() => setSchemeId(schemeId === String(scheme.id) ? '' : String(scheme.id))}>{scheme.name}<span>{schemeCounts[scheme.id] || 0}</span></button>)}</Card></aside>
        <section className="split-main">{listContent}</section>
      </div> : listContent}

      {selected && <Modal title="舆情处置工作台" onClose={() => onSelect(null)} wide>
        <div className="detail-grid">
          <section className="detail-main">
            <div className="detail-tags"><RiskBadge level={selected.risk_level} color={selected.risk_color} colorValue={selected.risk_color_value} /><StatusBadge status={selected.status} />{selected.is_focus && <span className="focus-tag">重点关注</span>}</div>
            <h3>{selected.title || '原帖内容'}</h3>
            <p className="original-text">{selected.content}</p>
            {selected.url && <a className="source-link" href={selected.url} target="_blank" rel="noreferrer">查看原帖</a>}
            <div className="detail-meta"><span>来源：{selected.source_channel === 'shark' ? '内部信息' : '外部信息'}</span><span>类型：{selected.content_type}</span><span>方案：{selected.scheme_name}</span><span>时间：{formatDateTime(selected.publish_time || selected.received_time)}</span></div>
            <div className="reason-box"><strong>AI 判别风险等级：{selected.ai_risk_level}</strong>{selected.risk_reason && <p>{selected.risk_reason}</p>}<small>研判模型：ECHO舆情研判模型 ｜ 判定条件版本：{selected.risk_version}{selected.risk_reviewed && ` ｜ 已复核：${selected.reviewed_by} · ${formatDateTime(selected.reviewed_at)}`}</small></div>
            <Field label="请复核风险等级" hint="先选择复核结果，点击底部提交后才保存；AI 原始等级不会被覆盖。"><Space wrap className="risk-review-buttons">{levels.map((level) => {
              const active = (pendingRisk || selected.risk_level) === level.name
              const customColor = level.color_value
              return <Button key={level.code} className={`risk-review-button risk-color-${level.color}`} style={customColor ? { borderColor: customColor, backgroundColor: active ? customColor : `${customColor}14`, color: active ? '#FFF' : customColor } : undefined} type={active ? 'primary' : 'default'} onClick={() => selectRisk(level.name)}><i style={customColor ? { backgroundColor: customColor } : undefined} />{riskActionLabel(level.name, selected.ai_risk_level)}</Button>
            })}</Space></Field>
            <div className="advice-section">
              <div className="section-title"><h3>AI 处理策略（非必选）</h3><Button type="primary" loading={loadingAdvice} onClick={() => generate(selected)}><Sparkles size={16} />{selected.advices.length ? '重新生成处理策略' : '生成处理策略'}</Button></div>
              <p className="muted">仅在点击后调用模型，生成 2–3 个文本回帖建议，不生成视频脚本。AI 生成，请核实后发布。</p>
              {selected.advices.length === 0 ? <div className="empty small">暂未生成处理建议</div> : selected.advices.map((advice, index) => (
                <Card className="advice-card" key={index} size="small"><div className="advice-head"><h4>建议 {index + 1}</h4><Button type="primary" icon={<Clipboard size={14} />} onClick={() => copy(advice.content)}>一键复制</Button></div><p>{advice.content}</p><small>{advice.reason}</small></Card>
              ))}
            </div>
          </section>
          <aside className="detail-side">
            <h3>发帖人信息</h3>
            <div className="author-card"><strong>{selected.author?.nickname || '未提供昵称'}</strong><span>ID：{selected.author?.external_id || '未提供'}</span><span>等级：{selected.author?.level || '未提供'}</span><p>{selected.author?.note || '暂无其他备注信息'}</p></div>
            <Button block onClick={() => toggleItemFocus(selected)}>{selected.is_focus ? '取消本条重点关注' : '标记本条重点关注'}</Button>
            {selected.author && <><Button block onClick={() => toggleAuthorFocus(selected)}>{selected.author.is_focus ? '取消作者重点关注' : '标记作者重点关注'}</Button><Button block loading={historyLoading} onClick={() => loadAuthorHistory(selected)}>{historyVisible ? '收起历史舆情' : '查看历史舆情'}</Button></>}
            {historyVisible && <div className="author-history-panel" id="author-history-panel">
              <div className="author-history-heading"><strong>作者历史舆情（共 {authorHistory.length} 条）</strong>{authorHistory.length > 6 && <Button type="link" size="small" onClick={() => setShowAllAuthors(!showAllAuthors)}>{showAllAuthors ? '收起至 6 条' : '展开全部'}</Button>}</div>
              {authorHistory.length === 0 ? <div className="empty small">该作者暂无历史舆情</div> : <div className={showAllAuthors ? 'author-history-list expanded' : 'author-history-list'}>{(showAllAuthors ? authorHistory : authorHistory.slice(0, 6)).map((item) => <Button className="author-history" key={item.sentiment_id} onClick={() => onSelect(item)}><span><strong>{item.risk_level} · {item.status}</strong><small>{item.content}</small></span></Button>)}</div>}
            </div>}
            <div className="detail-meta"><span>归档标签：{selected.tag_names?.length ? selected.tag_names.join('、') : selected.status === '已归档' ? '未分类' : '未归档'}</span></div>
          </aside>
        </div>
        <section className="disposition-bottom">
          <div className="last-disposition">
            <h3>上次处置记录</h3>
            {lastDisposition ? <div className="last-disposition-card">
              <div><span>处置人</span><strong>{lastDisposition.operator_name}（{lastDisposition.operator_username}）</strong></div>
              <div><span>处置时间</span><strong>{formatDateTime(lastDisposition.created_at)}</strong></div>
              <div className="last-disposition-risk"><span>处置等级</span><strong>AI 分析：{lastDisposition.ai_risk_level}<br />新处置：{riskActionLabel(lastDisposition.new_risk_level, lastDisposition.ai_risk_level)}</strong></div>
              <div><span>当前状态</span><strong>{lastDisposition.status === '已处理' ? '待归档' : lastDisposition.status === '已忽略' ? '误报' : lastDisposition.status}</strong></div>
            </div> : <div className="empty small">暂无处置记录</div>}
          </div>
          <div className="disposition-bottom-actions">
            <h3>处置操作</h3>
            <div className="disposition-steps">
              <span className={pendingRisk ? 'step now' : selected.risk_reviewed ? 'step done' : 'step now'}><i>{pendingRisk ? '1' : selected.risk_reviewed ? '✓' : '1'}</i>{pendingRisk ? '待提交分级' : selected.risk_reviewed ? '已分级' : '未分级'}</span>
              <span className={pendingStatus ? 'step now' : ['已处理', '已归档', '已忽略'].includes(selected.status) ? 'step done' : selected.risk_reviewed ? 'step now' : 'step'}><i>{pendingStatus ? '2' : ['已处理', '已归档', '已忽略'].includes(selected.status) ? '✓' : '2'}</i>{pendingStatus || (['已处理', '已归档', '已忽略'].includes(selected.status) ? '处理' : '待处理')}</span>
              <span className={selected.status === '已归档' || selected.status === '已忽略' ? 'step done' : 'step'}><i>{selected.status === '已归档' || selected.status === '已忽略' ? '✓' : '3'}</i>{(pendingStatus || selected.status) === '已忽略' ? '标记误判' : selected.status === '已归档' ? '已打标' : '打标'}</span>
            </div>
            {!selected.risk_reviewed && !pendingRisk && <p className="muted">请先选择复核等级，再选择处置方式。</p>}
            <div className="disposition-actions">
              <Button className="disposition-action processing-action" type={(pendingStatus || selected.status) === '后续跟进' ? 'primary' : 'default'} disabled={!selected.risk_reviewed && !pendingRisk} onClick={() => setPendingStatus('后续跟进')}><Clock3 size={16} /> 待继续跟进</Button>
              <Button className="disposition-action processed-action" type={(pendingStatus || selected.status) === '已处理' ? 'primary' : 'default'} disabled={!selected.risk_reviewed && !pendingRisk} onClick={() => setPendingStatus('已处理')}><Check size={16} /> 标记已处理</Button>
              {selected.status === '已处理' && !pendingStatus && <Button className="disposition-action archive-action" onClick={() => { setNote(''); setArchiveTags([]); setShowArchiveModal(true) }}><Archive size={16} /> 归档并打标</Button>}
              <Button className="disposition-action ignore-action" type={(pendingStatus || selected.status) === '已忽略' ? 'primary' : 'default'} disabled={!selected.risk_reviewed && !pendingRisk} onClick={() => setConfirmIgnore(true)}><Ban size={16} /> 判为误报忽略</Button>
              {selected.status === '已忽略' && !pendingStatus && <Button className="disposition-action" onClick={() => updateStatus(selected, '待处理')}><RotateCcw size={16} /> 撤销误报，恢复待处理</Button>}
            </div>
          </div>
        </section>
        <div className="disposition-submit-bar"><span>{pendingRisk || pendingStatus ? '当前为预提交状态，点击提交后才会保存。' : '复核与处置选择将在提交后生效。'}</span><Button type="primary" size="large" loading={submitting} disabled={!canSubmit} onClick={submitDisposition}>提交</Button></div>
      </Modal>}

      {showArchiveModal && selected && <Modal title="归档并添加业务标签" onClose={() => setShowArchiveModal(false)}>
        <Field label="业务标签（可多选，支持自定义新增）" hint="选择本次归档使用的业务标签，新增标签会自动勾选。"><div className="tag-selector">{tags.map((tag) => <Button key={tag.id} type={archiveTags.includes(tag.id) ? 'primary' : 'default'} onClick={() => setArchiveTags(archiveTags.includes(tag.id) ? archiveTags.filter((id) => id !== tag.id) : [...archiveTags, tag.id])}>{tag.name}</Button>)}<Button className="tag-add-button" onClick={() => setShowTagForm(true)}><Plus size={14} /> 自定义标签</Button></div></Field>
        <Field label="归档备注（选填）"><Input.TextArea rows={4} value={note} onChange={(e) => setNote(e.target.value)} placeholder="例如：已线下联系用户补偿，转为产品改进需求" /></Field>
        <div className="modal-actions"><Button onClick={() => setShowArchiveModal(false)}>取消</Button><Button type="primary" disabled={!canArchive} onClick={() => { setShowArchiveModal(false); updateStatus(selected, '已归档', archiveTags) }}><Archive size={16} /> 确认归档</Button></div>
      </Modal>}

      {showTagForm && <Modal title="新增自定义业务标签" onClose={() => setShowTagForm(false)}>
        <Field label="标签名称"><Input autoFocus value={newTagName} onChange={(e) => setNewTagName(e.target.value)} placeholder="如：售后补偿、竞品对比" onPressEnter={createBusinessTag} /></Field>
        <p className="muted">新增的标签会加入业务标签列表，并自动勾选，本次归档即可直接使用。</p>
        <div className="modal-actions"><Button onClick={() => setShowTagForm(false)}>取消</Button><Button type="primary" loading={creatingTag} disabled={!newTagName.trim()} onClick={createBusinessTag}>添加标签</Button></div>
      </Modal>}

      {confirmIgnore && selected && <Modal title="确认误报" onClose={() => setConfirmIgnore(false)}>
        <p>确定预选“判为误报忽略”吗？此时不会保存，仍需点击处置弹窗底部的提交按钮。</p>
        <div className="modal-actions"><Button onClick={() => setConfirmIgnore(false)}>取消</Button><Button danger type="primary" onClick={() => { setConfirmIgnore(false); setPendingStatus('已忽略') }}>确认预选</Button></div>
      </Modal>}
    </div>
  )
}
