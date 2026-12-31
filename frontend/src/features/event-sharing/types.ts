/** Domain types for the Event Sharing demo table (paid ads leads). */

export type EventSharingPlatform = 'facebook' | 'google' | 'chatgpt'

export type EventSharingDecision = 'qualified' | 'not_qualified' | 'sales'

export type EventSharingStatus = 'shared' | 'pending'

/** One paid-ads lead whose conversion event is shared back to the ad platform. */
export interface EventSharingLead {
  id: string
  name: string
  leadId: string
  eventId: string
  /** Facebook click ID or Google click ID; null for sources without one. */
  clickId: string | null
  platform: EventSharingPlatform
  decision: EventSharingDecision
  status: EventSharingStatus
}
