import type {
  InboxConversation,
  InboxMessage,
  InboxMessageDirection,
  InboxMessageStatus,
} from '@/features/inbox/types'

/**
 * Local fixtures for the inbox design phase. Timestamps are generated relative
 * to "now" so the list shows realistic relative times ("an hour ago", "3 hours
 * ago") on every load. Replace this module with the inbox API hooks once the
 * channel connectors exist.
 */

const MINUTE_MS = 60_000

function ago(now: number, minutes: number): string {
  return new Date(now - minutes * MINUTE_MS).toISOString()
}

function textMessage(
  id: string,
  direction: InboxMessageDirection,
  body: string,
  sentAt: string,
  status: InboxMessageStatus = direction === 'outbound' ? 'sent' : 'read',
): InboxMessage {
  return {
    id,
    direction,
    kind: 'text',
    body,
    attachment: null,
    durationSeconds: null,
    sentAt,
    status,
  }
}

function voiceMessage(
  id: string,
  direction: InboxMessageDirection,
  durationSeconds: number,
  sentAt: string,
  status: InboxMessageStatus = direction === 'outbound' ? 'sent' : 'read',
): InboxMessage {
  return {
    id,
    direction,
    kind: 'voice',
    body: null,
    attachment: null,
    durationSeconds,
    sentAt,
    status,
  }
}

function fileMessage(
  id: string,
  direction: InboxMessageDirection,
  fileName: string,
  mimeType: string,
  sizeBytes: number,
  caption: string | null,
  sentAt: string,
  status: InboxMessageStatus = direction === 'outbound' ? 'sent' : 'read',
): InboxMessage {
  return {
    id,
    direction,
    kind: 'file',
    body: caption,
    attachment: { fileName, mimeType, sizeBytes },
    durationSeconds: null,
    sentAt,
    status,
  }
}

export function createMockConversations(): InboxConversation[] {
  const now = Date.now()

  return [
    {
      id: 'conv-main-sab',
      contactName: 'main sab',
      contactHandle: '923296295230',
      channel: 'whatsapp',
      status: 'open',
      assigneeName: 'Adeel Khan',
      messages: [
        fileMessage(
          'm-main-1',
          'outbound',
          'Cool_Line_Energy_BNPL_Brochure.pdf',
          'application/pdf',
          1_240_000,
          'Installment plan on just Bank Alfalah Credit card',
          ago(now, 63),
        ),
        voiceMessage('m-main-2', 'inbound', 46, ago(now, 62)),
        textMessage(
          'm-main-3',
          'outbound',
          'bhejaa hain mein naa ap ko pdf file mein installment ka plan ap iss ko dekh loo',
          ago(now, 61),
        ),
        voiceMessage('m-main-4', 'outbound', 14, ago(now, 59)),
      ],
    },
    {
      id: 'conv-nisar',
      contactName: 'nisarsandhu56',
      contactHandle: '923001234567',
      channel: 'whatsapp',
      status: 'open',
      assigneeName: 'Adeel Khan',
      messages: [voiceMessage('m-nisar-1', 'inbound', 8, ago(now, 180))],
    },
    {
      id: 'conv-shahid',
      contactName: 'Shahid Mgl',
      contactHandle: '923214567890',
      channel: 'whatsapp',
      status: 'open',
      assigneeName: 'Sara Malik',
      messages: [voiceMessage('m-shahid-1', 'inbound', 12, ago(now, 183))],
    },
    {
      id: 'conv-zeeshan',
      contactName: 'Zeeshan khokhar',
      contactHandle: '923335556677',
      channel: 'whatsapp',
      status: 'open',
      assigneeName: null,
      messages: [voiceMessage('m-zeeshan-1', 'inbound', 17, ago(now, 186))],
    },
    {
      id: 'conv-sameer',
      contactName: 'Sameer',
      contactHandle: '923451112233',
      channel: 'whatsapp',
      status: 'open',
      assigneeName: 'Adeel Khan',
      messages: [
        textMessage(
          'm-sameer-1',
          'outbound',
          'Assalam o Alaikum Sameer! How can I help you today?',
          ago(now, 189),
        ),
        textMessage(
          'm-sameer-2',
          'inbound',
          'Sofar 16kw lithium ion battery ip20 8000 cycles 10 year replacement warranty, kya rate hai?',
          ago(now, 188),
        ),
      ],
    },
    {
      id: 'conv-aman',
      contactName: 'Aman Zeb',
      contactHandle: '923129998877',
      channel: 'whatsapp',
      status: 'open',
      assigneeName: null,
      messages: [
        textMessage('m-aman-1', 'inbound', 'Bhai rate list share kar dein please.', ago(now, 244)),
      ],
    },
    {
      id: 'conv-ayesha',
      contactName: 'Ayesha Malik',
      contactHandle: 'm.me/ayesha.malik',
      channel: 'messenger',
      status: 'open',
      assigneeName: 'Sara Malik',
      messages: [
        textMessage(
          'm-ayesha-1',
          'inbound',
          'Hi! Is the 10 kWh lithium battery in stock?',
          ago(now, 1020),
        ),
        textMessage(
          'm-ayesha-2',
          'outbound',
          'Yes, it is available. I will share the quote later today.',
          ago(now, 1008),
        ),
      ],
    },
    {
      id: 'conv-hira',
      contactName: 'Hira Qureshi',
      contactHandle: 'Visitor #4821 · Pricing page',
      channel: 'website',
      status: 'open',
      assigneeName: null,
      messages: [
        textMessage(
          'm-hira-1',
          'inbound',
          'Do you offer installment plans on solar systems?',
          ago(now, 1260),
        ),
        textMessage(
          'm-hira-2',
          'outbound',
          'We do. Which city are you based in?',
          ago(now, 1248),
        ),
      ],
    },
    {
      id: 'conv-usman',
      contactName: 'Usman Tariq',
      contactHandle: 'Visitor #4712 · Contact page',
      channel: 'website',
      status: 'closed',
      assigneeName: 'Sara Malik',
      messages: [
        textMessage('m-usman-1', 'inbound', 'Thanks for the quick response!', ago(now, 1560)),
        textMessage(
          'm-usman-2',
          'outbound',
          'Anytime! Let us know if you need anything else.',
          ago(now, 1548),
        ),
      ],
    },
  ]
}
