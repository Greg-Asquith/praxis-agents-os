// apps/web/src/components/shell/page-header.tsx

import type { ReactNode } from "react"

type PageHeaderProps = {
  actions?: ReactNode
  description?: ReactNode
  icon?: ReactNode
  title: ReactNode
}

export function PageHeader({ actions, description, icon, title }: PageHeaderProps) {
  return (
    <header className="flex flex-col justify-between gap-4 md:flex-row md:items-start">
      <div className="flex min-w-0 items-center gap-4">
        {icon}
        <div className="min-w-0">
          <h1 className="font-heading text-2xl font-semibold tracking-tight">{title}</h1>
          {description ? (
            <div className="text-muted-foreground mt-2 max-w-3xl text-sm">{description}</div>
          ) : null}
        </div>
      </div>
      {actions ? <div className="shrink-0">{actions}</div> : null}
    </header>
  )
}
