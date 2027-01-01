import { Alert, Button, Col, DatePicker, Flex, Row, Select, Typography } from 'antd'
import type { TableProps } from 'antd'
import type { Dayjs } from 'dayjs'
import { useMemo, useState } from 'react'
import { DataTable } from '@/components/ui/DataTable'
import { EmptyState } from '@/components/ui/EmptyState'
import { FilterBar } from '@/components/ui/FilterBar'
import { StatCard } from '@/components/ui/StatCard'
import {
  ACCOUNT_TYPE_LABELS,
  formatAccountingMoney,
  SOURCE_TYPE_LABELS,
} from '@/features/accounts/helpers'
import {
  useAccountingContacts,
  useFinancialAccounts,
  useLedgerAccounts,
  useLedgerStatement,
} from '@/features/accounts/hooks'
import type {
  LedgerQueryParams,
  LedgerStatementLine,
  PaymentDirection,
} from '@/features/accounts/types'
import { getErrorMessage } from '@/lib/api/errors'
import { useDebouncedValue } from '@/lib/hooks/useDebouncedValue'
import { formatDate } from '@/lib/utils/format'
import { typography } from '@/theme/tokens'

type Columns<T> = NonNullable<TableProps<T>['columns']>

const DEFAULT_PAGE_SIZE = 25

/**
 * Bank-statement style ledger: pick any ledger account or money account, a
 * date window, a contact or a direction and see every posting with running
 * balance, party, channel and source document.
 */
export function LedgerTab() {
  const [search, setSearch] = useState('')
  const debouncedSearch = useDebouncedValue(search, 300)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)
  const [selectedFinancialId, setSelectedFinancialId] = useState<string | undefined>(undefined)
  const [contactId, setContactId] = useState<string | undefined>(undefined)
  const [direction, setDirection] = useState<PaymentDirection | undefined>(undefined)
  const [range, setRange] = useState<[Dayjs, Dayjs] | null>(null)
  /**
   * `null` means the user has not picked a ledger account yet, so the default
   * (Accounts Receivable, else the first account) is derived from the loaded
   * accounts. An explicit `''` means the selection was cleared.
   */
  const [ledgerChoice, setLedgerChoice] = useState<string | null>(null)

  const ledgerAccountsQuery = useLedgerAccounts({ includeInactive: true })
  const financialAccountsQuery = useFinancialAccounts(false)
  const contactsQuery = useAccountingContacts({ includeInactive: false })

  const ledgerAccounts = useMemo(() => ledgerAccountsQuery.data ?? [], [ledgerAccountsQuery.data])
  const financialAccounts = useMemo(
    () => financialAccountsQuery.data ?? [],
    [financialAccountsQuery.data],
  )
  const contacts = useMemo(() => contactsQuery.data ?? [], [contactsQuery.data])

  // Default to Accounts Receivable (or the first account) so the statement is
  // immediately meaningful instead of mixing every account's running balance.
  const defaultLedgerId = useMemo(() => {
    const preferred =
      ledgerAccounts.find((account) => account.systemKey === 'accounts_receivable') ??
      ledgerAccounts[0]
    return preferred?.id ?? ''
  }, [ledgerAccounts])
  const selectedLedgerId = ledgerChoice ?? defaultLedgerId

  const hasSelection = Boolean(selectedLedgerId || selectedFinancialId)

  const params: LedgerQueryParams = {
    ledgerAccountId: selectedLedgerId || undefined,
    financialAccountId: selectedFinancialId || undefined,
    contactId: contactId || undefined,
    direction,
    fromDate: range ? range[0].format('YYYY-MM-DD') : undefined,
    toDate: range ? range[1].format('YYYY-MM-DD') : undefined,
    q: debouncedSearch.trim() || undefined,
    page,
    pageSize,
  }

  const statementQuery = useLedgerStatement(params, hasSelection)
  const statement = statementQuery.data

  const statementCurrency = useMemo(() => {
    if (selectedFinancialId) {
      return financialAccounts.find((account) => account.id === selectedFinancialId)?.currency
    }
    return financialAccounts.find((account) => account.ledgerAccountId === selectedLedgerId)
      ?.currency
  }, [financialAccounts, selectedFinancialId, selectedLedgerId])
  const currency = statementCurrency ?? 'PKR'

  const hasActiveFilters =
    ledgerChoice === '' ||
    selectedFinancialId !== undefined ||
    contactId !== undefined ||
    direction !== undefined ||
    range !== null ||
    search.trim() !== ''

  const handleSearchChange = (value: string) => {
    setSearch(value)
    setPage(1)
  }

  const handleReset = () => {
    setSearch('')
    setSelectedFinancialId(undefined)
    setContactId(undefined)
    setDirection(undefined)
    setRange(null)
    setPage(1)
    // Keep the account selection, or restore the default when none is set.
    if (!selectedLedgerId) {
      setLedgerChoice(null)
    }
  }

  const handlePageChange = (nextPage: number, nextPageSize: number) => {
    if (nextPageSize !== pageSize) {
      setPageSize(nextPageSize)
      setPage(1)
      return
    }
    setPage(nextPage)
  }

  const columns: Columns<LedgerStatementLine> = [
    {
      title: 'Date',
      dataIndex: 'entryDate',
      key: 'entryDate',
      width: 108,
      render: (value: string) => (
        <Typography.Text type="secondary" style={{ whiteSpace: 'nowrap' }}>
          {formatDate(value)}
        </Typography.Text>
      ),
    },
    {
      title: 'Document',
      key: 'document',
      width: 180,
      render: (_value, record) => (
        <Flex vertical gap={0}>
          <Typography.Text
            strong
            style={{ fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace' }}
            ellipsis
          >
            {record.documentNumber ?? record.entryNumber}
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
            {SOURCE_TYPE_LABELS[record.sourceType] ?? record.sourceType}
            {record.entryNumber !== record.documentNumber ? ` · ${record.entryNumber}` : ''}
          </Typography.Text>
        </Flex>
      ),
    },
    {
      title: 'Description',
      key: 'description',
      render: (_value, record) => {
        const details = [record.partyName ?? record.contactName, record.channelName, record.reference]
          .filter((part): part is string => Boolean(part && part.trim() !== ''))
          .join(' · ')
        return (
          <Flex vertical gap={0} style={{ minWidth: 200 }}>
            <Typography.Text ellipsis>
              {record.description ?? record.memo ?? record.accountName}
            </Typography.Text>
            {details ? (
              <Typography.Text type="secondary" style={{ fontSize: 12 }} ellipsis>
                {details}
              </Typography.Text>
            ) : null}
          </Flex>
        )
      },
    },
    {
      title: 'Debit',
      dataIndex: 'debit',
      key: 'debit',
      width: 136,
      align: 'right',
      render: (value: number) => (
        <Typography.Text
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {value > 0 ? formatAccountingMoney(value, currency) : '—'}
        </Typography.Text>
      ),
    },
    {
      title: 'Credit',
      dataIndex: 'credit',
      key: 'credit',
      width: 136,
      align: 'right',
      render: (value: number) => (
        <Typography.Text
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {value > 0 ? formatAccountingMoney(value, currency) : '—'}
        </Typography.Text>
      ),
    },
    {
      title: 'Balance',
      dataIndex: 'runningBalance',
      key: 'runningBalance',
      width: 146,
      align: 'right',
      render: (value: number) => (
        <Typography.Text
          strong
          style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
        >
          {formatAccountingMoney(value, currency)}
        </Typography.Text>
      ),
    },
  ]

  const brief = statement?.account
  const title = brief
    ? `${brief.code} · ${brief.name}${brief.financialAccountName ? ` (${brief.financialAccountName})` : ''}`
    : 'All ledger accounts'
  const subtitle = brief
    ? brief.financialAccountName
      ? 'Money account statement'
      : `${ACCOUNT_TYPE_LABELS[brief.accountType]} ledger account`
    : 'Choose an account to view its statement'

  return (
    <Flex vertical gap={16}>
      <Flex vertical gap={2}>
        <Typography.Title level={5} style={{ margin: 0 }}>
          {title}
        </Typography.Title>
        <Typography.Text type="secondary" style={{ fontSize: typography.size.caption }}>
          {subtitle}
        </Typography.Text>
      </Flex>

      {ledgerAccountsQuery.isError || financialAccountsQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load accounts"
          description={getErrorMessage(
            ledgerAccountsQuery.error ?? financialAccountsQuery.error,
          )}
        />
      ) : null}

      {statementQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message="Could not load the ledger statement"
          description={getErrorMessage(statementQuery.error)}
          action={
            <Button size="small" onClick={() => void statementQuery.refetch()}>
              Retry
            </Button>
          }
        />
      ) : null}

      <FilterBar
        searchValue={search}
        onSearchChange={handleSearchChange}
        searchPlaceholder="Search entry, payment, party, invoice…"
        onReset={handleReset}
        resetDisabled={!hasActiveFilters}
      >
        <Select
          showSearch
          optionFilterProp="label"
          allowClear
          placeholder="Ledger account"
          value={selectedLedgerId || undefined}
          style={{ width: 240 }}
          options={ledgerAccounts.map((account) => ({
            value: account.id,
            label: `${account.code} · ${account.name}`,
          }))}
          onChange={(value: string | undefined) => {
            setLedgerChoice(value ?? '')
            setSelectedFinancialId(undefined)
            setPage(1)
          }}
        />
        <Select
          allowClear
          placeholder="Money account"
          value={selectedFinancialId}
          style={{ width: 190 }}
          options={financialAccounts.map((account) => ({
            value: account.id,
            label: `${account.name} · ${account.currency}`,
          }))}
          onChange={(value: string | undefined) => {
            setSelectedFinancialId(value)
            if (value) {
              setLedgerChoice('')
            }
            setPage(1)
          }}
        />
        <Select
          showSearch
          optionFilterProp="label"
          allowClear
          placeholder="Contact"
          value={contactId}
          style={{ width: 180 }}
          options={contacts.map((contact) => ({
            value: contact.id,
            label: contact.name,
          }))}
          onChange={(value: string | undefined) => {
            setContactId(value)
            setPage(1)
          }}
        />
        <Select
          allowClear
          placeholder="Direction"
          value={direction}
          style={{ width: 140 }}
          options={[
            { value: 'in', label: 'Receipts' },
            { value: 'out', label: 'Payments' },
          ]}
          onChange={(value: PaymentDirection | undefined) => {
            setDirection(value)
            setPage(1)
          }}
        />
        <DatePicker.RangePicker
          value={range}
          allowClear
          onChange={(values) => {
            if (Array.isArray(values) && values[0] && values[1]) {
              setRange([values[0], values[1]])
            } else {
              setRange(null)
            }
            setPage(1)
          }}
        />
      </FilterBar>

      <Row gutter={[16, 16]}>
        <Col xs={12} xl={6}>
          <StatCard
            label="Opening balance"
            value={formatAccountingMoney(statement?.openingBalance, currency)}
            loading={statementQuery.isLoading && !statement}
          />
        </Col>
        <Col xs={12} xl={6}>
          <StatCard
            label="Period debit"
            value={formatAccountingMoney(statement?.periodDebit, currency)}
            loading={statementQuery.isLoading && !statement}
          />
        </Col>
        <Col xs={12} xl={6}>
          <StatCard
            label="Period credit"
            value={formatAccountingMoney(statement?.periodCredit, currency)}
            loading={statementQuery.isLoading && !statement}
          />
        </Col>
        <Col xs={12} xl={6}>
          <StatCard
            label="Closing balance"
            value={formatAccountingMoney(statement?.closingBalance, currency)}
            loading={statementQuery.isLoading && !statement}
          />
        </Col>
      </Row>

      <DataTable<LedgerStatementLine>
        columns={columns}
        data={hasSelection ? statement?.items : undefined}
        loading={statementQuery.isFetching}
        rowKey="id"
        size="small"
        total={hasSelection ? (statement?.meta.totalItems ?? 0) : undefined}
        page={page}
        pageSize={pageSize}
        onPageChange={handlePageChange}
        toolbar={
          <Typography.Text type="secondary">
            {hasSelection && statement
              ? `${statement.meta.totalItems} ${statement.meta.totalItems === 1 ? 'posting' : 'postings'} in this statement`
              : 'Select a ledger or money account to load its statement'}
          </Typography.Text>
        }
        empty={
          hasSelection ? (
            <EmptyState
              title="No postings in this statement"
              description="Try widening the date range or clearing the filters."
              action={
                hasActiveFilters ? <Button onClick={handleReset}>Clear filters</Button> : undefined
              }
            />
          ) : (
            <EmptyState
              title="Choose an account"
              description="Pick a ledger account or a money account above to view its statement like a bank statement."
            />
          )
        }
      />
    </Flex>
  )
}
