// apps/web/src/integrations/ads/components/setting-rows.tsx

import { ChevronDownIcon } from "lucide-react"
import {
  createContext,
  use,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react"
import { createPortal } from "react-dom"

import { cn } from "@/lib/utils"

// From this width the rows become a list of sections beside the open one's fields.
const WIDE_FROM = 640

type OpenRow = {
  open: string | null
  setOpen: (key: string | null) => void
  // Set when wide: rows list on the left, and the open row's fields and the lines go here.
  pane: HTMLElement | null
  lines: HTMLElement | null
}

const OpenRowContext = createContext<OpenRow | null>(null)

/**
 * Settings as one-line rows that open in place. With `sections` and room, the rows become sections
 * beside the open one's fields; rows nested inside another row always open in place.
 */
export function SettingRows({
  ariaLabel,
  bare = false,
  children,
  defaultOpen = null,
  sections = false,
}: {
  ariaLabel: string
  // True where the surrounding card or modal already draws the border.
  bare?: boolean
  children: ReactNode
  defaultOpen?: string | null
  // With room, show the rows as sections beside the open one's fields.
  sections?: boolean
}) {
  const nested = use(OpenRowContext) !== null
  const [open, setOpen] = useState(defaultOpen)
  const [wide, setWide] = useState(false)
  const [pane, setPane] = useState<HTMLElement | null>(null)
  const [lines, setLines] = useState<HTMLElement | null>(null)
  const section = useRef<HTMLElement>(null)
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!sections || nested || !section.current) return
    const observer = new ResizeObserver(([entry]) => {
      const next = (entry?.contentRect.width ?? 0) >= WIDE_FROM
      setWide(next)
      // Side by side, one section is always showing.
      const first = list.current?.querySelector<HTMLElement>("[data-row-key]")?.dataset["rowKey"]
      if (next && first) setOpen((current) => current ?? first)
    })
    observer.observe(section.current)
    return () => {
      observer.disconnect()
    }
  }, [sections, nested])
  const value = useMemo(
    () => ({ open, setOpen, pane: wide ? pane : null, lines: wide ? lines : null }),
    [open, wide, pane, lines]
  )
  return (
    <OpenRowContext value={value}>
      <section
        ref={section}
        aria-label={ariaLabel}
        // Side by side inside a card, the card is the frame, so no box of its own.
        className={cn("min-w-0", !bare && !wide && "overflow-hidden rounded-lg border")}
      >
        {wide ? (
          <div
            ref={setLines}
            className={cn("grid min-w-0 gap-4 empty:hidden", bare ? "border-b p-4" : "pb-4")}
          />
        ) : null}
        <div className={cn("min-w-0", wide && "flex", wide && !bare && "gap-6")}>
          <div
            ref={list}
            className={cn(
              wide
                ? cn(
                    "bg-muted/30 grid w-64 shrink-0 content-start gap-0.5 p-2",
                    bare ? "border-r" : "rounded-lg"
                  )
                : "divide-y"
            )}
          >
            {children}
          </div>
          {wide ? (
            <div
              ref={setPane}
              className={cn("grid min-w-0 flex-1 content-start gap-4", bare ? "p-5" : "py-2")}
            />
          ) : null}
        </div>
      </section>
    </OpenRowContext>
  )
}

/** One setting: its title and current value, and its controls when opened. */
export function SettingRow({
  children,
  rowKey,
  summary,
  title,
  tone = "neutral",
}: {
  children: ReactNode
  rowKey: string
  summary: ReactNode
  title: string
  tone?: "neutral" | "warning" | "error"
}) {
  const id = useId()
  const rows = use(OpenRowContext)
  const [ownOpen, setOwnOpen] = useState(false)
  const open = rows ? rows.open === rowKey : ownOpen
  const pane = rows?.pane ?? null
  const toggle = () => {
    if (rows) rows.setOpen(open && !pane ? null : rowKey)
    else setOwnOpen(!open)
  }
  const summaryClass = cn(
    "min-w-0 text-sm",
    tone === "warning" && "text-warning-text",
    tone === "error" && "text-destructive",
    tone === "neutral" && "text-foreground/80"
  )
  if (pane)
    return (
      <>
        <button
          aria-controls={open ? `${id}-body` : undefined}
          aria-current={open ? "true" : undefined}
          className={cn(
            "focus-visible:ring-ring/50 grid min-w-0 cursor-pointer gap-0.5 rounded-md px-3 py-2 text-left outline-none focus-visible:ring-3",
            open ? "bg-background ring-border shadow-xs ring-1" : "hover:bg-muted/60"
          )}
          data-row-key={rowKey}
          onClick={toggle}
          type="button"
        >
          <span className="text-sm font-medium">{title}</span>
          <span className={cn(summaryClass, "line-clamp-2 text-xs")}>{summary}</span>
        </button>
        {open
          ? createPortal(
              <div
                aria-label={title}
                className="grid max-w-2xl min-w-0 gap-4"
                id={`${id}-body`}
                role="region"
              >
                {children}
              </div>,
              pane
            )
          : null}
      </>
    )
  return (
    <div className={cn("min-w-0", open && "bg-muted/40")} data-row-key={rowKey}>
      <button
        aria-controls={open ? `${id}-body` : undefined}
        aria-expanded={open}
        className="hover:bg-muted/60 focus-visible:ring-ring/50 flex min-h-11 w-full min-w-0 cursor-pointer items-center gap-3 px-3 py-2 text-left outline-none focus-visible:ring-3 focus-visible:ring-inset"
        onClick={toggle}
        type="button"
      >
        <span className="w-36 shrink-0 text-sm font-medium">{title}</span>
        <span className={cn(summaryClass, "flex-1 truncate")}>{summary}</span>
        <ChevronDownIcon
          aria-hidden="true"
          className={cn(
            "text-muted-foreground size-4 shrink-0 transition-transform",
            open && "rotate-180"
          )}
        />
      </button>
      {open ? (
        <div className="grid min-w-0 gap-3 px-3 pt-1 pb-3" id={`${id}-body`}>
          {children}
        </div>
      ) : null}
    </div>
  )
}

/** A setting that is always shown, such as the name: above the sections when wide. */
export function SettingLine({
  children,
  htmlFor,
  title,
}: {
  children: ReactNode
  htmlFor?: string | undefined
  title: string
}) {
  const lines = use(OpenRowContext)?.lines ?? null
  if (lines)
    return createPortal(
      <div className="grid max-w-2xl min-w-0 gap-1.5">
        <label className="text-sm font-medium" htmlFor={htmlFor}>
          {title}
        </label>
        {children}
      </div>,
      lines
    )
  return (
    <div className="flex min-h-11 min-w-0 items-center gap-3 px-3 py-1.5">
      <label className="w-36 shrink-0 text-sm font-medium" htmlFor={htmlFor}>
        {title}
      </label>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}
