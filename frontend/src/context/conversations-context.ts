import { createContext } from 'react'
import type { ConversationSummary } from '../types/travel'

export interface ConversationsContextValue {
  items: ConversationSummary[]; total: number; offset: number; loading: boolean; creating: boolean
  listError: string; createError: string
  page: (offset: number) => void; refresh: () => void; create: () => Promise<void>
}
export const ConversationsContext = createContext<ConversationsContextValue | null>(null)
