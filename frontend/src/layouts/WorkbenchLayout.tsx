import { useState, type ReactNode } from 'react'
import {
  Activity, Archive, ArrowUpRight, AudioLines, BookOpen, ChevronRight,
  FileClock, FlaskConical, GitBranch, LayoutDashboard, Menu,
  FileText, PenLine, Radio, Settings2, Wrench, X, Zap,
} from 'lucide-react'
import { useApi } from '../hooks/useApi'
import type { RuntimeInfo } from '../types/workbench'

const primary = [
  { path: '/overview', label: '项目总览', icon: LayoutDashboard },
  { path: '/playground', label: 'Agent Playground', icon: FlaskConical },
  { path: '/observability', label: '可观测中心', icon: Activity },
  { path: '/tools', label: 'Tool Registry', icon: Wrench },
]

// 数据源注册已合并到管理后台的「采集源」标签，这里只保留技术运维页。
const data = [
  { path: '/data/ingestion', label: '采集流水线', icon: GitBranch },
  { path: '/data/policies', label: '政策库', icon: BookOpen },
  { path: '/data/versions', label: '版本历史', icon: FileClock },
  { path: '/data/fetches', label: '采集事件', icon: Radio },
  { path: '/data/archive', label: '原始档案', icon: Archive },
]

const content = [
  { path: '/content/studio', label: 'Content Studio', icon: PenLine },
  { path: '/content/library', label: '文案库', icon: FileText },
]

const admin = [
  { path: '/admin/console', label: '管理后台', icon: Settings2 },
]

const groups = [
  { title: '工作台', links: primary },
  { title: '文案中心', links: content },
  { title: '数据中心', links: data },
  { title: '管理后台', links: admin },
]

export function routeLabel(route: string) {
  return groups.flatMap(group => group.links).find(link => link.path === route)?.label
}

export function WorkbenchLayout({ route, children }: { route: string; children: ReactNode }) {
  const [showNav, setShowNav] = useState(false)
  const backend = useApi<RuntimeInfo>('/runtime')
  const label = routeLabel(route) ?? '页面'
  const liveStatus = backend.loading ? '正在连接' : backend.error ? '后端离线' : '本地服务在线'
  const dataRoute = route.startsWith('/data/')

  return <div className="app-shell">
    <a className="skip-link" href="#main-content" onClick={event => {
      event.preventDefault()
      document.getElementById('main-content')?.focus()
    }}>跳转到主要内容</a>
    <aside className={`sidebar ${showNav ? 'sidebar--open' : ''}`} id="workbench-nav">
      <a href="#/overview" className="brand" onClick={() => setShowNav(false)}>
        <span className="brand-mark"><Zap size={20} aria-hidden="true" /></span>
        <span><strong>PowerCopy <small>V2</small></strong><span>Agent 工作台</span></span>
      </a>
      <nav aria-label="工作台主导航">
        {groups.map(group => <div className="nav-group" key={group.title}>
          <p>{group.title}</p>
          <ul>{group.links.map(({ path, label, icon: Icon }) =>
            <li key={path}><a href={`#${path}`} aria-current={route === path ? 'page' : undefined}
              onClick={() => setShowNav(false)}>
              <Icon size={16} aria-hidden="true" /><span>{label}</span>
              {route === path && <span className="nav-active-dot" aria-hidden="true" />}
            </a></li>,
          )}</ul>
        </div>)}
      </nav>
      <div className="sidebar-footer"><span className="footer-mark"><AudioLines size={16} aria-hidden="true" /></span>
        <div><strong>昆吾电力</strong><small>PowerCopy 研发环境</small></div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar">
        <div className="breadcrumbs">
          <button className="icon-button nav-toggle" aria-controls="workbench-nav" aria-expanded={showNav}
            aria-label={showNav ? '关闭导航' : '打开导航'} onClick={() => setShowNav(!showNav)}>
            {showNav ? <X size={19} /> : <Menu size={19} />}
          </button>
          <span>{dataRoute ? '数据中心' : '工作台'}</span>
          <ChevronRight size={13} aria-hidden="true" /><strong>{label}</strong>
        </div>
        <div className="topbar-actions">
          <button className={`connection ${backend.error ? 'connection--offline' : ''}`}
            onClick={backend.reload} title="重新检查连接">
            <i aria-hidden="true" />{liveStatus}
          </button>
          <a className="topbar-link" href="#/tools"><Wrench size={15} aria-hidden="true" /> 工具 <ArrowUpRight size={12} aria-hidden="true" /></a>
        </div>
      </header>
      <main id="main-content" tabIndex={-1} className="page-content">{children}</main>
    </div>
  </div>
}
