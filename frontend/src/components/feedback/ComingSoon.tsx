import { Empty } from 'antd'

interface ComingSoonProps {
  /** Short description of what this section will hold once implemented. */
  description: string
}

/** Placeholder body for sections that are wired into navigation but not built yet. */
export function ComingSoon({ description }: ComingSoonProps) {
  return (
    <Empty
      image={Empty.PRESENTED_IMAGE_SIMPLE}
      description={description}
      style={{ paddingBlock: 48 }}
    />
  )
}
