// apps/web/src/components/forms/scope-filter-menu.tsx

import { FilterMenu } from "@/components/ui/filter-menu"

export type ContentScopeFilter = "all" | "workspace" | "platform"

// Chooses between this workspace's items, the ones shared with every workspace, or both.
export function ScopeFilterMenu({
  ariaLabel,
  disabled,
  onChange,
  value,
  workspaceName,
}: {
  ariaLabel: string
  disabled: boolean
  onChange: (value: ContentScopeFilter) => void
  value: ContentScopeFilter
  workspaceName: string
}) {
  return (
    <FilterMenu
      ariaLabel={ariaLabel}
      disabled={disabled}
      label="Showing"
      onChange={onChange}
      options={[
        { value: "all", label: "All" },
        { value: "workspace", label: workspaceName },
        { value: "platform", label: "Shared" },
      ]}
      value={value}
    />
  )
}
