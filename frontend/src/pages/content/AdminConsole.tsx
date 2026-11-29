import { useCallback, useEffect, useState } from 'react'
import { Badge, Empty, ErrorState, Loading, PageHeading, Panel } from '../../components/ui'
import { get, post, put } from '../../api/client'
import './content.css'

interface SourceRow {
  source_key: string; target_key: string; name: string; allowed_host: string
  url: string; content_kind: string; frequency: string
  enabled: number; confirmed: number; confirmed_note: string
  last_status: string; last_success_at: string | null; note: string
}
interface SettingRow { key: string; value: string; category: string; label: string }

const FREQ_LABEL: Record<string, string> = {
  daily: '每天', weekly: '每周', manual: '手动',
}
const KIND_LABEL: Record<string, string> = {
  policy: '政策正文', index: '政策列表', market_news: '市场动态',
}

export default function AdminConsole() {
  const [tab, setTab] = useState<'sources' | 'settings'>('sources')
  const [sources, setSources] = useState<SourceRow[] | null>(null)
  const [settings, setSettings] = useState<SettingRow[] | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState('')
  const [showAdd, setShowAdd] = useState(false)
  const [newSource, setNewSource] = useState({
    source_key: '', name: '', allowed_host: '', target_key: '',
    url: '', content_kind: 'policy', frequency: 'weekly',
  })

  const updateNew = (key: keyof typeof newSource, value: string) => {
    setNewSource(prev => ({ ...prev, [key]: value }))
  }

  const addSource = () => runAction(async () => {
    await post('/admin/sources', newSource)
    setShowAdd(false)
    setNewSource({
      source_key: '', name: '', allowed_host: '', target_key: '',
      url: '', content_kind: 'policy', frequency: 'weekly',
    })
    await loadSources()
  })

  const loadSources = useCallback(async () => {
    setError('')
    try {
      const data = await get<{ sources: SourceRow[] }>('/admin/sources')
      setSources(data.sources)
    } catch (e) { setError((e as Error).message) }
  }, [])

  const loadSettings = useCallback(async () => {
    setError('')
    try {
      const data = await get<{ settings: SettingRow[] }>('/admin/settings')
      setSettings(data.settings)
    } catch (e) { setError((e as Error).message) }
  }, [])

  useEffect(() => {
    if (tab === 'sources') void loadSources()
    else void loadSettings()
  }, [tab, loadSources, loadSettings])

  const runAction = async (fn: () => Promise<unknown>) => {
    setBusy(true)
    setError('')
    try { await fn() } catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }

  const confirmSource = (row: SourceRow) => runAction(async () => {
    await post(`/admin/sources/${row.source_key}/${row.target_key}/confirm`, {
      note: '管理员确认可用',
    })
    await loadSources()
  })

  const toggleSource = (row: SourceRow) => runAction(async () => {
    await post(`/admin/sources/${row.source_key}/${row.target_key}/toggle?enabled=${row.enabled ? 'false' : 'true'}`, {})
    await loadSources()
  })

  const importBuiltin = () => runAction(async () => {
    await post('/admin/sources/import-builtin', {})
    await loadSources()
  })

  const [healthChecking, setHealthChecking] = useState(false)
  const healthCheck = () => runAction(async () => {
    setHealthChecking(true)
    try {
      await get('/admin/sources/health-check')
      await loadSources()
    } finally {
      setHealthChecking(false)
    }
  })

  const saveSetting = (row: SettingRow, value: string) => runAction(async () => {
    await put(`/admin/settings/${row.key}`, { value })
    setSaved(row.label)
    await loadSettings()
    setTimeout(() => setSaved(''), 2000)
  })

  return <>
    <PageHeading
      eyebrow="管理后台"
      title="运行配置"
      description="采集源启停与确认、模型与预算、生成限制。仅本机可访问。"
    >
      <button className="button" disabled={busy} onClick={() => void healthCheck()}>
        {healthChecking ? '检测中…' : '检测渠道可达性'}
      </button>
      <button className="button" disabled={busy} onClick={() => void importBuiltin()}>
        导入内置源
      </button>
      <button className="button button--primary" disabled={busy}
        onClick={() => setShowAdd(prev => !prev)}>
        {showAdd ? '取消添加' : '+ 手动添加源'}
      </button>
    </PageHeading>

    {showAdd && (
      <Panel className="admin-add-form">
        <h3>添加采集源</h3>
        <p className="admin-hint">
          只允许 https；域名须与允许主机一致；添加后默认为「待确认」，需点确认才会采集。
        </p>
        <div className="admin-form-grid">
          <label>来源标识<input className="input" placeholder="如 jx_ndrc"
            value={newSource.source_key}
            onChange={e => updateNew('source_key', e.target.value)} /></label>
          <label>来源名称<input className="input" placeholder="如 江西省发改委"
            value={newSource.name}
            onChange={e => updateNew('name', e.target.value)} /></label>
          <label>允许域名<input className="input" placeholder="如 zfxxgk.jxndrc.gov.cn"
            value={newSource.allowed_host}
            onChange={e => updateNew('allowed_host', e.target.value)} /></label>
          <label>目标标识<input className="input" placeholder="如 policy_index"
            value={newSource.target_key}
            onChange={e => updateNew('target_key', e.target.value)} /></label>
          <label className="admin-form-wide">政策网址<input className="input"
            placeholder="https://... 政策正文页或列表页"
            value={newSource.url}
            onChange={e => updateNew('url', e.target.value)} /></label>
          <label>类型<select className="input" value={newSource.content_kind}
            onChange={e => updateNew('content_kind', e.target.value)}>
            <option value="policy">政策正文</option>
            <option value="index">政策列表</option>
            <option value="market_news">市场动态</option>
          </select></label>
          <label>频率<select className="input" value={newSource.frequency}
            onChange={e => updateNew('frequency', e.target.value)}>
            <option value="daily">每天</option>
            <option value="weekly">每周</option>
            <option value="manual">手动</option>
          </select></label>
        </div>
        <button className="button button--primary" disabled={busy}
          onClick={() => void addSource()}>保存源</button>
      </Panel>
    )}

    <div className="admin-tabs">
      <button className={`admin-tab ${tab === 'sources' ? 'is-active' : ''}`}
        onClick={() => setTab('sources')}>采集源</button>
      <button className={`admin-tab ${tab === 'settings' ? 'is-active' : ''}`}
        onClick={() => setTab('settings')}>模型与生成配置</button>
    </div>

    {error && <ErrorState message={error} retry={tab === 'sources' ? loadSources : loadSettings} />}
    {saved && <div className="admin-saved">已保存：{saved}</div>}

    {tab === 'sources' && (
      !sources
        ? <Loading />
        : sources.length === 0
          ? <Empty title="还没有采集源" description="点右上角「导入内置源」开始。" />
          : (
            <Panel className="admin-table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>渠道</th><th>域名</th><th>类型</th><th>频率</th>
                    <th>最近探测</th><th>确认状态</th><th>启停</th><th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {sources.map(row => (
                    <tr key={`${row.source_key}/${row.target_key}`}>
                      <td>
                        <strong>{row.source_key}/{row.target_key}</strong>
                        <div className="admin-url">{row.url}</div>
                      </td>
                      <td>{row.allowed_host}</td>
                      <td>{KIND_LABEL[row.content_kind] ?? row.content_kind}</td>
                      <td>{FREQ_LABEL[row.frequency] ?? row.frequency}</td>
                      <td>
                        {row.last_status ? (
                          row.last_status.includes('200')
                            ? <Badge tone="success">{row.last_status}</Badge>
                            : <Badge tone="error">{row.last_status}</Badge>
                        ) : <span className="admin-note">未探测</span>}
                      </td>
                      <td>
                        {row.confirmed
                          ? <Badge tone="success">已确认</Badge>
                          : <Badge tone="warning">⚠ 待确认</Badge>}
                        {row.confirmed_note && <div className="admin-note">{row.confirmed_note}</div>}
                      </td>
                      <td>
                        <button
                          className={`toggle ${row.enabled ? 'is-on' : ''}`}
                          disabled={busy}
                          onClick={() => void toggleSource(row)}
                        >
                          {row.enabled ? '启用' : '停用'}
                        </button>
                      </td>
                      <td>
                        {!row.confirmed && (
                          <button className="button" disabled={busy}
                            onClick={() => void confirmSource(row)}>
                            确认可用
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          )
    )}

    {tab === 'settings' && (
      !settings
        ? <Loading />
        : (
          <Panel className="admin-settings">
            {settings.map(row => (
              <div key={row.key} className="admin-setting-row">
                <label>
                  <strong>{row.label || row.key}</strong>
                  <code>{row.key}</code>
                </label>
                <input
                  className="input"
                  defaultValue={row.value}
                  onBlur={e => {
                    if (e.target.value !== row.value) void saveSetting(row, e.target.value)
                  }}
                />
              </div>
            ))}
            <p className="admin-hint">修改后自动保存（失焦时）。模型名改动即时生效，无需重启。</p>
          </Panel>
        )
    )}
  </>
}
