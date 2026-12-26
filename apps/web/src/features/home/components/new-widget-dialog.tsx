// apps/web/src/features/home/components/new-widget-dialog.tsx

import { Link } from "@tanstack/react-router"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { WorkspaceWidgets } from "@/features/home/components/workspace-widgets"

// The two ways to get a widget: ask an agent for one, or add one the workspace already has.
export function NewWidgetDialog({
  onOpenChange,
  open,
}: {
  onOpenChange: (open: boolean) => void
  open: boolean
}) {
  return (
    <Dialog onOpenChange={onOpenChange} open={open}>
      <DialogContent className="max-h-[85vh] grid-rows-[auto_auto_minmax(0,1fr)] sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>New Widget</DialogTitle>
        </DialogHeader>
        <section className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 flex-1 basis-64">
            <h3 className="font-medium">Build With An Agent</h3>
            <p className="text-muted-foreground">
              Say what you want to see, such as a countdown to a launch.
            </p>
          </div>
          <Button
            nativeButton={false}
            render={
              <Link
                search={{ prompt: "Build a widget for my Home that shows " }}
                to="/conversations/new"
              />
            }
            variant="outline"
          >
            Start A Conversation
          </Button>
        </section>
        <WorkspaceWidgets />
      </DialogContent>
    </Dialog>
  )
}
