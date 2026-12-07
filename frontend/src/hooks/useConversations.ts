import { useContext } from 'react'
import { ConversationsContext } from '../context/conversations-context'

export function useConversations() {
  const context = useContext(ConversationsContext)
  if (!context) throw new Error('ConversationsProvider required')
  return context
}
