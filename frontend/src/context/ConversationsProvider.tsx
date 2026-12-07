import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { conversationsApi } from '../api/conversations'
import { ConversationsContext } from './conversations-context'
import type { ConversationPage, LocalMessage } from '../types/travel'

export function ConversationsProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate()
  const location = useLocation()
  const locationKey = useRef(location.key)
  useEffect(() => { locationKey.current = location.key }, [location.key])
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<ConversationPage>({ items: [], total: 0, offset: 0, limit: 20 })
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')
  const [createError, setCreateError] = useState('')
  const [creating, setCreating] = useState(false)
  const [transcripts, setTranscripts] = useState<Record<number, LocalMessage[]>>({})
  const creation = useRef<AbortController | null>(null)
  const refresh = useCallback(() => setRevision(value => value + 1), [])
  const append = useCallback((id: number, message: LocalMessage) => {
    setTranscripts(values => ({ ...values, [id]: [...(values[id] ?? []), message] }))
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setLoading(true)
      setListError('')
      try {
        const data = await conversationsApi.list(offset, controller.signal)
        if (controller.signal.aborted) return
        if (!data.items.length && data.total > 0 && offset >= data.total) { setOffset(0); return }
        setResult(data)
      } catch {
        if (!controller.signal.aborted) setListError('Elenco conversazioni non disponibile.')
      } finally { if (!controller.signal.aborted) setLoading(false) }
    }
    void load()
    return () => controller.abort()
  }, [offset, revision])
  useEffect(() => () => creation.current?.abort(), [])
  async function create() {
    if (creation.current) return
    const controller = new AbortController()
    creation.current = controller
    const origin = locationKey.current
    setCreating(true)
    setCreateError('')
    try {
      const data = await conversationsApi.create(controller.signal)
      if (controller.signal.aborted) return
      setOffset(0)
      refresh()
      if (locationKey.current === origin) navigate(`/chat/${data.id}`)
    } catch {
      if (!controller.signal.aborted) {
        setCreateError('Creazione non confermata. Aggiorna l’elenco prima di riprovare: la conversazione potrebbe già esistere.')
        refresh()
      }
    } finally {
      if (!controller.signal.aborted) { creation.current = null; setCreating(false) }
    }
  }
  return <ConversationsContext.Provider value={{ items: result.items, total: result.total, offset,
    loading, creating, listError, createError, transcripts, page: setOffset, refresh, create, append }}>
    {children}
  </ConversationsContext.Provider>
}
