import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getInboxConversation,
  listInboxConversations,
  syncInboxRecording,
} from '@/features/inbox/api'
import type { InboxConversation, InboxConversationListParams } from '@/features/inbox/types'

export const inboxKeys = {
  all: ['inbox'] as const,
  conversations: (params: InboxConversationListParams) =>
    [...inboxKeys.all, 'conversations', params] as const,
  conversation: (id: string) => [...inboxKeys.all, 'conversation', id] as const,
}

/** Paginated conversation list; keeps the previous page visible while loading. */
export function useInboxConversations(params: InboxConversationListParams = {}) {
  return useQuery({
    queryKey: inboxKeys.conversations(params),
    queryFn: () => listInboxConversations(params),
    placeholderData: keepPreviousData,
  })
}

type RefetchIntervalOption =
  | number
  | false
  | ((query: { state: { data?: InboxConversation } }) => number | false | undefined)

/** One conversation with its ordered transcript and recording URL. */
export function useInboxConversation(
  id: string | null | undefined,
  options: { refetchInterval?: RefetchIntervalOption } = {},
) {
  return useQuery({
    queryKey: inboxKeys.conversation(id ?? ''),
    queryFn: () => getInboxConversation(id as string),
    enabled: Boolean(id),
    refetchInterval: options.refetchInterval,
  })
}

/** Force a fresh download/upload of a conversation recording from ElevenLabs. */
export function useSyncInboxRecording() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (id: string) => syncInboxRecording(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: inboxKeys.all }),
  })
}
