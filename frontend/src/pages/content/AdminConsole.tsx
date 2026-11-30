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
interface SettingRow { key: string; value: string; category: string; label: string; readonly?: boolean }
interface QualityData {
  runs_in_window: number; aborted_in_window: number;
  citation_pass_rate: number | null; avg_evidence_count: number | null;
  avg_duration_ms: number | null; total_tokens_in_window: number;
  recent: Array<{ model: string; final_status: string; evidence_count: number;
                  citations_ok: number; points_total: number; aborted: number }>;
}
interface CacheData { entries: number; total_hits: number; note: string }
interface VersionRow {
  config_hash: string; prompt_versions: string; runs: number;
  aborted: number; citation_rate: number | null; avg_duration: number | null;
  avg_tokens: number | null; first_seen: string; last_seen: string;
}
interface CompareData {
  a: { config_hash: string; runs: number; citation_pass_rate: number | null;
       avg_duration_ms: number | null; avg_tokens: number | null;
       business_score: number | null; business_review_count: number };
  b: { config_hash: string; runs: number; citation_pass_rate: number | null;
       avg_duration_ms: number | null; avg_tokens: number | null;
       business_score: number | null; business_review_count: number };
  delta: { citation_pass_rate: number | null; avg_duration_ms: number | null;
           avg_tokens: number | null; avg_evidence: number | null;
           business_score: number | null };
  note: string;
}
interface EvalCriteria {
  must_not_abort: boolean; min_citation_pass_rate: number;
  min_evidence_count: number; expect_keywords_all: boolean;
  max_duration_ms: number;
}
interface EvalCase {
  id: string; topic: string; target_audience: string; region: string;
  purpose: string; expect_keywords: string[]; expect_min_chars: number;
  criteria: EvalCriteria | null; note: string;
}
interface EvalSetData {
  version: string; default_criteria: EvalCriteria; cases: EvalCase[];
}

const DEFAULT_CRITERIA: EvalCriteria = {
  must_not_abort: true, min_citation_pass_rate: 0.9,
  min_evidence_count: 3, expect_keywords_all: true, max_duration_ms: 600000,
}
const emptyCase = (): EvalCase => ({
  id: '', topic: '', target_audience: '工商业用电企业', region: '',
  purpose: '政策科普', expect_keywords: [], expect_min_chars: 500,
  criteria: null, note: '',
})

const FREQ_LABEL: Record<string, string> = {
  daily: '每天', weekly: '每周', manual: '手动',
}
const KIND_LABEL: Record<string, string> = {
  policy: '政策正文', index: '政策列表', market_news: '市场动态',
}

export default function AdminConsole() {
  const [tab, setTab] = useState<'sources' | 'settings' | 'health' | 'versions' | 'evalset'>('sources')
  const [sources, setSources] = useState<SourceRow[] | null>(null)
  const [settings, setSettings] = useState<SettingRow[] | null>(null)
  const [quality, setQuality] = useState<QualityData | null>(null)
  const [cache, setCache] = useState<CacheData | null>(null)
  const [versions, setVersions] = useState<VersionRow[] | null>(null)
  const [cmpA, setCmpA] = useState('')
  const [cmpB, setCmpB] = useState('')
  const [compare, setCompare] = useState<CompareData | null>(null)
  const [evalset, setEvalset] = useState<EvalSetData | null>(null)
  const [editingCase, setEditingCase] = useState<EvalCase | null>(null)
  const [caseIndex, setCaseIndex] = useState<number>(-1)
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

  const loadHealth = useCallback(async () => {
    setError('')
    try {
      const [q, c] = await Promise.all([
        get<QualityData>('/content/quality'),
        get<CacheData>('/content/knowledge-cache'),
      ])
      setQuality(q)
      setCache(c)
    } catch (e) { setError((e as Error).message) }
  }, [])

  const loadVersions = useCallback(async () => {
    setError('')
    try {
      const data = await get<VersionRow[]>('/content/quality/versions')
      setVersions(data)
      // 默认选前两个版本做对比
      if (data.length >= 2) {
        setCmpA(data[1].config_hash)
        setCmpB(data[0].config_hash)
      } else if (data.length === 1) {
        setCmpA(data[0].config_hash)
        setCmpB(data[0].config_hash)
      }
    } catch (e) { setError((e as Error).message) }
  }, [])

  const doCompare = () => runAction(async () => {
    if (!cmpA || !cmpB) return
    const data = await get<CompareData>(
      `/content/quality/compare?a=${encodeURIComponent(cmpA)}&b=${encodeURIComponent(cmpB)}`
    )
    setCompare(data)
  })

  const loadEvalset = useCallback(async () => {
    setError('')
    try {
      const data = await get<EvalSetData>('/admin/eval-set')
      setEvalset(data)
    } catch (e) { setError((e as Error).message) }
  }, [])

  const saveEvalset = (next: EvalSetData) => runAction(async () => {
    await put('/admin/eval-set', next)
    setEvalset(next)
    setSaved('评测集')
    setTimeout(() => setSaved(''), 2000)
  })

  const upsertCase = () => {
    if (!evalset || !editingCase) return
    const cases = [...evalset.cases]
    if (caseIndex >= 0) cases[caseIndex] = editingCase
    else cases.push(editingCase)
    saveEvalset({ ...evalset, cases })
    setEditingCase(null)
    setCaseIndex(-1)
  }

  const removeCase = (idx: number) => {
    if (!evalset) return
    saveEvalset({ ...evalset, cases: evalset.cases.filter((_, i) => i !== idx) })
  }

  const updateCriteria = (key: keyof EvalCriteria, value: number | boolean) => {
    if (!evalset) return
    saveEvalset({ ...evalset, default_criteria: { ...evalset.default_criteria, [key]: value } })
  }

  useEffect(() => {
    if (tab === 'sources') void loadSources()
    else if (tab === 'settings') void loadSettings()
    else if (tab === 'health') void loadHealth()
    else if (tab === 'versions') void loadVersions()
    else void loadEvalset()
  }, [tab, loadSources, loadSettings, loadHealth, loadVersions, loadEvalset])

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
      <button className={`admin-tab ${tab === 'health' ? 'is-active' : ''}`}
        onClick={() => setTab('health')}>运行状况</button>
      <button className={`admin-tab ${tab === 'versions' ? 'is-active' : ''}`}
        onClick={() => setTab('versions')}>版本对比</button>
      <button className={`admin-tab ${tab === 'evalset' ? 'is-active' : ''}`}
        onClick={() => setTab('evalset')}>评测集</button>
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
                {row.readonly ? (
                  <input className="input" value={row.value} readOnly
                    title="该项由 .env 控制，请编辑 .env 并重启后端" />
                ) : (
                  <input
                    className="input"
                    defaultValue={row.value}
                    onBlur={e => {
                      if (e.target.value !== row.value) void saveSetting(row, e.target.value)
                    }}
                  />
                )}
              </div>
            ))}
            <p className="admin-hint">修改后自动保存（失焦时）。标记"由 .env 控制"的项为只读，需编辑 .env 并重启后端。</p>
          </Panel>
        )
    )}

    {tab === 'health' && (
      !quality || !cache
        ? <Loading />
        : (
          <div className="admin-health">
            <Panel>
              <h3>生成质量（近 7 天）</h3>
              <div className="admin-metrics">
                <div className="metric">
                  <span className="metric-value">{quality.runs_in_window}</span>
                  <span className="metric-label">生成次数</span>
                </div>
                <div className="metric">
                  <span className="metric-value">
                    {quality.citation_pass_rate === null
                      ? '—' : `${(quality.citation_pass_rate * 100).toFixed(0)}%`}
                  </span>
                  <span className="metric-label">引用校验通过率</span>
                </div>
                <div className="metric">
                  <span className="metric-value">{quality.avg_evidence_count ?? '—'}</span>
                  <span className="metric-label">平均证据数</span>
                </div>
                <div className="metric">
                  <span className="metric-value">
                    {quality.avg_duration_ms === null
                      ? '—' : `${(quality.avg_duration_ms / 1000).toFixed(0)}s`}
                  </span>
                  <span className="metric-label">平均耗时</span>
                </div>
                <div className="metric">
                  <span className="metric-value">{quality.aborted_in_window}</span>
                  <span className="metric-label">证据不足中止</span>
                </div>
              </div>
              <p className="admin-hint">
                引用通过率 = 审核通过引用数 / 要点数；"证据不足中止"是主动拒答，不是故障。
              </p>
            </Panel>
            <Panel>
              <h3>知识缓存</h3>
              <div className="admin-metrics">
                <div className="metric">
                  <span className="metric-value">{cache.entries}</span>
                  <span className="metric-label">缓存条目</span>
                </div>
                <div className="metric">
                  <span className="metric-value">{cache.total_hits}</span>
                  <span className="metric-label">命中次数</span>
                </div>
              </div>
              <p className="admin-hint">{cache.note}</p>
            </Panel>
            <Panel>
              <h3>最近生成</h3>
              <table className="admin-table">
                <thead><tr>
                  <th>模型</th><th>状态</th><th>证据</th><th>引用校验</th>
                </tr></thead>
                <tbody>
                  {quality.recent.slice(0, 8).map((r, i) => (
                    <tr key={i}>
                      <td>{r.model}</td>
                      <td>{r.final_status}</td>
                      <td>{r.evidence_count}</td>
                      <td>{r.citations_ok}/{r.points_total}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          </div>
        )
    )}

    {tab === 'versions' && (
      !versions
        ? <Loading />
        : versions.length === 0
          ? <Empty title="还没有版本数据" description="生成几篇文案后，这里会按版本自动分组。" />
          : (
            <div className="admin-health">
              <Panel>
                <h3>版本列表（线上生成，按配置自动分组）</h3>
                <table className="admin-table">
                  <thead><tr>
                    <th>版本哈希</th><th>次数</th><th>引用通过率</th>
                    <th>平均耗时</th><th>首次/最近</th>
                  </tr></thead>
                  <tbody>
                    {versions.map(v => (
                      <tr key={v.config_hash}>
                        <td><code>{v.config_hash}</code></td>
                        <td>{v.runs}</td>
                        <td>{v.citation_rate === null ? '—' : `${(v.citation_rate * 100).toFixed(0)}%`}</td>
                        <td>{v.avg_duration === null ? '—' : `${(v.avg_duration / 1000).toFixed(0)}s`}</td>
                        <td className="admin-note">{v.first_seen?.slice(5, 16)} / {v.last_seen?.slice(5, 16)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Panel>

              <Panel>
                <h3>对比两个版本</h3>
                <p className="admin-hint">
                  选择两个版本哈希，看 B 相对 A 的指标差异。耗时/token 的负值才代表更好。业务评分来自文案库的人工打分，否决评分不计入平均。
                </p>
                <div className="admin-compare-form">
                  <label>A（旧版）
                    <select className="input" value={cmpA} onChange={e => setCmpA(e.target.value)}>
                      {versions.map(v => <option key={v.config_hash} value={v.config_hash}>{v.config_hash}</option>)}
                    </select>
                  </label>
                  <label>B（新版）
                    <select className="input" value={cmpB} onChange={e => setCmpB(e.target.value)}>
                      {versions.map(v => <option key={v.config_hash} value={v.config_hash}>{v.config_hash}</option>)}
                    </select>
                  </label>
                  <button className="button button--primary" disabled={busy} onClick={() => void doCompare()}>
                    对比
                  </button>
                </div>
                {compare && (
                  <div className="admin-compare-result">
                    <table className="admin-table">
                      <thead><tr>
                        <th>指标</th><th>A（旧）</th><th>B（新）</th><th>差异 B-A</th>
                      </tr></thead>
                      <tbody>
                        <tr>
                          <td>引用通过率</td>
                          <td>{compare.a.citation_pass_rate === null ? '—' : `${(compare.a.citation_pass_rate * 100).toFixed(0)}%`}</td>
                          <td>{compare.b.citation_pass_rate === null ? '—' : `${(compare.b.citation_pass_rate * 100).toFixed(0)}%`}</td>
                          <td>{compare.delta.citation_pass_rate === null ? '—' :
                            `${(compare.delta.citation_pass_rate * 100).toFixed(1)}pp`}</td>
                        </tr>
                        <tr>
                          <td>平均耗时</td>
                          <td>{compare.a.avg_duration_ms === null ? '—' : `${(compare.a.avg_duration_ms / 1000).toFixed(0)}s`}</td>
                          <td>{compare.b.avg_duration_ms === null ? '—' : `${(compare.b.avg_duration_ms / 1000).toFixed(0)}s`}</td>
                          <td>{compare.delta.avg_duration_ms === null ? '—' :
                            `${(compare.delta.avg_duration_ms / 1000).toFixed(1)}s`}</td>
                        </tr>
                        <tr>
                          <td>平均 token</td>
                          <td>{compare.a.avg_tokens ?? '—'}</td>
                          <td>{compare.b.avg_tokens ?? '—'}</td>
                          <td>{compare.delta.avg_tokens ?? '—'}</td>
                        </tr>
                        <tr>
                          <td>业务评分</td>
                          <td>{compare.a.business_score ?? '—'}{compare.a.business_review_count > 0 && ` (${compare.a.business_review_count}份)`}</td>
                          <td>{compare.b.business_score ?? '—'}{compare.b.business_review_count > 0 && ` (${compare.b.business_review_count}份)`}</td>
                          <td>{compare.delta.business_score ?? '—'}</td>
                        </tr>
                      </tbody>
                    </table>
                    <p className="admin-hint">{compare.note}</p>
                  </div>
                )}
              </Panel>
            </div>
          )
    )}

    {tab === 'evalset' && (
      !evalset
        ? <Loading />
        : (
          <div className="admin-health">
            <Panel>
              <h3>全局成功标准</h3>
              <p className="admin-hint">所有测试用例默认用这套标准；单个用例可另设覆盖。</p>
              <div className="admin-form-grid">
                <label className="checkbox-row">
                  <input type="checkbox" checked={evalset.default_criteria.must_not_abort}
                    onChange={e => updateCriteria('must_not_abort', e.target.checked)} />
                  不能因证据不足中止
                </label>
                <label className="checkbox-row">
                  <input type="checkbox" checked={evalset.default_criteria.expect_keywords_all}
                    onChange={e => updateCriteria('expect_keywords_all', e.target.checked)} />
                  关键词必须全部命中
                </label>
                <label>引用通过率下限
                  <input className="input" type="number" step="0.1" min="0" max="1"
                    value={evalset.default_criteria.min_citation_pass_rate}
                    onBlur={e => updateCriteria('min_citation_pass_rate', Number(e.target.value))} />
                </label>
                <label>最少证据数
                  <input className="input" type="number" min="0"
                    value={evalset.default_criteria.min_evidence_count}
                    onBlur={e => updateCriteria('min_evidence_count', Number(e.target.value))} />
                </label>
                <label>最长耗时（毫秒）
                  <input className="input" type="number" min="0"
                    value={evalset.default_criteria.max_duration_ms}
                    onBlur={e => updateCriteria('max_duration_ms', Number(e.target.value))} />
                </label>
              </div>
            </Panel>

            <Panel>
              <div className="admin-panel-head">
                <h3>测试用例（{evalset.cases.length}）</h3>
                <button className="button button--primary" disabled={busy}
                  onClick={() => { setEditingCase(emptyCase()); setCaseIndex(-1) }}>
                  + 添加用例
                </button>
              </div>
              <table className="admin-table">
                <thead><tr>
                  <th>ID</th><th>主题</th><th>关键词</th><th>标准</th><th>操作</th>
                </tr></thead>
                <tbody>
                  {evalset.cases.map((c, i) => (
                    <tr key={c.id}>
                      <td><code>{c.id}</code></td>
                      <td>{c.topic.slice(0, 40)}</td>
                      <td className="admin-note">{c.expect_keywords.join('、') || '(无)'}</td>
                      <td>{c.criteria ? '自定义' : '默认'}</td>
                      <td>
                        <button className="button" disabled={busy}
                          onClick={() => { setEditingCase({ ...c }); setCaseIndex(i) }}>编辑</button>
                        <button className="button" disabled={busy}
                          onClick={() => removeCase(i)}>删除</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>

            {editingCase && (
              <Panel>
                <h3>{caseIndex >= 0 ? '编辑用例' : '新增用例'}</h3>
                <div className="admin-form-grid">
                  <label>用例 ID<input className="input" value={editingCase.id}
                    placeholder="如 green-power-02"
                    onChange={e => setEditingCase({ ...editingCase, id: e.target.value })} /></label>
                  <label>主题<input className="input" value={editingCase.topic}
                    placeholder="要问的问题"
                    onChange={e => setEditingCase({ ...editingCase, topic: e.target.value })} /></label>
                  <label>目标读者<input className="input" value={editingCase.target_audience}
                    onChange={e => setEditingCase({ ...editingCase, target_audience: e.target.value })} /></label>
                  <label>地区<input className="input" value={editingCase.region}
                    placeholder="留空=不限"
                    onChange={e => setEditingCase({ ...editingCase, region: e.target.value })} /></label>
                  <label className="admin-form-wide">创作目的<input className="input"
                    value={editingCase.purpose}
                    onChange={e => setEditingCase({ ...editingCase, purpose: e.target.value })} /></label>
                  <label className="admin-form-wide">期望关键词（逗号分隔）
                    <input className="input" value={editingCase.expect_keywords.join(',')}
                      placeholder="绿证,环境价值,结算"
                      onChange={e => setEditingCase({ ...editingCase,
                        expect_keywords: e.target.value.split(/[,，]/).map(s => s.trim()).filter(Boolean) })} /></label>
                  <label>最少字数<input className="input" type="number" min="0"
                    value={editingCase.expect_min_chars}
                    onChange={e => setEditingCase({ ...editingCase, expect_min_chars: Number(e.target.value) })} /></label>
                  <label>说明<input className="input" value={editingCase.note}
                    onChange={e => setEditingCase({ ...editingCase, note: e.target.value })} /></label>
                </div>
                <label className="checkbox-row">
                  <input type="checkbox" checked={!!editingCase.criteria}
                    onChange={e => setEditingCase({ ...editingCase,
                      criteria: e.target.checked ? { ...evalset.default_criteria } : null })} />
                  为此用例自定义成功标准
                </label>
                {editingCase.criteria && (
                  <div className="admin-form-grid">
                    <label className="checkbox-row">
                      <input type="checkbox" checked={editingCase.criteria.must_not_abort}
                        onChange={e => setEditingCase({ ...editingCase,
                          criteria: { ...editingCase.criteria!, must_not_abort: e.target.checked } })} />
                      不能中止
                    </label>
                    <label>引用通过率下限<input className="input" type="number" step="0.1" min="0" max="1"
                      value={editingCase.criteria.min_citation_pass_rate}
                      onChange={e => setEditingCase({ ...editingCase,
                        criteria: { ...editingCase.criteria!, min_citation_pass_rate: Number(e.target.value) } })} /></label>
                    <label>最少证据数<input className="input" type="number" min="0"
                      value={editingCase.criteria.min_evidence_count}
                      onChange={e => setEditingCase({ ...editingCase,
                        criteria: { ...editingCase.criteria!, min_evidence_count: Number(e.target.value) } })} /></label>
                  </div>
                )}
                <div className="admin-form-actions">
                  <button className="button button--primary" disabled={busy || !editingCase.id || !editingCase.topic}
                    onClick={upsertCase}>保存用例</button>
                  <button className="button" disabled={busy}
                    onClick={() => { setEditingCase(null); setCaseIndex(-1) }}>取消</button>
                </div>
              </Panel>
            )}
          </div>
        )
    )}
  </>
}
