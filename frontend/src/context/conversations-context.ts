import { createContext } from 'react'
import type { ConversationSummary, LocalMessage } from '../types/travel'

export interface ConversationsContextValue {
  items: ConversationSummary[]; total: number; offset: number; loading: boolean; creating: boolean
  listError: string; createError: string; transcripts: Record<number, LocalMessage[]>
  page: (offset: number) => void; refresh: () => void; create: () => Promise<void>
  append: (id: number, message: LocalMessage) => void
}
export const ConversationsContext = createContext<ConversationsContextValue | null>(null)
