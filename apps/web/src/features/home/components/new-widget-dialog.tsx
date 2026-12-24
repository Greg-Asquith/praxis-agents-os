// apps/web/src/features/home/components/new-widget-dialog.tsx

import { Link } from "@tanstack/react-router"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"

export function NewWidgetDialog({
  onOpenChange,
  open,
}: {
  onOpenChange: (open: boolean) => void
  open: boolean
}) {
  return (
    <Dialog onOpenChange={onOpenChange} open={open}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New Widget</DialogTitle>
          <DialogDescription>
            Tell an agent what you want to see on Home, such as a countdown to a launch. Ask for
            changes until it looks right, then add it.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
          <Button
            nativeButton={false}
            render={
              <Link
                search={{ prompt: "Build a widget for my Home that shows " }}
                to="/conversations/new"
              />
            }
          >
            Start A Conversation
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
