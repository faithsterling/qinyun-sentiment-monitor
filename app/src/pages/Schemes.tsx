import { useEffect, useState } from 'react'
import { Button, Card, Cascader, Checkbox, Input, Select, Space, Switch, message } from 'antd'
import dayjs from 'dayjs'
import PageTable from '../components/PageTable'
import { PlusOutlined } from '@ant-design/icons'
import { del, post, put, request } from '../api'
import type { Scheme } from '../types'
import { EmptyState, Field, Modal } from '../components/Ui'
import { SecondDatePicker, SecondRangePicker } from '../components/DateTime'
import { formatDateTime } from '../utils/dateTime'
import { regionOptions, regionToText, regionToValue } from '../utils/regions'

const blank = {
  name: '', keywords: '', platforms: ['shark'], region: '全国', dimensions: ['post', 'comment'],
  report_frequency: '每周', report_window_start: '', report_window_end: '', station_alert: true, enabled: true,
}

const emptyFilters = { keyword: '', status: 'all', timeField: 'created_at' as 'created_at' | 'updated_at', start: '', end: '' }

export default function Schemes() {
  const [items, setItems] = useState<Scheme[]>([])
  const [error, setError] = useState('')
  const [filters, setFilters] = useState(emptyFilters)
  const [appliedFilters, setAppliedFilters] = useState(emptyFilters)
  const [showForm, setShowForm] = useState(false)
  const [editing, setEditing] = useState<Scheme | null>(null)
  const [form, setForm] = useState(blank)
  const [deleting, setDeleting] = useState<Scheme | null>(null)
  const [messageApi, contextHolder] = message.useMessage()

  const load = () => request<Scheme[]>('/schemes').then(setItems).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])

  const openCreate = () => { setEditing(null); setForm(blank); setShowForm(true); setError('') }
  const openEdit = (item: Scheme) => {
    setEditing(item)
    setForm({
      name: item.name, keywords: item.keywords.join(', '), platforms: item.platforms, region: item.region,
      dimensions: item.dimensions, report_frequency: item.report_frequency,
      report_window_start: item.report_window_start || '', report_window_end: item.report_window_end || '',
      station_alert: item.station_alert, enabled: item.enabled,
    })
    setShowForm(true); setError('')
  }
  const charCount = form.keywords.split(',').map((x) => x.trim()).filter(Boolean).reduce((sum, x) => sum + x.length, 0)

  const save = async () => {
    setError('')
    const body = {
      name: form.name, keywords: form.keywords.split(',').map((x) => x.trim()).filter(Boolean),
      platforms: form.platforms, region: form.region, dimensions: form.dimensions,
      report_frequency: form.report_frequency, report_window_start: form.report_window_start,
      report_window_end: form.report_window_end, station_alert: form.station_alert, enabled: form.enabled,
    }
    try {
      if (editing) await put(`/schemes/${editing.id}`, body)
      else await post('/schemes', body)
      setShowForm(false); load()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }

  const toggle = async (item: Scheme) => {
    try { await put(`/schemes/${item.id}`, { enabled: !item.enabled }); load() } catch (e) { messageApi.error(e instanceof Error ? e.message : String(e)) }
  }

  const remove = async () => {
    if (!deleting) return
    try { await del(`/schemes/${deleting.id}`); setDeleting(null); load() } catch (e) { setError(e instanceof Error ? e.message : String(e)); setDeleting(null) }
  }

  const filtered = items.filter((item) => {
    const matchesBase = (!appliedFilters.keyword || item.name.includes(appliedFilters.keyword))
      && (appliedFilters.status === 'all' || (appliedFilters.status === 'enabled' ? item.enabled : !item.enabled))
    if (!matchesBase) return false
    const rawTime = item[appliedFilters.timeField]
    const normalizedTime = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(rawTime) ? `${rawTime}Z` : rawTime
    const timestamp = dayjs(normalizedTime).valueOf()
    return (!appliedFilters.start || timestamp >= dayjs(appliedFilters.start).valueOf())
      && (!appliedFilters.end || timestamp <= dayjs(appliedFilters.end).endOf('second').valueOf())
  })

  return (
    <div>
      {contextHolder}
      <div className="page-title-row">
        <div>
          <h2>监控 / 预警方案管理</h2>
          <p>方案由本系统统一配置，多个关键词按交集命中，全部关键词合计不超过 100 字。</p>
          <Button className="page-title-action" type="primary" icon={<PlusOutlined />} onClick={openCreate}>创建监控方案</Button>
        </div>
      </div>
      <Card bordered={false} className="toolbar-card">
        <Space wrap>
          <Input.Search allowClear value={filters.keyword} onChange={(e) => setFilters({ ...filters, keyword: e.target.value })} placeholder="搜索方案名称" style={{ width: 220 }} />
          <Select value={filters.status} onChange={(value) => setFilters({ ...filters, status: value })} options={[{ value: 'all', label: '全部状态' }, { value: 'enabled', label: '启用中' }, { value: 'disabled', label: '已停用' }]} />
          <Select style={{ width: 150 }} value={filters.timeField} onChange={(value) => setFilters({ ...filters, timeField: value })} options={[{ value: 'created_at', label: '方案建立时间' }, { value: 'updated_at', label: '最近修改时间' }]} />
          <SecondRangePicker start={filters.start} end={filters.end} onChange={(start, end) => setFilters({ ...filters, start, end })} />
          <Button type="primary" onClick={() => setAppliedFilters({ ...filters })}>筛选</Button>
          <Button onClick={() => { setFilters(emptyFilters); setAppliedFilters(emptyFilters) }}>重置筛选条件</Button>
          <span className="muted">共 {filtered.length} 个方案</span>
        </Space>
      </Card>
      {error && <div className="error-banner">{error}</div>}
      <Card bordered={false}>
        <PageTable<Scheme>
          rowKey="id" dataSource={filtered} pagination={{ pageSize: 10, hideOnSinglePage: true }}
          locale={{ emptyText: <EmptyState title="还没有监控方案" detail="点击“创建监控方案”，设置关键词、平台、周期与提醒配置。" /> }}
          columns={[
            { title: '方案名称', dataIndex: 'name', width: 180, render: (value, item) => <div className={item.enabled ? 'scheme-name-cell enabled' : 'scheme-name-cell disabled'}><strong>{value}</strong><div className="muted">{item.enabled ? '启用中' : '已停用'}</div></div> },
            { title: '关键词与监控配置', key: 'config', render: (_, item) => <div className="scheme-config"><span>关键词：{item.keywords.join(' / ')}</span><span>平台：内部信息</span><span>地域：{item.region}</span><span>报告：{item.report_frequency}</span><span>站内信：{item.station_alert ? '开启' : '关闭'}</span></div> },
            { title: '建立时间', dataIndex: 'created_at', width: 180, render: (value, item) => <><span className="table-time">{formatDateTime(value)}</span><div className="muted">{item.created_by}</div></> },
            { title: '最近修改', dataIndex: 'updated_at', width: 180, render: (value, item) => <><span className="table-time">{formatDateTime(value)}</span><div className="muted">{item.updated_by}</div></> },
            { title: '操作', key: 'action', width: 210, render: (_, item) => <Space><Switch checked={item.enabled} onChange={() => toggle(item)} /><Button type="link" onClick={() => openEdit(item)}>编辑</Button><Button type="link" danger onClick={() => setDeleting(item)}>删除</Button></Space> },
          ]}
        />
      </Card>

      {showForm && <Modal title={editing ? `编辑方案：${editing.name}` : '创建监控方案'} onClose={() => setShowForm(false)}>
        <div className="form-grid scheme-form-grid">
          <Field label="方案名称"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="例如：春运" /></Field>
          <Field label={`监控关键词（${charCount} / 100 字）`} hint="多个关键词使用逗号分隔，全部命中才进入候选集合。"><Input.TextArea rows={3} value={form.keywords} onChange={(e) => setForm({ ...form, keywords: e.target.value })} placeholder="例如：农民工返乡, 2027" /></Field>
          <Field label="平台范围"><Select style={{ width: '100%' }} value={form.platforms[0] || 'shark'} onChange={(value) => setForm({ ...form, platforms: [value] })} options={[{ value: 'shark', label: '鲨鱼阅读（本期正式数据源）' }]} /></Field>
          <Field label="地域范围（省 / 市）" hint="覆盖全国；选择省份后可继续选择对应城市，支持输入搜索。"><Cascader style={{ width: '100%' }} options={regionOptions} value={regionToValue(form.region)} onChange={(value) => setForm({ ...form, region: regionToText(value as string[]) })} showSearch placeholder="请选择省份和城市" /></Field>
          <Field label="监控维度"><Checkbox.Group value={form.dimensions} onChange={(value) => setForm({ ...form, dimensions: value as string[] })} options={[{ value: 'post', label: '发帖内容监控' }, { value: 'comment', label: '评论监控' }]} /></Field>
          <Field label="报告频率"><Select style={{ width: '100%' }} value={form.report_frequency} onChange={(value) => setForm({ ...form, report_frequency: value })} options={['每天', '每周', '每月', '不生成'].map((value) => ({ value, label: value }))} /></Field>
          <Field label="统计开始时间（精确到秒）"><SecondDatePicker value={form.report_window_start} onChange={(value) => setForm({ ...form, report_window_start: value })} placeholder="请选择开始时间" /></Field>
          <Field label="统计结束时间（精确到秒）"><SecondDatePicker value={form.report_window_end} onChange={(value) => setForm({ ...form, report_window_end: value })} placeholder="请选择结束时间" /></Field>
          <Field label="站内提醒"><Checkbox checked={form.station_alert} onChange={(e) => setForm({ ...form, station_alert: e.target.checked })}>开启站内信提醒</Checkbox></Field>
          <Field label="启用状态"><Checkbox checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })}>保存后立即启用</Checkbox></Field>
        </div>
        {error && <div className="error-banner">{error}</div>}
        <div className="modal-actions"><Button onClick={() => setShowForm(false)}>取消</Button><Button type="primary" onClick={save}>保存并启用</Button></div>
      </Modal>}

      {deleting && <Modal title="删除监控方案" onClose={() => setDeleting(null)}>
        <p>确定要删除方案 <strong>「{deleting.name}」</strong> 吗？若方案已有历史舆情，请改为停用，以保留历史归属。</p>
        <div className="modal-actions"><Button onClick={() => setDeleting(null)}>取消</Button><Button danger type="primary" onClick={remove}>确认删除</Button></div>
      </Modal>}
    </div>
  )
}
