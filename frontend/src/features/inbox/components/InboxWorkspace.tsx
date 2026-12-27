import { App as AntApp } from 'antd'
import { useMemo, useState } from 'react'
import { ChatThread } from '@/features/inbox/components/ChatThread'
import { ConversationList } from '@/features/inbox/components/ConversationList'
import {
  useInboxConversation,
  useInboxConversations,
  useSyncInboxRecording,
} from '@/features/inbox/hooks'
import type { InboxConversation } from '@/features/inbox/types'
import { getErrorMessage } from '@/lib/api/errors'
import '@/features/inbox/components/inbox.css'

/**
 * Two-panel inbox workspace backed by the inbox read APIs. Conversations are
 * ingested from ElevenLabs; transcripts are read-only and audio recordings are
 * fetched from the Supabase media bucket on demand.
 */
export function InboxWorkspace() {
  const { message } = AntApp.useApp()
  const listQuery = useInboxConversations({ page: 1, pageSize: 100 })
  const conversations = useMemo(
    () => listQuery.data?.items ?? [],
    [listQuery.data?.items],
  )
  // User's pick; falls back to the newest conversation when unset or stale.
  const [requestedId, setRequestedId] = useState<string | null>(null)
  // Only affects compact screens, where the list and thread swap in place.
  const [compactThreadOpen, setCompactThreadOpen] = useState(false)

  const baseConversation = useMemo<InboxConversation | null>(() => {
    if (requestedId) {
      const picked = conversations.find((conversation) => conversation.id === requestedId)
      if (picked) {
        return picked
      }
    }
    return conversations[0] ?? null
  }, [conversations, requestedId])
  const selectedId = baseConversation?.id ?? null

  const detailQuery = useInboxConversation(selectedId, {
    refetchInterval: baseConversation?.audioStatus === 'pending' ? 5000 : false,
  })
  const syncRecording = useSyncInboxRecording()
  const detail = detailQuery.data

  const selectedConversation = useMemo<InboxConversation | null>(() => {
    if (!baseConversation) {
      return null
    }
    if (detail && detail.id === baseConversation.id) {
      return { ...baseConversation, ...detail, messages: detail.messages }
    }
    return baseConversation
  }, [baseConversation, detail])

  const handleSelect = (conversationId: string) => {
    setRequestedId(conversationId)
    setCompactThreadOpen(true)
  }

  const handleBackToList = () => {
    setCompactThreadOpen(false)
  }

  const handleSyncRecording = async () => {
    if (!selectedId) {
      return
    }
    try {
      await syncRecording.mutateAsync(selectedId)
      message.success('Recording synced')
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  return (
    <div className="inbox-workspace">
      <aside
        className={`inbox-panel inbox-list-panel${
          compactThreadOpen ? ' inbox-panel--hidden-compact' : ''
        }`}
        aria-label="Conversation list"
      >
        <ConversationList
          conversations={conversations}
          activeId={selectedId}
          onSelect={handleSelect}
          loading={listQuery.isLoading}
          error={listQuery.isError ? getErrorMessage(listQuery.error) : null}
          onRetry={() => void listQuery.refetch()}
        />
      </aside>

      <section
        className={`inbox-panel inbox-thread-panel${
          compactThreadOpen ? '' : ' inbox-panel--hidden-compact'
        }`}
        aria-label="Conversation thread"
      >
        <ChatThread
          conversation={selectedConversation}
          onBack={handleBackToList}
          loading={detailQuery.isLoading && !detail}
          error={detailQuery.isError ? getErrorMessage(detailQuery.error) : null}
          onRetry={() => void detailQuery.refetch()}
          syncingRecording={syncRecording.isPending}
          onSyncRecording={() => void handleSyncRecording()}
        />
      </section>
    </div>
  )
}
