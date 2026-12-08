// apps/web/src/features/brand-kits/components/brand-kits-panel.tsx

import { useState } from "react"
import { useQuery, useSuspenseQuery } from "@tanstack/react-query"
import {
  ArrowRightLeftIcon,
  FileTextIcon,
  LoaderCircleIcon,
  MoreHorizontalIcon,
  PaletteIcon,
  PencilIcon,
  PlusIcon,
  Trash2Icon,
} from "lucide-react"

import {
  ACTIVATABLE_ROW_CLASS_NAME,
  handleRowKeyDown,
  stopRowClick,
} from "@/components/data-table/row-activation"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ConfirmDialog } from "@/components/ui/confirm-dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { EmptyState } from "@/components/ui/empty-state"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { currentUserQueryOptions } from "@/features/auth/api/get-current-user"
import { useDeleteBrandKitMutation } from "@/features/brand-kits/api/delete-brand-kit"
import { masterBrandKitQueryOptions } from "@/features/brand-kits/api/get-master-brand-kit"
import { brandKitsQueryOptions } from "@/features/brand-kits/api/list-brand-kits"
import { useSaveBrandKitMutation } from "@/features/brand-kits/api/save-brand-kit"
import { BrandGuideDialog } from "@/features/brand-kits/components/brand-guide-dialog"
import { BrandKitDialog } from "@/features/brand-kits/components/brand-kit-dialog"
import { BrandSwatchRow } from "@/features/brand-kits/components/brand-swatches"
import { MoveBrandKitDialog } from "@/features/brand-kits/components/move-brand-kit-dialog"
import type { BrandKit, BrandKitPayload } from "@/features/brand-kits/types"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { canEditWorkspace, canManageWorkspace } from "@/features/workspaces/permissions"
import { getErrorMessage } from "@/lib/api/errors"
import { formatDateTime } from "@/lib/format"

type Editor = { kit: BrandKit | null; master: boolean }

export function BrandKitsPanel() {
  const { workspace } = useActiveWorkspace()
  const { data: user } = useSuspenseQuery(currentUserQueryOptions())
  const { data } = useSuspenseQuery(brandKitsQueryOptions())
  // Super admins also see the master kit while it's a draft.
  const masterQuery = useQuery({ ...masterBrandKitQueryOptions(), enabled: user.is_super_admin })
  const master = user.is_super_admin ? (masterQuery.data ?? data.master) : data.master
  const canEdit = canEditWorkspace(workspace.current_user_role)
  const canMove = canManageWorkspace(workspace.current_user_role)
  const saveMutation = useSaveBrandKitMutation()
  const deleteMutation = useDeleteBrandKitMutation()
  const [editor, setEditor] = useState<Editor | null>(null)
  const [readingGuide, setReadingGuide] = useState(false)
  const [moveTarget, setMoveTarget] = useState<BrandKit | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<BrandKit | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  function save(payload: BrandKitPayload) {
    const kitId = editor?.master ? "master" : (editor?.kit?.id ?? null)
    return saveMutation.mutateAsync({ kitId, payload })
  }

  async function deleteKit() {
    if (!deleteTarget) return
    setDeleteError(null)
    try {
      await deleteMutation.mutateAsync(deleteTarget)
      setDeleteTarget(null)
    } catch (error) {
      setDeleteError(getErrorMessage(error))
      setDeleteTarget(null)
    }
  }

  const rows = master ? [master, ...data.kits] : data.kits

  return (
    <Card className="border-0 bg-transparent shadow-none ring-0">
      <CardHeader className="px-1">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <CardTitle>Brand Kits</CardTitle>
            <CardDescription className="mt-1 max-w-2xl">
              Keep each brand's colours, fonts, logos, and voice in one place, so agents make
              on-brand work. Add one kit for each brand this workspace works for.
            </CardDescription>
          </div>
          <div className="flex gap-2">
            {user.is_super_admin && masterQuery.isSuccess && !master ? (
              <Button
                onClick={() => {
                  setEditor({ kit: null, master: true })
                }}
                type="button"
                variant="outline"
              >
                Set Up Master Kit
              </Button>
            ) : null}
            {canEdit && rows.length > 0 ? (
              <>
                <Button
                  onClick={() => {
                    setReadingGuide(true)
                  }}
                  type="button"
                  variant="outline"
                >
                  <FileTextIcon data-icon="inline-start" />
                  Create From Brand Guide
                </Button>
                <Button
                  onClick={() => {
                    setEditor({ kit: null, master: false })
                  }}
                  type="button"
                >
                  <PlusIcon data-icon="inline-start" />
                  New Brand Kit
                </Button>
              </>
            ) : null}
          </div>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 px-1">
        {deleteError ? (
          <Alert variant="destructive">
            <AlertTitle>Brand Kit not deleted</AlertTitle>
            <AlertDescription>{deleteError}</AlertDescription>
          </Alert>
        ) : null}
        {rows.length === 0 ? (
          <EmptyState
            action={
              canEdit ? (
                <div className="flex flex-wrap justify-center gap-2">
                  <Button
                    onClick={() => {
                      setReadingGuide(true)
                    }}
                    type="button"
                  >
                    <FileTextIcon data-icon="inline-start" />
                    Create From Brand Guide
                  </Button>
                  <Button
                    onClick={() => {
                      setEditor({ kit: null, master: false })
                    }}
                    type="button"
                    variant="outline"
                  >
                    <PlusIcon data-icon="inline-start" />
                    New Brand Kit
                  </Button>
                </div>
              ) : null
            }
            description="Upload a brand guide, or add a brand's colours, fonts, logos, and voice by hand, so agents can use them."
            icon={<PaletteIcon />}
            title="No Brand Kits yet"
          />
        ) : (
          <div className="overflow-x-auto rounded-md border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Brand</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Logos</TableHead>
                  <TableHead>Updated</TableHead>
                  <TableHead className="w-10">
                    <span className="sr-only">Actions</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((kit) => {
                  const isMaster = kit.scope === "platform"
                  const editable = isMaster ? user.is_super_admin : kit.can_edit
                  const isReading = kit.extraction_status === "reading"
                  const edit = () => {
                    setEditor({ kit, master: isMaster })
                  }
                  const opens = editable && !isReading
                  return (
                    <TableRow
                      aria-label={opens ? `Edit ${kit.name}` : undefined}
                      className={opens ? ACTIVATABLE_ROW_CLASS_NAME : undefined}
                      key={kit.id}
                      onClick={opens ? edit : undefined}
                      onKeyDown={
                        opens
                          ? (event) => {
                              handleRowKeyDown(event, edit)
                            }
                          : undefined
                      }
                      tabIndex={opens ? 0 : undefined}
                    >
                      <TableCell>
                        <div className="flex min-w-48 flex-col gap-1.5">
                          <span className="flex items-center gap-2 font-medium">
                            {kit.name}
                            {isMaster ? <Badge variant="secondary">Master</Badge> : null}
                          </span>
                          <BrandSwatchRow colours={kit.colours} />
                        </div>
                      </TableCell>
                      <TableCell>
                        <KitStatus kit={kit} />
                      </TableCell>
                      <TableCell>{kit.logos.length}</TableCell>
                      <TableCell className="text-muted-foreground whitespace-nowrap">
                        {formatDateTime(kit.updated_at)}
                      </TableCell>
                      <TableCell onClick={stopRowClick}>
                        {editable ? (
                          <KitActions
                            canMove={canMove && !isMaster}
                            isReading={isReading}
                            kit={kit}
                            onDelete={() => {
                              setDeleteError(null)
                              setDeleteTarget(kit)
                            }}
                            onEdit={edit}
                            onMove={() => {
                              setMoveTarget(kit)
                            }}
                          />
                        ) : null}
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>

      {editor ? (
        <BrandKitDialog
          isPending={saveMutation.isPending}
          key={editor.kit?.id ?? (editor.master ? "master" : "new")}
          kit={editor.kit}
          master={editor.master}
          onOpenChange={(open) => {
            if (!open && !saveMutation.isPending) setEditor(null)
          }}
          onSubmit={save}
        />
      ) : null}

      {readingGuide ? (
        <BrandGuideDialog
          onOpenChange={(open) => {
            if (!open) setReadingGuide(false)
          }}
        />
      ) : null}

      {moveTarget ? (
        <MoveBrandKitDialog
          currentWorkspaceId={workspace.id}
          kit={moveTarget}
          onOpenChange={(open) => {
            if (!open) setMoveTarget(null)
          }}
        />
      ) : null}

      <ConfirmDialog
        confirmIcon={<Trash2Icon data-icon="inline-start" />}
        confirmLabel="Delete Brand Kit"
        confirmPendingLabel="Deleting"
        description={
          deleteTarget?.scope === "platform"
            ? `Delete the master kit ${deleteTarget.name}? No workspace can use it after this. Its logos stay in Files.`
            : `Delete ${deleteTarget?.name ?? "this kit"}? Its logos and brand guide stay in Files.`
        }
        isPending={deleteMutation.isPending}
        onConfirm={deleteKit}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null)
        }}
        open={deleteTarget !== null}
        title="Delete Brand Kit?"
      />
    </Card>
  )
}

function KitStatus({ kit }: { kit: BrandKit }) {
  if (kit.extraction_status === "reading") {
    return (
      <Badge variant="secondary">
        <LoaderCircleIcon className="animate-spin" data-icon="inline-start" />
        Reading Guide
      </Badge>
    )
  }
  if (kit.extraction_status === "failed") {
    return (
      <div className="flex max-w-64 flex-col items-start gap-1">
        <Badge variant="destructive">Guide Not Read</Badge>
        <span className="text-muted-foreground text-xs">{kit.extraction_error}</span>
      </div>
    )
  }
  return (
    <Badge variant={kit.status === "confirmed" ? "success" : "warning"}>
      {kit.status === "confirmed" ? "Confirmed" : "Draft"}
    </Badge>
  )
}

function KitActions({
  canMove,
  isReading,
  kit,
  onDelete,
  onEdit,
  onMove,
}: {
  canMove: boolean
  // The draft is replaced when reading ends, so only Delete is offered meanwhile.
  isReading: boolean
  kit: BrandKit
  onDelete: () => void
  onEdit: () => void
  onMove: () => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            aria-label={`Actions for ${kit.name}`}
            size="icon-sm"
            type="button"
            variant="ghost"
          />
        }
      >
        <MoreHorizontalIcon />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {!isReading ? (
          <DropdownMenuItem onClick={onEdit}>
            <PencilIcon />
            Edit
          </DropdownMenuItem>
        ) : null}
        {canMove && !isReading ? (
          <DropdownMenuItem onClick={onMove}>
            <ArrowRightLeftIcon />
            Move to Workspace
          </DropdownMenuItem>
        ) : null}
        <DropdownMenuItem onClick={onDelete} variant="destructive">
          <Trash2Icon />
          Delete
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
