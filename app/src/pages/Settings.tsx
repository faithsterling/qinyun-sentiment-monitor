import { useEffect, useState } from 'react'
import { Button, Card, Checkbox, ColorPicker, Input, Select, Space, Switch, message } from 'antd'
import PageTable from '../components/PageTable'
import { Plus, Save, Trash2 } from 'lucide-react'
import { del, post, put, request } from '../api'
import type { BusinessTag, ModelStatus, Platform, RiskLevel, Role, User } from '../types'
import { Field, Modal } from '../components/Ui'
import { SecondRangePicker } from '../components/DateTime'
import { formatDateTime } from '../utils/dateTime'
import { presetRiskColors, riskColorHex } from '../utils/riskColors'

const allTabs = [['levels', '风险等级'], ['tags', '业务标签'], ['roles', '角色权限'], ['users', '账号管理'], ['platforms', '模型与数据源'], ['password', '修改密码']] as const
type Tab = typeof allTabs[number][0]
const emptyNewUser = { username: '', name: '', department: '', role: 'operator', password: '' }
const emptyUserFilters = { keyword: '', department: '', role: '', active: '', start: '', end: '' }
const emptyLevel = { name: '', description: '', color: 'purple', color_value: '' }

function RiskColorEditor({ color, colorValue, onChange }: { color: string; colorValue?: string | null; onChange: (color: string, colorValue: string) => void }) {
  return <>
    <Field label="标识颜色"><Select style={{ width: '100%' }} value={color} onChange={(value) => onChange(value, value === 'other' ? colorValue || '#7E22CE' : '')} options={[
      ...presetRiskColors.map((item) => ({ value: item.value, label: <span className="color-option"><i style={{ backgroundColor: item.hex }} />{item.label}</span> })),
      { value: 'other', label: '自定义颜色' },
    ]} /></Field>
    {color === 'other' && <Field label="自定义颜色" hint="可拖动色板选色，也可输入 #RRGGBB 格式的颜色代码。"><ColorPicker showText value={colorValue || '#7E22CE'} onChange={(value) => onChange('other', value.toHexString().toUpperCase())} /></Field>}
  </>
}

interface Props {
  currentUser: User
  onPasswordChanged: (token: string) => void
  initialTab?: Tab
}

export default function Settings({ currentUser, onPasswordChanged, initialTab }: Props) {
  const permissions = currentUser.permissions || (currentUser.role === 'superadmin' ? ['p1', 'p2', 'p3', 'p4', 'p5', 'p6', 'p7'] : ['p1', 'p2', 'p3', 'p5'])
  const canAdmin = permissions.includes('p6')
  const tabs = allTabs.filter(([id]) => {
    if (initialTab === 'levels') return ['levels', 'tags', 'platforms'].includes(id)
    if (initialTab === 'password') return id === 'password'
    return ['roles', 'users'].includes(id) && canAdmin
  })
  const [tab, setTab] = useState<Tab>(initialTab || (canAdmin ? 'roles' : 'levels'))
  const [levels, setLevels] = useState<RiskLevel[]>([])
  const [tags, setTags] = useState<BusinessTag[]>([])
  const [users, setUsers] = useState<User[]>([])
  const [userDirectory, setUserDirectory] = useState<User[]>([])
  const [roles, setRoles] = useState<Role[]>([])
  const [permissionDefinitions, setPermissionDefinitions] = useState<{ code: string; name: string }[]>([])
  const [platforms, setPlatforms] = useState<Platform[]>([])
  const [model, setModel] = useState<ModelStatus | null>(null)
  const [editing, setEditing] = useState<RiskLevel | null>(null)
  const [showLevelForm, setShowLevelForm] = useState(false)
  const [levelForm, setLevelForm] = useState(emptyLevel)
  const [deletingLevel, setDeletingLevel] = useState<RiskLevel | null>(null)
  const [confirmSave, setConfirmSave] = useState(false)
  const [showTagForm, setShowTagForm] = useState(false)
  const [tagForm, setTagForm] = useState({ name: '', remark: '' })
  const [tagKeyword, setTagKeyword] = useState('')
  const [appliedTagKeyword, setAppliedTagKeyword] = useState('')
  const [newUser, setNewUser] = useState(emptyNewUser)
  const [showNewUser, setShowNewUser] = useState(false)
  const [userFilters, setUserFilters] = useState(emptyUserFilters)
  const [appliedUserFilters, setAppliedUserFilters] = useState(emptyUserFilters)
  const [editingUser, setEditingUser] = useState<User | null>(null)
  const [userForm, setUserForm] = useState({ name: '', department: '', role: 'operator', password: '' })
  const [roleForm, setRoleForm] = useState<{ id?: number; name: string; description: string; permissions: string[] }>({ name: '', description: '', permissions: [] })
  const [showRoleForm, setShowRoleForm] = useState(false)
  const [deletingRole, setDeletingRole] = useState<Role | null>(null)
  const [passwordForm, setPasswordForm] = useState({ old_password: '', new_password: '', confirm: '' })
  const [messageText, setMessageText] = useState('')
  const [error, setError] = useState('')
  const [messageApi, contextHolder] = message.useMessage()

  const loadUsers = (filters = appliedUserFilters) => {
    if (!canAdmin) return
    const params = new URLSearchParams()
    if (filters.keyword) params.set('keyword', filters.keyword)
    if (filters.department) params.set('department', filters.department)
    if (filters.role) params.set('role', filters.role)
    if (filters.active) params.set('active', filters.active)
    if (filters.start) params.set('start', filters.start)
    if (filters.end) params.set('end', filters.end)
    request<User[]>(`/users?${params.toString()}`).then(setUsers).catch((e) => setError(e.message))
  }

  const load = () => {
    request<RiskLevel[]>('/risk-levels').then(setLevels)
    request<BusinessTag[]>('/tags').then(setTags)
    request<Platform[]>('/platforms').then(setPlatforms)
    if (canAdmin) {
      request<User[]>('/users').then(setUserDirectory)
      request<{ permission_definitions: { code: string; name: string }[]; items: Role[] }>('/roles').then((result) => { setRoles(result.items); setPermissionDefinitions(result.permission_definitions) })
      request<ModelStatus>('/model-status').then(setModel)
      loadUsers()
    }
  }
  useEffect(() => { load() }, [canAdmin])
  useEffect(() => { loadUsers() }, [appliedUserFilters])
  useEffect(() => { if (initialTab) setTab(initialTab) }, [initialTab])

  const run = async (action: () => Promise<void>) => {
    setError(''); setMessageText('')
    try { await action(); messageApi.success('操作已完成') } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }

  const saveLevel = () => run(async () => {
    if (!editing) return
    await put(`/risk-levels/${editing.id}`, { name: editing.name, color: editing.color, color_value: editing.color_value || '', description: editing.description, confirm: true })
    setEditing(null); setConfirmSave(false); load()
  })

  const saveNewLevel = () => run(async () => {
    await post('/risk-levels', levelForm)
    setLevelForm(emptyLevel)
    setShowLevelForm(false)
    load()
  })

  const saveNewTag = () => run(async () => {
    await post('/tags', tagForm)
    setTagForm({ name: '', remark: '' })
    setShowTagForm(false)
    load()
  })

  const deleteLevel = () => run(async () => {
    if (!deletingLevel) return
    await del(`/risk-levels/${deletingLevel.id}`)
    setDeletingLevel(null)
    load()
  })

  const addUser = () => run(async () => {
    await post('/users', newUser)
    setNewUser(emptyNewUser)
    setShowNewUser(false)
    load()
  })

  const openUserEdit = (user: User) => {
    setEditingUser(user)
    setUserForm({ name: user.name, department: user.department || '', role: user.role, password: '' })
  }

  const saveUser = () => run(async () => {
    if (!editingUser) return
    await put(`/users/${editingUser.id}`, userForm)
    setEditingUser(null); load()
  })

  const saveRole = () => run(async () => {
    const body = { name: roleForm.name, description: roleForm.description, permissions: roleForm.permissions }
    if (roleForm.id) await put(`/roles/${roleForm.id}`, body)
    else await post('/roles', body)
    setShowRoleForm(false); load()
  })

  const changePassword = () => run(async () => {
    if (passwordForm.new_password !== passwordForm.confirm) throw new Error('两次输入的新密码不一致')
    const result = await post<{ access_token: string }>('/auth/change-password', passwordForm)
    onPasswordChanged(result.access_token)
    setPasswordForm({ old_password: '', new_password: '', confirm: '' })
    setMessageText('密码已修改，其他登录会话已注销。')
  })

  const departments = Array.from(new Set(userDirectory.map((user) => user.department).filter(Boolean))).sort()
  const filteredTags = tags.filter((tag) => !appliedTagKeyword || tag.name.includes(appliedTagKeyword))

  return (
    <div>
      {contextHolder}
      <div className="page-title-row"><div>
        <h2>{initialTab === 'levels' ? '业务配置' : initialTab === 'password' ? '修改密码' : '用户与权限'}</h2>
        <p>{initialTab === 'levels' ? '维护风险判定、业务标签、模型状态与数据源预留；账号及权限独立管理。' : initialTab === 'password' ? '修改当前登录账号密码，其他登录会话将被注销。' : '角色可新增、编辑和删除，权限逐项配置；业务字典与账号审计分开管理。'}</p>
        {canAdmin && !['levels', 'password'].includes(initialTab || '') && tab === 'roles' && <Button className="page-title-action" type="primary" onClick={() => { setRoleForm({ name: '', description: '', permissions: [] }); setShowRoleForm(true) }}><Plus size={15} /> 新建角色</Button>}
      </div></div>
      <div className="tabs">{tabs.map(([id, label]) => <button key={id} className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>{label}</button>)}</div>
      {error && <div className="error-banner">{error}</div>}
      {messageText && <div className="confirm-box">{messageText}</div>}

      {tab === 'roles' && canAdmin && <Card bordered={false}>
        <PageTable<Role>
          rowKey="id" dataSource={roles} pagination={false}
          columns={[
            { title: '角色名称', dataIndex: 'name', render: (value, role) => <><strong>{value}</strong>{role.builtin && <span className="muted">（内置）</span>}</> },
            { title: '角色说明', dataIndex: 'description', render: (value) => value || '—' },
            { title: '已授权限', key: 'permissions', width: 110, render: (_, role) => `${role.permissions.length} / ${permissionDefinitions.length}` },
            { title: '关联账号', dataIndex: 'account_count', width: 100, render: (value) => `${value} 个` },
            { title: '操作', key: 'action', width: 170, render: (_, role) => <Space><Button type="link" onClick={() => { setRoleForm({ id: role.id, name: role.name, description: role.description, permissions: role.permissions }); setShowRoleForm(true) }}>编辑</Button>{!role.builtin && <Button type="link" danger onClick={() => setDeletingRole(role)}>删除</Button>}</Space> },
          ]}
        />
        <p className="muted">系统管理员不可删除、不可重命名，但权限项可按需调整。删除自定义角色后，关联账号需重新分配角色。</p>
      </Card>}

      {tab === 'levels' && <Card bordered={false}>
        <div className="section-title"><div><h3>风险等级判定说明</h3><p>修改后只影响后续判断，不重新计算历史信息。</p>{canAdmin && <Button className="section-action" type="primary" onClick={() => { setLevelForm(emptyLevel); setShowLevelForm(true) }}><Plus size={15} /> 新增风险等级</Button>}</div></div>
        <PageTable<RiskLevel> rowKey="code" dataSource={levels} pagination={false} columns={[
          { title: '等级', dataIndex: 'name', render: (value, level) => <span className={`risk-level-name risk-color-${level.color}`}><i style={{ backgroundColor: riskColorHex(level.color, level.color_value, level.name) }} />{value}</span> },
          { title: '判定说明', dataIndex: 'description' },
          { title: '类型', dataIndex: 'builtin', width: 100, render: (value) => value ? '系统预置' : '自定义' },
          { title: '版本', dataIndex: 'version', width: 80, render: (value) => `v${value}` },
          { title: '操作', key: 'action', width: 150, render: (_, level) => canAdmin && <Space><Button type="link" onClick={() => { setEditing(level); setConfirmSave(false) }}>编辑</Button>{!level.builtin && <Button type="link" danger onClick={() => setDeletingLevel(level)}>删除</Button>}</Space> },
        ]} />
      </Card>}

      {tab === 'tags' && <Card bordered={false}>
        <div className="section-title"><div><h3>业务标签</h3><p>预置标签可重命名但不可删除，自定义标签删除后历史记录显示“未分类”。</p>{canAdmin && <Button className="section-action" type="primary" onClick={() => { setTagForm({ name: '', remark: '' }); setShowTagForm(true) }}><Plus size={15} /> 新增业务标签</Button>}</div></div>
        <Space wrap className="inline-form"><Input allowClear value={tagKeyword} onChange={(event) => setTagKeyword(event.target.value)} placeholder="按业务标签名称检索" style={{ width: 240 }} /><Button type="primary" onClick={() => setAppliedTagKeyword(tagKeyword.trim())}>筛选</Button><Button onClick={() => { setTagKeyword(''); setAppliedTagKeyword('') }}>重置筛选条件</Button><span className="muted">共 {filteredTags.length} 个标签</span></Space>
        <div className="tag-management">{filteredTags.map((tag) => <div className="tag-row" key={tag.id}><span><strong>{tag.name}</strong><small>{tag.remark || '暂无备注'}</small><small>{tag.builtin ? '系统预置' : '自定义'} · 使用 {tag.used_count} 次</small></span><span className="tag-row-actions">{canAdmin && <><Button type="link" onClick={() => { const name = prompt('请输入新的标签名称', tag.name); if (name) run(async () => { await put(`/tags/${tag.id}`, { name }); load() }) }}>重命名</Button>{!tag.builtin && <Button type="link" danger onClick={() => run(async () => { await del(`/tags/${tag.id}`); load() })}><Trash2 size={15} /></Button>}</>}</span></div>)}</div>
      </Card>}

      {tab === 'users' && canAdmin && <>
        <Card bordered={false} size="small" className="admin-info-card" title="管理员信息"><Space wrap><span>当前账号：<strong>{currentUser.username}</strong></span><span>姓名：{currentUser.name}</span><span>部门：{currentUser.department || '未设置'}</span><span>角色：{currentUser.role_name || currentUser.role}</span></Space></Card>
        <div className="section-title"><div><h3>其他账号管理</h3><p className="muted">除 admin 外，新增账号使用 11 位数字手机号。</p><Button className="section-action" type="primary" onClick={() => { setNewUser(emptyNewUser); setShowNewUser(true) }}><Plus size={15} /> 新增账号</Button></div></div>
        <Card bordered={false} className="toolbar-card account-filter-card"><Space wrap size={10}>
          <Input allowClear value={userFilters.keyword} onChange={(e) => setUserFilters({ ...userFilters, keyword: e.target.value })} placeholder="按账号、姓名模糊检索" style={{ width: 220 }} />
          <Select style={{ minWidth: 140 }} value={userFilters.department} onChange={(value) => setUserFilters({ ...userFilters, department: value })} options={[{ value: '', label: '全部部门' }, ...departments.map((value) => ({ value, label: value }))]} />
          <Select style={{ minWidth: 160 }} value={userFilters.role} onChange={(value) => setUserFilters({ ...userFilters, role: value })} options={[{ value: '', label: '全部角色' }, ...roles.map((role) => ({ value: role.code, label: role.name }))]} />
          <Select style={{ minWidth: 120 }} value={userFilters.active} onChange={(value) => setUserFilters({ ...userFilters, active: value })} options={[{ value: '', label: '全部状态' }, { value: 'true', label: '启用' }, { value: 'false', label: '停用' }]} />
          <SecondRangePicker start={userFilters.start} end={userFilters.end} onChange={(start, end) => setUserFilters({ ...userFilters, start, end })} />
          <Button type="primary" onClick={() => setAppliedUserFilters({ ...userFilters })}>筛选</Button>
          <Button onClick={() => { setUserFilters(emptyUserFilters); setAppliedUserFilters(emptyUserFilters) }}>重置筛选条件</Button>
        </Space></Card>
        <Card bordered={false}>
          <PageTable<User> rowKey="id" dataSource={users} pagination={false} columns={[
            { title: '账号', dataIndex: 'username', width: 140 },
            { title: '姓名', dataIndex: 'name', width: 110 },
            { title: '部门', dataIndex: 'department', width: 130, render: (value) => value || '—' },
            { title: '角色', key: 'role', width: 160, render: (_, user) => roles.find((role) => role.code === user.role)?.name || user.role_name || user.role || '未分配角色' },
            { title: '状态', dataIndex: 'active', width: 80, render: (value) => value ? '启用' : '停用' },
            { title: '创建时间', dataIndex: 'created_at', width: 180, render: (value) => <span className="table-time">{formatDateTime(value)}</span> },
            { title: '最近登录', dataIndex: 'last_login', width: 180, render: (value) => <span className="table-time">{formatDateTime(value)}</span> },
            { title: '操作', key: 'action', width: 150, fixed: 'right', render: (_, user) => user.id !== currentUser.id && <Space><Switch checked={user.active} onChange={() => run(async () => { await put(`/users/${user.id}/active`, { active: !user.active }); load() })} /><Button type="link" onClick={() => openUserEdit(user)}>编辑</Button></Space> },
          ]} scroll={{ x: 1250 }} />
        </Card>
      </>}

      {tab === 'platforms' && <Card bordered={false}>
        <div className="section-title"><h3>模型与数据源</h3><p>外部平台开关默认关闭且不可操作，适配器正式启用后方可使用。</p></div>
        {model && <div className="detail-meta"><span>模型接入状态：{model.mode === 'live' ? '连接中' : '未连接'}</span><span>研判模型：ECHO舆情研判模型</span><span>调用：{model.total_calls} 次</span><span>失败：{model.failed_calls} 次</span><span>最近耗时：{model.latest_latency_ms ?? '暂无'} ms</span></div>}
        <div className="platform-grid">{platforms.map((platform) => <article className="platform-card" key={platform.code}><div><h4>{platform.name}</h4><p>{platform.connection_status}{platform.is_reserved ? ' · 接口预留，暂未开通' : ''}</p></div><Switch checked={platform.enabled} disabled={platform.is_reserved || platform.code === 'shark'} onChange={() => run(async () => { await put(`/platforms/${platform.code}`, { enabled: !platform.enabled }); load() })} /></article>)}</div>
      </Card>}

      {tab === 'password' && <Card bordered={false}>
        <div className="section-title"><h3>修改当前账号密码</h3><p>密码须为 8–16 位，并同时包含大写字母、小写字母、数字和特殊符号。</p></div>
        <Field label="原密码"><Input.Password value={passwordForm.old_password} onChange={(e) => setPasswordForm({ ...passwordForm, old_password: e.target.value })} /></Field>
        <Field label="新密码"><Input.Password value={passwordForm.new_password} onChange={(e) => setPasswordForm({ ...passwordForm, new_password: e.target.value })} /></Field>
        <Field label="再次输入新密码"><Input.Password value={passwordForm.confirm} onChange={(e) => setPasswordForm({ ...passwordForm, confirm: e.target.value })} /></Field>
        <Button type="primary" onClick={changePassword}>确认修改密码</Button>
      </Card>}

      {showNewUser && <Modal title="新增账号" onClose={() => setShowNewUser(false)}>
        <div className="account-create-form">
          <Field label="账号（11 位数字手机号）"><Input value={newUser.username} onChange={(e) => setNewUser({ ...newUser, username: e.target.value })} placeholder="请输入 11 位数字手机号" maxLength={11} /></Field>
          <Field label="姓名" hint="最多 4 个汉字或 8 个字符。"><Input value={newUser.name} onChange={(e) => setNewUser({ ...newUser, name: e.target.value })} placeholder="请输入姓名" /></Field>
          <Field label="部门" hint="最多 20 个汉字或 40 个字符。"><Input value={newUser.department} onChange={(e) => setNewUser({ ...newUser, department: e.target.value })} placeholder="请输入部门" /></Field>
          <Field label="角色"><Select style={{ width: '100%' }} value={newUser.role} onChange={(value) => setNewUser({ ...newUser, role: value })} options={roles.map((role) => ({ value: role.code, label: role.name }))} /></Field>
          <Field label="初始密码" hint="8–16 位，必须包含大写字母、小写字母、数字和特殊符号。"><Input.Password value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} placeholder="请设置初始密码" /></Field>
          {error && <div className="error-banner">{error}</div>}
          <div className="modal-actions"><Button onClick={() => setShowNewUser(false)}>取消</Button><Button type="primary" onClick={addUser}>确认新增</Button></div>
        </div>
      </Modal>}

      {showTagForm && <Modal title="新增业务标签" onClose={() => setShowTagForm(false)}>
        <Field label="业务标签名称"><Input value={tagForm.name} onChange={(event) => setTagForm({ ...tagForm, name: event.target.value })} placeholder="请输入业务标签名称" maxLength={80} /></Field>
        <Field label="备注（选填）"><Input.TextArea rows={4} value={tagForm.remark} onChange={(event) => setTagForm({ ...tagForm, remark: event.target.value })} placeholder="说明该标签适用的业务场景" maxLength={500} /></Field>
        <div className="modal-actions"><Button onClick={() => setShowTagForm(false)}>取消</Button><Button type="primary" onClick={saveNewTag}>确定</Button></div>
      </Modal>}

      {showLevelForm && <Modal title="新增风险等级" onClose={() => setShowLevelForm(false)}>
        <Field label="等级名称"><Input value={levelForm.name} onChange={(e) => setLevelForm({ ...levelForm, name: e.target.value })} placeholder="例如：重点关注" /></Field>
        <RiskColorEditor color={levelForm.color} colorValue={levelForm.color_value} onChange={(color, color_value) => setLevelForm({ ...levelForm, color, color_value })} />
        <Field label="判定说明" hint="将作为后续模型判断的注入条件，不重新计算历史信息。"><Input.TextArea rows={5} value={levelForm.description} onChange={(e) => setLevelForm({ ...levelForm, description: e.target.value })} placeholder="说明哪些内容应判定为该等级" /></Field>
        <div className="modal-actions"><Button onClick={() => setShowLevelForm(false)}>取消</Button><Button type="primary" onClick={saveNewLevel}>确认新增</Button></div>
      </Modal>}

      {deletingLevel && <Modal title="删除自定义风险等级" onClose={() => setDeletingLevel(null)}>
        <p>确定删除「{deletingLevel.name}」吗？已有历史舆情使用的等级不可删除。</p>
        <div className="modal-actions"><Button onClick={() => setDeletingLevel(null)}>取消</Button><Button danger type="primary" onClick={deleteLevel}>确认删除</Button></div>
      </Modal>}

      {editing && <Modal title={`编辑风险等级：${editing.name}`} onClose={() => setEditing(null)}>
        <Field label="等级名称"><Input value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} /></Field>
        <RiskColorEditor color={editing.color} colorValue={editing.color_value} onChange={(color, color_value) => setEditing({ ...editing, color, color_value })} />
        <Field label="判定说明" hint="修改将作为后续判断的注入条件，不影响已经形成的信息。"><Input.TextArea rows={5} value={editing.description} onChange={(e) => setEditing({ ...editing, description: e.target.value })} /></Field>
        {!confirmSave ? <div className="modal-actions"><Button onClick={() => setEditing(null)}>取消</Button><Button type="primary" onClick={() => setConfirmSave(true)}><Save size={15} /> 保存修改</Button></div> : <div className="confirm-box"><strong>此修改会影响后续判断，但不会对已经形成的信息生效，确认保存吗？</strong><div className="modal-actions"><Button onClick={() => setConfirmSave(false)}>取消</Button><Button type="primary" onClick={saveLevel}>确认保存</Button></div></div>}
      </Modal>}

      {editingUser && <Modal title={`编辑账号：${editingUser.username}`} onClose={() => setEditingUser(null)}>
        <Field label="姓名"><Input value={userForm.name} onChange={(e) => setUserForm({ ...userForm, name: e.target.value })} /></Field>
        <Field label="部门"><Input value={userForm.department} onChange={(e) => setUserForm({ ...userForm, department: e.target.value })} /></Field>
        <Field label="角色"><Select style={{ width: '100%' }} value={userForm.role} onChange={(value) => setUserForm({ ...userForm, role: value })} options={roles.map((role) => ({ value: role.code, label: role.name }))} /></Field>
        <Field label="重置密码（选填）" hint="8–16 位，必须包含大写字母、小写字母、数字和特殊符号；留空则保持原密码。"><Input.Password value={userForm.password} onChange={(e) => setUserForm({ ...userForm, password: e.target.value })} /></Field>
        <div className="modal-actions"><Button onClick={() => setEditingUser(null)}>取消</Button><Button type="primary" onClick={saveUser}>保存修改</Button></div>
      </Modal>}

      {showRoleForm && <Modal title={roleForm.id ? '编辑角色' : '新建角色'} onClose={() => setShowRoleForm(false)}>
        {roleForm.id && roles.find((role) => role.id === roleForm.id)?.builtin && <p className="confirm-box">系统管理员为内置角色，不可删除、不可重命名，但权限项可调整。</p>}
        <Field label="角色名称"><Input disabled={roles.find((role) => role.id === roleForm.id)?.builtin} value={roleForm.name} onChange={(e) => setRoleForm({ ...roleForm, name: e.target.value })} placeholder="如：区域运营、数据看板访客" /></Field>
        <Field label="角色说明（选填）"><Input value={roleForm.description} onChange={(e) => setRoleForm({ ...roleForm, description: e.target.value })} placeholder="一句话描述该角色的职责范围" /></Field>
        <Field label="功能权限（可逐项勾选）"><Space className="inline-form"><Button onClick={() => setRoleForm({ ...roleForm, permissions: permissionDefinitions.map((item) => item.code) })}>全选</Button><Button onClick={() => setRoleForm({ ...roleForm, permissions: [] })}>清空</Button></Space><Checkbox.Group className="permission-grid" value={roleForm.permissions} onChange={(values) => setRoleForm({ ...roleForm, permissions: values as string[] })} options={permissionDefinitions.map((item) => ({ value: item.code, label: item.name }))} /></Field>
        <div className="modal-actions"><Button onClick={() => setShowRoleForm(false)}>取消</Button><Button type="primary" onClick={saveRole}>保存角色</Button></div>
      </Modal>}

      {deletingRole && <Modal title="删除角色" onClose={() => setDeletingRole(null)}>
        <p>确定删除角色「{deletingRole.name}」吗？该角色下有 {deletingRole.account_count} 个关联账号，删除后这些账号需要重新分配角色。</p>
        <div className="modal-actions"><Button onClick={() => setDeletingRole(null)}>取消</Button><Button danger type="primary" onClick={() => run(async () => { await request(`/roles/${deletingRole.id}`, { method: 'DELETE', body: JSON.stringify({ confirm: true }) }); setDeletingRole(null); load() })}>我已了解影响，确认删除</Button></div>
      </Modal>}
    </div>
  )
}
