import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons'
import {
  Alert,
  App as AntApp,
  Button,
  Flex,
  Segmented,
  Select,
  Space,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import type { TableProps } from 'antd'
import { useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { ConfirmDelete } from '@/components/ui/ConfirmDelete'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { FilterBar } from '@/components/ui/FilterBar'
import { ContactDrawer } from '@/features/accounts/components/ContactDrawer'
import { FinancialAccountDrawer } from '@/features/accounts/components/FinancialAccountDrawer'
import { LedgerAccountDrawer } from '@/features/accounts/components/LedgerAccountDrawer'
import {
  ACCOUNT_TYPE_LABELS,
  ACCOUNT_TYPE_OPTIONS,
  CONTACT_TYPE_LABELS,
  CONTACT_TYPE_OPTIONS,
  FINANCIAL_KIND_LABELS,
  formatAccountingMoney,
} from '@/features/accounts/helpers'
import {
  useAccountingContacts,
  useDeleteContact,
  useDeleteFinancialAccount,
  useFinancialAccounts,
  useLedgerAccounts,
} from '@/features/accounts/hooks'
import type {
  AccountType,
  AccountingContact,
  ContactType,
  FinancialAccount,
  LedgerAccount,
} from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useDebouncedValue } from '@/lib/hooks/useDebouncedValue'
import { useAuthStore } from '@/store/authStore'
import { typography } from '@/theme/tokens'

type Columns<T> = NonNullable<TableProps<T>['columns']>

type SetupSection = 'money-accounts' | 'contacts' | 'chart-of-accounts'

const SECTION_OPTIONS: { label: string; value: SetupSection }[] = [
  { label: 'Money accounts', value: 'money-accounts' },
  { label: 'Contacts', value: 'contacts' },
  { label: 'Chart of accounts', value: 'chart-of-accounts' },
]

const ACCOUNT_TYPE_COLORS: Record<AccountType, string> = {
  asset: 'blue',
  liability: 'red',
  equity: 'purple',
  income: 'green',
  expense: 'orange',
}

const CONTACT_TYPE_COLORS: Record<ContactType, string> = {
  customer: 'blue',
  vendor: 'purple',
  both: 'gold',
}

/**
 * Accounting setup: the receiving/payment channels money moves through (bank
 * accounts, cash boxes, JazzCash and other wallets, cards), customers/vendors,
 * and the chart of accounts. Only tenant admins can make changes.
 */
export function SettingsTab() {
  const currentUser = useAuthStore((state) => state.user)
  const canManage = currentUser?.role === 'admin'
  const [section, setSection] = useState<SetupSection>('money-accounts')

  return (
    <Flex vertical gap={16}>
      <Flex justify="space-between" align="center" wrap gap={12}>
        <Flex vertical gap={2}>
          <Typography.Title level={5} style={{ margin: 0 }}>
            Accounting setup
          </Typography.Title>
          <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
            Money accounts your cash moves through, customers and vendors, and the chart of
            accounts.
          </Typography.Text>
        </Flex>
        <Segmented
          value={section}
          options={SECTION_OPTIONS}
          onChange={(value) => setSection(value as SetupSection)}
        />
      </Flex>

      {!canManage ? (
        <Alert
          type="info"
          showIcon
          message="View only"
          description="Only tenant admins can add or change money accounts, contacts and the chart of accounts."
        />
      ) : null}

      {section === 'money-accounts' ? <MoneyAccountsSection canManage={canManage} /> : null}
      {section === 'contacts' ? <ContactsSection canManage={canManage} /> : null}
      {section === 'chart-of-accounts' ? <ChartOfAccountsSection canManage={canManage} /> : null}
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Money accounts (receivable / payment modes)
// ---------------------------------------------------------------------------

function MoneyAccountsSection({ canManage }: { canManage: boolean }) {
  const { message } = AntApp.useApp()
  const accountsQuery = useFinancialAccounts(true)
  const deleteMutation = useDeleteFinancialAccount()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editing, setEditing] = useState<FinancialAccount | null>(null)

  const accounts = accountsQuery.data ?? []

  const openCreate = () => {
    setEditing(null)
    setDrawerOpen(true)
  }

  const openEdit = (account: FinancialAccount) => {
    setEditing(account)
    setDrawerOpen(true)
  }

  const closeDrawer = () => {
    setDrawerOpen(false)
    setEditing(null)
  }

  const handleDelete = async (account: FinancialAccount) => {
    try {
      await deleteMutation.mutateAsync(account.id)
      message.success(`Money account ${account.name} deleted`)
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<FinancialAccount> = [
    {
      title: 'Account',
      dataIndex: 'name',
      key: 'name',
      width: 220,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text strong ellipsis>
            {record.name}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
            {record.provider ?? FINANCIAL_KIND_LABELS[record.kind]}
          </Typography.Text>
        </Flex>
      ),
    },
    {
      title: 'Type',
      dataIndex: 'kind',
      key: 'kind',
      width: 130,
      render: (value: FinancialAccount['kind']) => FINANCIAL_KIND_LABELS[value],
    },
    {
      title: 'Account number',
      dataIndex: 'accountNumber',
      key: 'accountNumber',
      width: 170,
      render: (value: string | null) =>
        value ? (
          <Typography.Text
            style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}
            ellipsis
          >
            {value}
          </Typography.Text>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: 'Currency',
      dataIndex: 'currency',
      key: 'currency',
      width: 96,
    },
    {
      title: 'Ledger',
      dataIndex: 'ledgerAccountCode',
      key: 'ledgerAccountCode',
      width: 100,
      render: (value: string | null) =>
        value ? (
          <Typography.Text
            style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}
          >
            {value}
          </Typography.Text>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: 'Balance',
      dataIndex: 'balance',
      key: 'balance',
      width: 150,
      align: 'right',
      render: (_value, record) => (
        <Typography.Text
          strong
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {formatAccountingMoney(record.balance, record.currency)}
        </Typography.Text>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'isActive',
      key: 'isActive',
      width: 96,
      render: (value: boolean) => (
        <Tag color={value ? 'success' : 'default'}>{value ? 'Active' : 'Inactive'}</Tag>
      ),
    },
    ...(canManage
      ? ([
          {
            title: '',
            key: 'actions',
            width: 84,
            align: 'right',
            render: (_value: unknown, record: FinancialAccount) => (
              <Space size={0}>
                <Tooltip title="Edit money account">
                  <Button
                    type="text"
                    size="small"
                    icon={<EditOutlined />}
                    aria-label="Edit money account"
                    onClick={() => openEdit(record)}
                  />
                </Tooltip>
                <ConfirmDelete
                  title={`Delete ${record.name}?`}
                  description="Accounts with recorded transactions cannot be deleted — deactivate them instead to keep the history."
                  onConfirm={() => handleDelete(record)}
                >
                  <Button
                    type="text"
                    size="small"
                    danger
                    icon={<DeleteOutlined />}
                    aria-label="Delete money account"
                    title="Delete money account"
                  />
                </ConfirmDelete>
              </Space>
            ),
          },
        ] as Columns<FinancialAccount>)
      : []),
  ]

  const newAccountButton = (
    <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
      New money account
    </Button>
  )

  return (
    <Flex vertical gap={0}>
      {accountsQuery.isError ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message="Could not load money accounts"
          description={getErrorMessage(accountsQuery.error)}
          action={
            <Button size="small" onClick={() => void accountsQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <SectionToolbar
        summary={`${accounts.length} ${accounts.length === 1 ? 'money account' : 'money accounts'} · banks, cash boxes, wallets and cards used as receivable / payment modes`}
      >
        {canManage ? newAccountButton : null}
      </SectionToolbar>

      <DataTable<FinancialAccount>
        columns={columns}
        data={accountsQuery.data}
        loading={accountsQuery.isLoading}
        rowKey="id"
        size="small"
        empty={
          <EmptyState
            title="No money accounts yet"
            description="Add the channels your business receives and spends through — a bank account, cash box, JazzCash or Easypaisa wallet, or a card."
            action={canManage ? newAccountButton : undefined}
          />
        }
      />

      <FinancialAccountDrawer open={drawerOpen} account={editing} onClose={closeDrawer} />
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Contacts (customers & vendors)
// ---------------------------------------------------------------------------

function ContactsSection({ canManage }: { canManage: boolean }) {
  const { message } = AntApp.useApp()
  const [search, setSearch] = useState('')
  const debouncedSearch = useDebouncedValue(search, 300)
  const [contactType, setContactType] = useState<ContactType | undefined>(undefined)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editing, setEditing] = useState<AccountingContact | null>(null)

  const contactsQuery = useAccountingContacts({
    q: debouncedSearch.trim() || undefined,
    contactType,
    includeInactive: true,
  })
  const deleteMutation = useDeleteContact()

  const hasActiveFilters = search.trim() !== '' || contactType !== undefined

  const handleReset = () => {
    setSearch('')
    setContactType(undefined)
  }

  const openCreate = () => {
    setEditing(null)
    setDrawerOpen(true)
  }

  const openEdit = (contact: AccountingContact) => {
    setEditing(contact)
    setDrawerOpen(true)
  }

  const closeDrawer = () => {
    setDrawerOpen(false)
    setEditing(null)
  }

  const handleDelete = async (contact: AccountingContact) => {
    try {
      await deleteMutation.mutateAsync(contact.id)
      message.success(`Contact ${contact.name} deleted`)
    } catch (error) {
      message.error(getErrorMessage(error))
    }
  }

  const columns: Columns<AccountingContact> = [
    {
      title: 'Name',
      dataIndex: 'name',
      key: 'name',
      width: 220,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text strong ellipsis>
            {record.name}
          </Typography.Text>
          {record.notes ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
              {record.notes}
            </Typography.Text>
          ) : null}
        </Flex>
      ),
    },
    {
      title: 'Type',
      dataIndex: 'contactType',
      key: 'contactType',
      width: 160,
      render: (value: ContactType) => (
        <Tag color={CONTACT_TYPE_COLORS[value]}>{CONTACT_TYPE_LABELS[value]}</Tag>
      ),
    },
    {
      title: 'Email',
      dataIndex: 'email',
      key: 'email',
      width: 210,
      render: (value: string | null) =>
        value ? (
          <Typography.Text ellipsis>{value}</Typography.Text>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: 'Phone',
      dataIndex: 'phone',
      key: 'phone',
      width: 150,
      render: (value: string | null) =>
        value ? (
          <Typography.Text ellipsis>{value}</Typography.Text>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: 'Status',
      dataIndex: 'isActive',
      key: 'isActive',
      width: 96,
      render: (value: boolean) => (
        <Tag color={value ? 'success' : 'default'}>{value ? 'Active' : 'Inactive'}</Tag>
      ),
    },
    ...(canManage
      ? ([
          {
            title: '',
            key: 'actions',
            width: 84,
            align: 'right',
            render: (_value: unknown, record: AccountingContact) => (
              <Space size={0}>
                <Tooltip title="Edit contact">
                  <Button
                    type="text"
                    size="small"
                    icon={<EditOutlined />}
                    aria-label="Edit contact"
                    onClick={() => openEdit(record)}
                  />
                </Tooltip>
                <ConfirmDelete
                  title={`Delete ${record.name}?`}
                  description="Deleted contacts disappear from filters; past bills and payments keep the party name they were saved with."
                  onConfirm={() => handleDelete(record)}
                >
                  <Button
                    type="text"
                    size="small"
                    danger
                    icon={<DeleteOutlined />}
                    aria-label="Delete contact"
                    title="Delete contact"
                  />
                </ConfirmDelete>
              </Space>
            ),
          },
        ] as Columns<AccountingContact>)
      : []),
  ]

  const newContactButton = (
    <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
      New contact
    </Button>
  )

  return (
    <Flex vertical gap={0}>
      {contactsQuery.isError ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message="Could not load contacts"
          description={getErrorMessage(contactsQuery.error)}
          action={
            <Button size="small" onClick={() => void contactsQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <FilterBar
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search contacts by name, email or phone…"
        onReset={handleReset}
        resetDisabled={!hasActiveFilters}
        extra={canManage ? newContactButton : undefined}
      >
        <Select
          allowClear
          placeholder="Contact type"
          value={contactType}
          style={{ width: 180 }}
          options={CONTACT_TYPE_OPTIONS}
          onChange={(value: ContactType | undefined) => setContactType(value)}
        />
      </FilterBar>

      <DataTable<AccountingContact>
        columns={columns}
        data={contactsQuery.data}
        loading={contactsQuery.isFetching}
        rowKey="id"
        size="small"
        empty={
          hasActiveFilters ? (
            <EmptyState
              title="No matching contacts"
              description="Try another name, type or search term."
              action={<Button onClick={handleReset}>Clear filters</Button>}
            />
          ) : (
            <EmptyState
              title="No contacts yet"
              description="Save customers and vendors once to prefill invoices, bills and receipts and to filter ledger statements."
              action={canManage ? newContactButton : undefined}
            />
          )
        }
      />

      <ContactDrawer open={drawerOpen} contact={editing} onClose={closeDrawer} />
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Chart of accounts
// ---------------------------------------------------------------------------

function ChartOfAccountsSection({ canManage }: { canManage: boolean }) {
  const [search, setSearch] = useState('')
  const [accountType, setAccountType] = useState<AccountType | undefined>(undefined)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editing, setEditing] = useState<LedgerAccount | null>(null)

  const accountsQuery = useLedgerAccounts({ includeInactive: true })
  const accounts = accountsQuery.data

  const filtered = useMemo(() => {
    const rows = accounts ?? []
    const term = search.trim().toLowerCase()
    return rows.filter((account) => {
      if (accountType && account.accountType !== accountType) {
        return false
      }
      if (!term) {
        return true
      }
      return (
        account.code.toLowerCase().includes(term) ||
        account.name.toLowerCase().includes(term) ||
        account.accountSubtype.toLowerCase().includes(term)
      )
    })
  }, [accountType, accounts, search])

  const hasActiveFilters = search.trim() !== '' || accountType !== undefined

  const handleReset = () => {
    setSearch('')
    setAccountType(undefined)
  }

  const openCreate = () => {
    setEditing(null)
    setDrawerOpen(true)
  }

  const openEdit = (account: LedgerAccount) => {
    setEditing(account)
    setDrawerOpen(true)
  }

  const closeDrawer = () => {
    setDrawerOpen(false)
    setEditing(null)
  }

  const columns: Columns<LedgerAccount> = [
    {
      title: 'Code',
      dataIndex: 'code',
      key: 'code',
      width: 96,
      render: (value: string) => (
        <Typography.Text
          strong
          style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}
        >
          {value}
        </Typography.Text>
      ),
    },
    {
      title: 'Account',
      dataIndex: 'name',
      key: 'name',
      width: 240,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text ellipsis>{record.name}</Typography.Text>
          {record.systemKey ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
              System · {record.systemKey}
            </Typography.Text>
          ) : record.description ? (
            <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
              {record.description}
            </Typography.Text>
          ) : null}
        </Flex>
      ),
    },
    {
      title: 'Type',
      dataIndex: 'accountType',
      key: 'accountType',
      width: 116,
      render: (value: AccountType) => (
        <Tag color={ACCOUNT_TYPE_COLORS[value]}>{ACCOUNT_TYPE_LABELS[value]}</Tag>
      ),
    },
    {
      title: 'Subtype',
      dataIndex: 'accountSubtype',
      key: 'accountSubtype',
      width: 170,
      render: (value: string) =>
        value ? (
          <Typography.Text type="secondary" ellipsis>
            {value.replace(/_/g, ' ')}
          </Typography.Text>
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        ),
    },
    {
      title: 'Debits',
      dataIndex: 'debitTotal',
      key: 'debitTotal',
      width: 140,
      align: 'right',
      render: (value: number) => (
        <Typography.Text style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
          {formatAccountingMoney(value)}
        </Typography.Text>
      ),
    },
    {
      title: 'Credits',
      dataIndex: 'creditTotal',
      key: 'creditTotal',
      width: 140,
      align: 'right',
      render: (value: number) => (
        <Typography.Text style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
          {formatAccountingMoney(value)}
        </Typography.Text>
      ),
    },
    {
      title: 'Balance',
      dataIndex: 'balance',
      key: 'balance',
      width: 140,
      align: 'right',
      render: (value: number) => (
        <Typography.Text
          strong
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {formatAccountingMoney(value)}
        </Typography.Text>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'isActive',
      key: 'isActive',
      width: 96,
      render: (value: boolean) => (
        <Tag color={value ? 'success' : 'default'}>{value ? 'Active' : 'Inactive'}</Tag>
      ),
    },
    ...(canManage
      ? ([
          {
            title: '',
            key: 'actions',
            width: 52,
            align: 'right',
            render: (_value: unknown, record: LedgerAccount) => (
              <Tooltip title="Edit ledger account">
                <Button
                  type="text"
                  size="small"
                  icon={<EditOutlined />}
                  aria-label="Edit ledger account"
                  onClick={() => openEdit(record)}
                />
              </Tooltip>
            ),
          },
        ] as Columns<LedgerAccount>)
      : []),
  ]

  const newAccountButton = (
    <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
      New ledger account
    </Button>
  )

  return (
    <Flex vertical gap={0}>
      {accountsQuery.isError ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message="Could not load the chart of accounts"
          description={getErrorMessage(accountsQuery.error)}
          action={
            <Button size="small" onClick={() => void accountsQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <FilterBar
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search by code, name or subtype…"
        onReset={handleReset}
        resetDisabled={!hasActiveFilters}
        extra={canManage ? newAccountButton : undefined}
      >
        <Select
          allowClear
          placeholder="Account type"
          value={accountType}
          style={{ width: 160 }}
          options={ACCOUNT_TYPE_OPTIONS}
          onChange={(value: AccountType | undefined) => setAccountType(value)}
        />
      </FilterBar>

      <DataTable<LedgerAccount>
        columns={columns}
        data={accountsQuery.isLoading ? undefined : filtered}
        loading={accountsQuery.isFetching}
        rowKey="id"
        size="small"
        toolbar={
          <Typography.Text type="secondary">
            {filtered.length} of {accounts?.length ?? 0}{' '}
            {(accounts?.length ?? 0) === 1 ? 'account' : 'accounts'}
          </Typography.Text>
        }
        empty={
          hasActiveFilters ? (
            <EmptyState
              title="No matching accounts"
              description="Try another account type or search term."
              action={<Button onClick={handleReset}>Clear filters</Button>}
            />
          ) : (
            <EmptyState
              title="No ledger accounts yet"
              description="The default chart of accounts is created for every tenant; add custom income or expense accounts here."
              action={canManage ? newAccountButton : undefined}
            />
          )
        }
      />

      <LedgerAccountDrawer open={drawerOpen} account={editing} onClose={closeDrawer} />
    </Flex>
  )
}

// ---------------------------------------------------------------------------
// Shared bits
// ---------------------------------------------------------------------------

function SectionToolbar({
  summary,
  children,
}: {
  summary: ReactNode
  children?: ReactNode
}) {
  return (
    <Flex
      justify="space-between"
      align="center"
      gap={12}
      wrap="wrap"
      style={{ marginBottom: 16 }}
    >
      <Typography.Text type="secondary">{summary}</Typography.Text>
      {children ? <Flex gap={8}>{children}</Flex> : null}
    </Flex>
  )
}
