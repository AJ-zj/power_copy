import { useCallback, useEffect, useState } from 'react'
import { Badge, Empty, ErrorState, Loading, PageHeading, Panel } from '../../components/ui'
import { get, post } from '../../api/client'
import './content.css'

interface KeyPoint { point_id: string; text: string; evidence_ids: string[] }
interface ReviewLog { action: string; reviewer: string; comment: string; created_at: string }
interface FinalVersion {
  version_id: string; title: string; body: string; char_count: number
  key_points: KeyPoint[]; review_notes: string[]; version_no: number
  version_kind?: string
}
interface Article {
  article_id: string; topic: string; title: string; status: string
  char_count: number; beijing_day: string; created_at: string
  total_tokens: number | null; estimated_cost: string | null; mode: string
  final: FinalVersion | null; review_logs: ReviewLog[]
}
interface VersionRow {
  version_id: string; version_no: number; title: string
  char_count: number; version_kind: string; created_at: string
}
interface BusinessReview {
  article_id: string; config_hash: string | null; reviewer: string
  fact_score: number; evidence_score: number; readability_score: number
  weighted_score: number; veto: number; veto_reason: string; note: string
  updated_at: string
}
interface ScoreForm {
  reviewer: string; fact_score: number; evidence_score: number
  readability_score: number; veto: boolean; veto_reason: string; note: string
}

const emptyScoreForm = (): ScoreForm => ({
  reviewer: '业务人员', fact_score: 4, evidence_score: 4,
  readability_score: 4, veto: false, veto_reason: '', note: '',
})

const STATUS_LABEL: Record<string, { text: string; tone: 'success' | 'warning' | 'error' | 'neutral' }> = {
  draft: { text: '草稿', tone: 'neutral' },
  pending_review: { text: '待审核', tone: 'warning' },
  approved: { text: '已通过', tone: 'success' },
  rejected: { text: '已驳回', tone: 'error' },
  needs_evidence: { text: '需补证据', tone: 'warning' },
  failed: { text: '失败', tone: 'error' },
}

export default function ContentLibrary() {
  const [articles, setArticles] = useState<Article[] | null>(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<Article | null>(null)
  const [versions, setVersions] = useState<VersionRow[]>([])
  const [activeVersion, setActiveVersion] = useState<FinalVersion | null>(null)
  const [busy, setBusy] = useState(false)
  const [statusFilter, setStatusFilter] = useState('')
  const [keyword, setKeyword] = useState('')
  const [scoring, setScoring] = useState<BusinessReview | null>(null)
  const [scoreForm, setScoreForm] = useState<ScoreForm>(emptyScoreForm)
  const [scoreSaved, setScoreSaved] = useState('')

  const load = useCallback(async (status: string, keyword: string) => {
    setError('')
    setArticles(null)
    try {
      const params = new URLSearchParams()
      if (status) params.set('status', status)
      if (keyword) params.set('keyword', keyword)
      const qs = params.toString()
      const data = await get<{ articles: Article[] }>(
        `/articles${qs ? `?${qs}` : ''}`,
      )
      setArticles(data.articles)
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  useEffect(() => { void load(statusFilter, keyword) }, [load, statusFilter, keyword])

  const openArticle = async (article: Article) => {
    // 切文章先清空上一篇的评分状态，避免残留
    setScoring(null)
    setScoreForm(emptyScoreForm())
    setScoreSaved('')
    setSelected(article)
    setActiveVersion(null)
    setVersions([])
    try {
      const data = await get<Article>(`/articles/${article.article_id}`)
      setSelected(data)
      setActiveVersion(data.final ?? null)
      const versionsData = await get<{ versions: VersionRow[] }>(
        `/articles/${article.article_id}/versions`,
      )
      setVersions(versionsData.versions ?? [])
      const scoreData = await get<{ reviews: BusinessReview[] }>(
        `/articles/${article.article_id}/business-review`,
      )
      const mine = scoreData.reviews?.[0] ?? null
      setScoring(mine)
      setScoreForm(mine
        ? { reviewer: mine.reviewer, fact_score: mine.fact_score,
            evidence_score: mine.evidence_score, readability_score: mine.readability_score,
            veto: mine.veto === 1, veto_reason: mine.veto_reason, note: mine.note }
        : emptyScoreForm())
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const review = async (action: string) => {
    if (!selected) return
    setBusy(true)
    try {
      await post(`/articles/${selected.article_id}/review`, { action })
      const data = await get<Article>(`/articles/${selected.article_id}`)
      setSelected(data)
      await load(statusFilter, keyword)
    } catch (e) {
      setError((e as Error).message)
    } finally { setBusy(false) }
  }

  const submitScore = async () => {
    if (!selected) return
    setBusy(true)
    try {
      await post<BusinessReview>(
        `/articles/${selected.article_id}/business-review`, scoreForm)
      const data = await get<{ reviews: BusinessReview[] }>(
        `/articles/${selected.article_id}/business-review`)
      setScoring(data.reviews?.[0] ?? null)
      setScoreSaved('已保存')
      window.setTimeout(() => setScoreSaved(''), 2500)
    } catch (e) {
      setError((e as Error).message)
    } finally { setBusy(false) }
  }

  const exportSpeech = async () => {
    if (!selected) return
    try {
      const data = await get<{ title: string; body: string; estimated_minutes: number }>(
        `/articles/${selected.article_id}/export`,
      )
      const blob = new Blob([`${data.title}\n\n${data.body}`], { type: 'text/plain;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `${data.title}.txt`
      link.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const switchVersion = async (version: VersionRow) => {
    try {
      const data = await get<FinalVersion>(
        `/articles/${selected!.article_id}/versions/${version.version_id}`,
      )
      setActiveVersion(data)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return <>
    <PageHeading
      eyebrow="用户前端"
      title="文案库"
      description="生成的所有文案、版本与审核状态。只有「已通过」的文案可以导出口播稿。"
    />

    {error && <ErrorState message={error} retry={() => void load(statusFilter, keyword)} />}

    <Panel className="content-filter">
      <input
        className="input"
        placeholder="搜索标题或主题…"
        value={keyword}
        onChange={e => setKeyword(e.target.value)}
      />
      <select
        className="input"
        value={statusFilter}
        onChange={e => setStatusFilter(e.target.value)}
      >
        <option value="">全部状态</option>
        {Object.entries(STATUS_LABEL).map(([value, meta]) => (
          <option key={value} value={value}>{meta.text}</option>
        ))}
      </select>
    </Panel>

    {!articles
      ? <Loading />
      : articles.length === 0
        ? <Empty title="还没有文案" description="在 Content Studio 生成第一篇文案后，这里会出现记录。" />
        : (
          <div className="content-split">
            <div className="content-list">
              {articles.map(article => {
                const meta = STATUS_LABEL[article.status] ?? STATUS_LABEL.draft
                return (
                  <button
                    key={article.article_id}
                    className={`content-row ${selected?.article_id === article.article_id ? 'is-active' : ''}`}
                    onClick={() => void openArticle(article)}
                  >
                    <div className="content-row-head">
                      <strong>{article.title}</strong>
                      <Badge tone={meta.tone}>{meta.text}</Badge>
                    </div>
                    <div className="content-row-meta">
                      {article.beijing_day} · {article.char_count} 字 · {article.mode}
                      {article.estimated_cost != null && ` · ¥${article.estimated_cost}`}
                    </div>
                    <div className="content-row-topic">{article.topic}</div>
                  </button>
                )
              })}
            </div>

            {selected && (
              <div className="content-detail">
                <h2>{selected.title}</h2>
                <div className="content-meta-row">
                  <Badge tone={(STATUS_LABEL[selected.status] ?? STATUS_LABEL.draft).tone}>
                    {(STATUS_LABEL[selected.status] ?? STATUS_LABEL.draft).text}
                  </Badge>
                  <span>{selected.char_count} 字</span>
                  <span>{selected.mode === 'live' ? '真实模型' : 'Mock'}</span>
                  {selected.total_tokens != null && <span>{selected.total_tokens} tokens</span>}
                </div>

                {versions.length > 1 && (
                  <div className="content-versions">
                    <span>版本：</span>
                    {versions.map(v => (
                      <button
                        key={v.version_id}
                        className={`version-pill ${activeVersion?.version_id === v.version_id ? 'is-active' : ''}`}
                        onClick={() => void switchVersion(v)}
                      >
                        v{v.version_no} · {v.char_count}字
                      </button>
                    ))}
                  </div>
                )}

                {activeVersion && (
                  <Panel className="content-body">
                    <div className="content-body-title">
                      {activeVersion.title}
                      {activeVersion.version_kind === 'revision' && <Badge tone="accent">修订版</Badge>}
                    </div>
                    <pre>{activeVersion.body}</pre>
                  </Panel>
                )}

                {activeVersion?.review_notes?.length ? (
                  <Panel className="content-notes">
                    <strong>待审核事项</strong>
                    <ul>
                      {activeVersion.review_notes.map((note, index) => (
                        <li key={index}>{note}</li>
                      ))}
                    </ul>
                  </Panel>
                ) : null}

                <div className="content-actions">
                  <button className="button" disabled={busy} onClick={() => void review('approved')}>通过</button>
                  <button className="button button--danger" disabled={busy} onClick={() => void review('rejected')}>驳回</button>
                  <button className="button" disabled={busy} onClick={() => void review('needs_evidence')}>要求补证据</button>
                  <button className="button button--primary" disabled={busy} onClick={() => void exportSpeech()}>
                    导出口播稿
                  </button>
                </div>

                <Panel className="content-scoring">
                  <div className="admin-panel-head">
                    <h3>业务评分</h3>
                    <div className="content-scoring-badges">
                      {scoring && <Badge tone="accent">加权 {scoring.weighted_score}</Badge>}
                      {scoring && scoring.veto === 1 && <Badge tone="error">否决</Badge>}
                    </div>
                  </div>

                  {([
                    ['事实准确', 'fact', 'fact_score'],
                    ['证据充分', 'evidence', 'evidence_score'],
                    ['可读性', 'readability', 'readability_score'],
                  ] as const).map(([label, name, field]) => (
                    <div className="score-row" key={name}>
                      <span className="score-label">{label}</span>
                      <div className="score-options">
                        {[1, 2, 3, 4, 5].map(n => (
                          <label className="score-option" key={n}>
                            <input
                              type="radio"
                              name={name}
                              value={n}
                              checked={scoreForm[field] === n}
                              onChange={() => setScoreForm(prev => ({ ...prev, [field]: n }))}
                            />
                            <span>{n}</span>
                          </label>
                        ))}
                      </div>
                    </div>
                  ))}

                  <div className="score-row">
                    <label className="score-option checkbox-row">
                      <input
                        type="checkbox"
                        checked={scoreForm.veto}
                        onChange={e => setScoreForm(prev => ({ ...prev, veto: e.target.checked }))}
                      />
                      <span>命中否决</span>
                    </label>
                    <input
                      className="input"
                      placeholder="否决原因"
                      value={scoreForm.veto_reason}
                      disabled={!scoreForm.veto}
                      onChange={e => setScoreForm(prev => ({ ...prev, veto_reason: e.target.value }))}
                    />
                  </div>

                  <div className="score-row">
                    <label className="score-field">
                      <span>打分人</span>
                      <input
                        className="input"
                        value={scoreForm.reviewer}
                        onChange={e => setScoreForm(prev => ({ ...prev, reviewer: e.target.value }))}
                      />
                    </label>
                    <label className="score-field">
                      <span>备注</span>
                      <input
                        className="input"
                        value={scoreForm.note}
                        onChange={e => setScoreForm(prev => ({ ...prev, note: e.target.value }))}
                      />
                    </label>
                  </div>

                  <div className="admin-form-actions">
                    <button
                      className="button button--primary"
                      disabled={busy || !scoreForm.reviewer.trim()}
                      onClick={() => void submitScore()}
                    >
                      保存评分
                    </button>
                    {scoreSaved && <span className="score-saved">{scoreSaved}</span>}
                  </div>
                </Panel>

                {selected.review_logs?.length > 0 && (
                  <Panel className="content-logs">
                    <strong>审核记录</strong>
                    {selected.review_logs.map((log, index) => (
                      <div key={index} className="content-log-row">
                        <Badge tone={log.action === 'approved' ? 'success' : log.action === 'rejected' ? 'error' : 'neutral'}>
                          {log.action}
                        </Badge>
                        <span>{log.reviewer}</span>
                        <span className="content-log-time">{log.created_at.slice(0, 19).replace('T', ' ')}</span>
                        {log.comment && <p>{log.comment}</p>}
                      </div>
                    ))}
                  </Panel>
                )}
              </div>
            )}
          </div>
        )}
  </>
}
