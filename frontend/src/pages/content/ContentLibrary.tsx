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
