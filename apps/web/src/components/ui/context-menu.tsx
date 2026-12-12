// apps/web/src/components/ui/context-menu.tsx

import { ContextMenu as ContextMenuPrimitive } from "@base-ui/react/context-menu"

// Base UI shares one popup between menus, so use DropdownMenuContent and its items inside.
function ContextMenu(props: ContextMenuPrimitive.Root.Props) {
  return <ContextMenuPrimitive.Root data-slot="context-menu" {...props} />
}

function ContextMenuTrigger(props: ContextMenuPrimitive.Trigger.Props) {
  return <ContextMenuPrimitive.Trigger data-slot="context-menu-trigger" {...props} />
}

export { ContextMenu, ContextMenuTrigger }
