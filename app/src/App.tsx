/** 应用入口：登录、品牌启动页、主导航、站内预警和个人密码管理。 */
import { useEffect, useState } from 'react'
import { Archive, BarChart3, Bell, FileText, KeyRound, ListChecks, LogOut, Radar, Settings, SlidersHorizontal } from 'lucide-react'
import Dashboard from './pages/Dashboard'
import Schemes from './pages/Schemes'
import Sentiments from './pages/Sentiments'
import Reports from './pages/Reports'
import Logs from './pages/Logs'
import SettingsPage from './pages/Settings'
import { clearSession, post, request, saveToken } from './api'
import { formatDateTime } from './utils/dateTime'
import { Button, Input } from 'antd'
import { Modal } from './components/Ui'
import type { Notice, Sentiment, User } from './types'
import './App.css'

const menu = [
  { id: 'dashboard', label: '舆情看板', icon: BarChart3, group: '舆情监测' },
  { id: 'sentiments', label: '舆情工作台', icon: ListChecks },
  { id: 'schemes', label: '方案管理', icon: Bell, group: '监控配置' },
  { id: 'business', label: '业务配置', icon: SlidersHorizontal },
  { id: 'reports', label: '报告中心', icon: FileText, group: '舆情报告' },
  { id: 'history', label: '历史回溯', icon: Archive },
  { id: 'logs', label: '操作日志', icon: FileText, group: '系统管理' },
  { id: 'settings', label: '用户与权限', icon: Settings },
]

type LoginResponse = { access_token: string; user: User }

function savedUser(): User | null {
  try { return JSON.parse(localStorage.getItem('sentiment_user') || 'null') } catch { return null }
}

export default function App() {
  const [user, setUser] = useState<User | null>(savedUser)
  const [loginForm, setLoginForm] = useState({ username: 'operator', password: '' })
  const [loginError, setLoginError] = useState('')
  const [loggingIn, setLoggingIn] = useState(false)
  const [page, setPage] = useState('dashboard')
  const [settingsTab, setSettingsTab] = useState<'roles' | 'password'>('roles')
  const [selected, setSelected] = useState<Sentiment | null>(null)
  const [showNotices, setShowNotices] = useState(false)
  const [notices, setNotices] = useState<Notice[]>([])
  const [unread, setUnread] = useState(0)
  const [showProfile, setShowProfile] = useState(false)
  const [profileForm, setProfileForm] = useState({ old_password: '', new_password: '', confirm: '' })
  const [profileError, setProfileError] = useState('')
  const [profileMessage, setProfileMessage] = useState('')

  const logout = async () => {
    try { await post('/auth/logout', {}) } catch { /* 本地会话仍需清理 */ }
    clearSession()
    setUser(null)
    setSelected(null)
  }

  useEffect(() => {
    const expired = () => { clearSession(); setUser(null) }
    window.addEventListener('auth-expired', expired)
    if (localStorage.getItem('sentiment_token')) {
      request<User>('/auth/me').then((current) => {
        setUser(current)
        localStorage.setItem('sentiment_user', JSON.stringify(current))
      }).catch(() => undefined)
    }
    return () => window.removeEventListener('auth-expired', expired)
  }, [])

  const login = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!loginForm.username || !loginForm.password) return
    setLoggingIn(true); setLoginError('')
    try {
      const result = await post<LoginResponse>('/auth/login', loginForm)
      saveToken(result.access_token)
      localStorage.setItem('sentiment_user', JSON.stringify(result.user))
      setUser(result.user)
      setLoginForm({ ...loginForm, password: '' })
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : String(error))
    } finally { setLoggingIn(false) }
  }

  const changeProfilePassword = async () => {
    setProfileError(''); setProfileMessage('')
    if (profileForm.new_password !== profileForm.confirm) {
      setProfileError('两次输入的新密码不一致')
      return
    }
    try {
      const result = await post<{ access_token: string }>('/auth/change-password', profileForm)
      saveToken(result.access_token)
      setProfileForm({ old_password: '', new_password: '', confirm: '' })
      setProfileMessage('密码已修改，其他登录会话已注销。')
    } catch (error) {
      setProfileError(error instanceof Error ? error.message : String(error))
    }
  }

  const loadNotices = async () => {
    const result = await request<{ unread: number; items: Notice[] }>('/notifications')
    setNotices(result.items); setUnread(result.unread)
  }

  const openNotices = async () => {
    setShowNotices(true)
    await loadNotices()
  }

  const openSentiment = (item: Sentiment) => { setSelected(item); setPage('sentiments') }

  const openNotice = async (notice: Notice) => {
    await post(`/notifications/${notice.id}/read`, {})
    const item = await request<Sentiment>(`/sentiments/${notice.sentiment_id}`)
    setShowNotices(false)
    openSentiment(item)
    setUnread((count) => Math.max(0, count - 1))
  }

  if (!user) return (
    <main className="login-page">
      <section className="login-visual">
        <svg className="login-network" viewBox="0 0 640 640" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
          <defs>
            <radialGradient id="globeGlow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#39A0FF" stopOpacity=".34" />
              <stop offset="62%" stopColor="#1C58B8" stopOpacity=".12" />
              <stop offset="100%" stopColor="#0B1B3C" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx="250" cy="352" r="212" fill="url(#globeGlow)" />
          <g fill="none" stroke="#3D7BFF" strokeOpacity=".38">
            <circle cx="250" cy="352" r="212" />
            <ellipse cx="250" cy="352" rx="212" ry="122" />
            <ellipse cx="250" cy="352" rx="122" ry="212" />
            <ellipse cx="250" cy="352" rx="64" ry="212" />
            <ellipse cx="250" cy="352" rx="212" ry="62" />
          </g>
          <g stroke="#6FB0FF" strokeOpacity=".55" strokeWidth="1">
            <line x1="96" y1="286" x2="196" y2="214" /><line x1="196" y1="214" x2="322" y2="252" />
            <line x1="322" y1="252" x2="404" y2="196" /><line x1="404" y1="196" x2="470" y2="266" />
            <line x1="96" y1="286" x2="150" y2="400" /><line x1="150" y1="400" x2="322" y2="252" />
            <line x1="150" y1="400" x2="262" y2="486" /><line x1="262" y1="486" x2="420" y2="452" />
            <line x1="420" y1="452" x2="470" y2="266" /><line x1="322" y1="252" x2="420" y2="452" />
            <line x1="196" y1="214" x2="150" y2="400" />
          </g>
          <g fill="#CFE4FF">
            <circle cx="96" cy="286" r="4" /><circle cx="196" cy="214" r="5" /><circle cx="322" cy="252" r="5" />
            <circle cx="404" cy="196" r="4" /><circle cx="470" cy="266" r="4" /><circle cx="150" cy="400" r="4" />
            <circle cx="262" cy="486" r="4" /><circle cx="420" cy="452" r="5" />
          </g>
          <g fill="#7FB4FF" fillOpacity=".8">
            <circle cx="60" cy="120" r="2" /><circle cx="520" cy="96" r="2" /><circle cx="560" cy="380" r="2" />
            <circle cx="120" cy="560" r="2" /><circle cx="470" cy="560" r="2" /><circle cx="300" cy="80" r="2" />
          </g>
        </svg>
        <span className="login-watermark" aria-hidden="true">新华</span>
        <div className="login-hero-content">
          <div className="login-brand-line">
            <span className="login-radar-icon" aria-hidden="true"><Radar size={28} strokeWidth={1.8} /></span>
            <div className="login-eyebrow">陕西新华传媒集团·舆情中心</div>
          </div>
          <h1>舆情监控与智能辅助处置平台</h1>
          <p>多维信息汇聚 · 智能风险研判 · 协同预警处置</p>
          <ul className="login-points">
            <li><i />多维信息汇聚，提升风险发现效率</li>
            <li><i />智能分析研判，辅助识别舆情风险</li>
            <li><i />预警协同处置，支撑品牌声誉管理</li>
          </ul>
        </div>
      </section>
      <section className="login-form-wrap">
        <form onSubmit={login} className="login-form">
          <h2>欢迎使用</h2>
          <p>陕西新华传媒集团舆情监控和预警系统</p>
          <label>账号<input value={loginForm.username} onChange={(e) => setLoginForm({ ...loginForm, username: e.target.value })} placeholder="请输入系统账号" autoComplete="username" /></label>
          <label>密码<Input.Password value={loginForm.password} onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })} placeholder="请输入账号密码" autoComplete="current-password" /></label>
          {loginError && <div className="error-banner">{loginError}</div>}
          <Button type="primary" htmlType="submit" loading={loggingIn} block>立即登录</Button>
          <small>账号和密码由超级管理员分配。首次登录后请修改初始密码。</small>
        </form>
      </section>
    </main>
  )

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="side-brand"><span className="brand-mark small xinhua-logo" title="新华文字徽标"><strong>新</strong></span><div><strong>舆情监控</strong><small>陕西新华传媒集团</small></div></div>
        <nav>{menu.map(({ id, label, icon: Icon, group }) => <div key={id}>{group && <div className="nav-group">{group}</div>}<button className={page === id ? 'active' : ''} onClick={() => { setPage(id); if (id === 'settings') setSettingsTab('roles') }}><Icon size={17} /><span>{label}</span></button></div>)}</nav>
      </aside>
      <div className="main-shell">
        <header className="topbar"><div className="crumb">陕西新华传媒集团舆情监控 <span>/</span> {menu.find((item) => item.id === page)?.label}</div><div className="user-area"><button className="icon-btn" title="站内预警" onClick={openNotices}><Bell size={18} />{unread > 0 && <i />}</button><span className="avatar">{user.name.slice(0, 1)}</span><button className="user-role profile-button" onClick={() => setShowProfile(true)}>{user.role_name || (user.role === 'superadmin' ? '系统管理员' : '运营人员')}<small>{user.name} · {user.department || user.username}</small></button><button className="topbar-password" onClick={() => { setSettingsTab('password'); setPage('settings') }}><KeyRound size={16} /> 修改密码</button><button className="logout" onClick={logout}><LogOut size={16} /> 退出</button></div></header>
        <main className="content">
          {page === 'dashboard' && <Dashboard onOpenSentiment={openSentiment} onNavigate={setPage} />}
          {page === 'schemes' && <Schemes />}
          {page === 'business' && <SettingsPage currentUser={user} onPasswordChanged={saveToken} initialTab="levels" />}
          {page === 'sentiments' && <Sentiments selected={selected} onSelect={setSelected} />}
          {page === 'history' && <Sentiments selected={selected} onSelect={setSelected} history />}
          {page === 'reports' && <Reports />}
          {page === 'logs' && <Logs onOpenSentiment={openSentiment} />}
          {page === 'settings' && <SettingsPage currentUser={user} onPasswordChanged={saveToken} initialTab={settingsTab} />}
        </main>
      </div>
      {showNotices && <Modal title={`站内预警${unread ? `（${unread} 条未读）` : ''}`} onClose={() => setShowNotices(false)}>
        <div className="modal-actions"><Button onClick={() => post('/notifications/read-all', {}).then(loadNotices)}>全部标为已读</Button></div>
        {notices.length === 0 ? <p className="muted">暂无站内预警。</p> : notices.map((notice) => <button className="alert-item" key={notice.id} onClick={() => openNotice(notice)}><span><strong>{notice.is_read ? '' : '【未读】'}{notice.title}</strong><small>{notice.content}</small><small>{formatDateTime(notice.created_at)}</small></span></button>)}
      </Modal>}
      {showProfile && <Modal title="个人信息与修改密码" onClose={() => setShowProfile(false)}>
        <div className="profile-summary"><p>当前账号：<strong>{user.username}</strong></p><p>姓名：{user.name}</p><p>部门：{user.department || '未设置'}</p><p>角色：{user.role_name || user.role}</p></div>
        <div className="divider" />
        <label className="field"><span>原密码</span><Input.Password value={profileForm.old_password} onChange={(e) => setProfileForm({ ...profileForm, old_password: e.target.value })} /></label>
        <label className="field"><span>新密码</span><Input.Password value={profileForm.new_password} onChange={(e) => setProfileForm({ ...profileForm, new_password: e.target.value })} placeholder="8–16位，大小写字母+数字+特殊符号" /></label>
        <label className="field"><span>再次输入新密码</span><Input.Password value={profileForm.confirm} onChange={(e) => setProfileForm({ ...profileForm, confirm: e.target.value })} /></label>
        {profileError && <div className="error-banner">{profileError}</div>}
        {profileMessage && <div className="confirm-box">{profileMessage}</div>}
        <div className="modal-actions"><Button onClick={() => setShowProfile(false)}>关闭</Button><Button type="primary" onClick={changeProfilePassword}>修改密码</Button></div>
      </Modal>}
    </div>
  )
}
