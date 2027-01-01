/**
 * Single source of truth for backend routes.
 *
 * Every feature `api.ts` imports from here — no route string is written inline.
 * When the FastAPI backend changes a path, edit it once in this file.
 *
 * Paths are relative to `VITE_API_BASE_URL` (which already ends in `/api`).
 * Every real endpoint the app will call is listed here, even if the mock branch
 * is still active, so the backend contract is visible at a glance.
 */
export const endpoints = {
  auth: {
    login: '/auth/login',
    logout: '/auth/logout',
    refresh: '/auth/refresh',
    me: '/auth/me',
    changePassword: '/auth/change-password',
    verifyEmail: '/auth/verify-email',
    resendVerification: '/auth/resend-verification',
  },
  tenants: {
    list: '/tenants',
    create: '/tenants',
    detail: (id: string) => `/tenants/${id}`,
    update: (id: string) => `/tenants/${id}`,
  },
  companyProfile: {
    get: '/tenants/me/profile',
    update: '/tenants/me/profile',
    uploadLogo: '/tenants/me/profile/logo',
  },
  users: {
    list: '/users',
    create: '/users',
    detail: (id: string) => `/users/${id}`,
    update: (id: string) => `/users/${id}`,
    // DELETE deactivates rather than removes; audit rows keep their author.
    deactivate: (id: string) => `/users/${id}`,
    setPassword: (id: string) => `/users/${id}/password`,
  },
  stages: {
    list: '/stages',
    create: '/stages',
    update: (id: string) => `/stages/${id}`,
    remove: (id: string) => `/stages/${id}`,
  },
  sources: {
    list: '/sources',
    create: '/sources',
    update: (id: string) => `/sources/${id}`,
    remove: (id: string) => `/sources/${id}`,
  },
  tags: {
    list: '/tags',
    create: '/tags',
    update: (id: string) => `/tags/${id}`,
    remove: (id: string) => `/tags/${id}`,
  },
  catalog: {
    items: '/catalog/items',
    item: (id: string) => `/catalog/items/${id}`,
    search: '/catalog/search',
    categories: '/catalog/categories',
    category: (id: string) => `/catalog/categories/${id}`,
    images: '/catalog/images',
  },
  leads: {
    list: '/leads',
    create: '/leads',
    formOptions: '/leads/form-options',
    detail: (id: string) => `/leads/${id}`,
    update: (id: string) => `/leads/${id}`,
    remove: (id: string) => `/leads/${id}`,
    events: (id: string) => `/leads/${id}/events`,
    documents: (id: string) => `/leads/${id}/documents`,
    document: (leadId: string, documentId: string) => `/leads/${leadId}/documents/${documentId}`,
    documentLink: (leadId: string, documentId: string) =>
      `/leads/${leadId}/documents/${documentId}/link`,
    assignees: '/leads/assignees',
    dashboard: '/leads/dashboard',
  },
  invoices: {
    list: '/invoices',
    create: '/invoices',
    formOptions: '/invoices/form-options',
    detail: (id: string) => `/invoices/${id}`,
    update: (id: string) => `/invoices/${id}`,
    remove: (id: string) => `/invoices/${id}`,
  },
  accounting: {
    ledgerAccounts: '/accounting/ledger-accounts',
    ledgerAccount: (id: string) => `/accounting/ledger-accounts/${id}`,
    financialAccounts: '/accounting/financial-accounts',
    financialAccount: (id: string) => `/accounting/financial-accounts/${id}`,
    contacts: '/accounting/contacts',
    contact: (id: string) => `/accounting/contacts/${id}`,
    bills: '/accounting/bills',
    bill: (id: string) => `/accounting/bills/${id}`,
    payments: '/accounting/payments',
    payment: (id: string) => `/accounting/payments/${id}`,
    formOptions: '/accounting/form-options',
    ledger: '/accounting/ledger',
    receivables: '/accounting/receivables',
    payables: '/accounting/payables',
    profitLoss: '/accounting/reports/profit-loss',
    balanceSheet: '/accounting/reports/balance-sheet',
    overview: '/accounting/overview',
  },
  analytics: {
    leads: '/analytics/leads',
  },
  integrations: {
    elevenlabs: {
      config: '/integrations/elevenlabs',
      verify: '/integrations/elevenlabs/verify',
      whatsappTemplates: '/integrations/elevenlabs/whatsapp/templates',
      channels: '/integrations/elevenlabs/channels',
      channel: (id: string) => `/integrations/elevenlabs/channels/${id}`,
    },
    facebook: {
      config: '/integrations/facebook',
      verify: '/integrations/facebook/verify',
    },
  },
  inbox: {
    conversations: '/inbox/conversations',
    conversation: (id: string) => `/inbox/conversations/${id}`,
    recording: (id: string) => `/inbox/conversations/${id}/recording`,
    syncRecording: (id: string) => `/inbox/conversations/${id}/recording/sync`,
  },
} as const

export type Endpoints = typeof endpoints
