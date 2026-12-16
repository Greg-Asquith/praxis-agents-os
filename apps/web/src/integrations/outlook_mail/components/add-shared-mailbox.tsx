// apps/web/src/integrations/outlook_mail/components/add-shared-mailbox.tsx

import { useId, useState, type SubmitEvent } from "react"
import { PlusIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import type { ResourceLookupProps } from "@/integrations/contract"
import { formString } from "@/lib/forms"

export function AddSharedMailbox({
  disabled,
  grantedScopes,
  onAdd,
  selectionChanged,
}: ResourceLookupProps) {
  const addressId = useId()
  const [open, setOpen] = useState(false)

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const address = formString(new FormData(event.currentTarget), "address").trim()
    if (await onAdd(address)) setOpen(false)
  }

  return (
    <div className="flex flex-col items-start gap-2">
      <Button
        aria-expanded={open}
        disabled={disabled}
        onClick={() => {
          setOpen(!open)
        }}
        size="sm"
        type="button"
        variant="outline"
      >
        <PlusIcon data-icon="inline-start" />
        Add shared mailbox
      </Button>
      {open &&
        (grantedScopes === null || grantedScopes.includes("Mail.Read.Shared") ? (
          <form className="flex w-full flex-col gap-2" onSubmit={(event) => void submit(event)}>
            <label htmlFor={addressId} className="flex flex-col gap-1 text-sm">
              Shared mailbox address
              <Input
                id={addressId}
                autoComplete="off"
                disabled={disabled}
                maxLength={254}
                name="address"
                placeholder="support@example.com"
                required
                type="email"
              />
            </label>
            <p className="text-muted-foreground text-xs">
              Use the address you open in Outlook. Agents can read messages and attachments, but
              can't change or send mail from this mailbox.
            </p>
            <Button className="self-start" disabled={disabled} size="sm" type="submit">
              {selectionChanged ? "Add and save selection" : "Verify and add"}
            </Button>
          </form>
        ) : (
          <p className="text-muted-foreground text-sm" role="status">
            Reconnect your Outlook account from the account menu to grant read access to shared
            mailboxes.
          </p>
        ))}
    </div>
  )
}
