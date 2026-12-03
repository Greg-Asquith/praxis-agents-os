// apps/web/src/components/shell/sidebar-header.tsx

import { appConfig } from "@/config/app"

export function SidebarHeader() {
  return (
    <div className="flex h-16 shrink-0 items-center gap-3 px-4">
      <div className="flex min-w-0 items-center gap-3 px-1">
        <img
          alt={appConfig.name.charAt(0)}
          className="size-8 shrink-0 rounded-lg"
          src={appConfig.logoSrc}
        />
        <div className="min-w-0">
          <p className="truncate text-sm font-medium">{appConfig.name}</p>
        </div>
      </div>
    </div>
  )
}
