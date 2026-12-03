// apps/web/src/features/auth/components/auth-brand-panel.tsx

import type { CSSProperties } from "react"
import {
  ArrowRightIcon,
  ArrowUpIcon,
  CalendarDaysIcon,
  ChartColumnIcon,
  ChartLineIcon,
  CheckIcon,
  ChevronRightIcon,
  ClockIcon,
  HouseIcon,
  MailIcon,
  MessageCircleIcon,
  MousePointer2Icon,
  PaperclipIcon,
  ShieldCheckIcon,
  SparklesIcon,
  XIcon,
} from "lucide-react"

import { appConfig } from "@/config/app"
import { cn } from "@/lib/utils"

// Every colour comes from theme variables so a deployment reskin restyles the scene.
const dotGridStyle: CSSProperties = {
  backgroundImage:
    "radial-gradient(circle, color-mix(in oklch, var(--foreground) 9%, transparent) 1px, transparent 1.5px)",
  backgroundSize: "22px 22px",
  maskImage: "radial-gradient(ellipse 72% 66% at 52% 52%, black 25%, transparent 100%)",
  WebkitMaskImage: "radial-gradient(ellipse 72% 66% at 52% 52%, black 25%, transparent 100%)",
}

const cardClass =
  "bg-card absolute rounded-2xl border shadow-[0_1px_2px_color-mix(in_oklch,var(--foreground)_5%,transparent),0_8px_16px_-8px_color-mix(in_oklch,var(--foreground)_10%,transparent),0_28px_56px_-24px_color-mix(in_oklch,var(--foreground)_22%,transparent)]"

const floatClass = "animate-[auth-float_9s_ease-in-out_infinite] motion-reduce:animate-none"

export function AuthBrandMark({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-3", className)}>
      <img
        alt={appConfig.name.charAt(0)}
        className="size-8 shrink-0 rounded-lg"
        src={appConfig.logoSrc}
      />
      <span className="font-heading text-sm font-medium">{appConfig.name}</span>
    </div>
  )
}

export function AuthBrandPanel() {
  return (
    <section className="bg-muted dark:bg-background text-foreground relative hidden overflow-hidden border-r p-10 lg:flex lg:flex-col">
      <div aria-hidden="true" className="absolute inset-0" style={dotGridStyle} />
      <AuthBrandMark className="relative z-10" />
      <div
        aria-hidden="true"
        className="absolute top-1/2 left-1/2 h-150 w-170 -translate-x-1/2 translate-y-[-47%] scale-80 xl:scale-90 2xl:scale-100"
      >
        <WorkspaceWindow />
        <ScheduleCard />
        <ApprovalCard />
      </div>
    </section>
  )
}

function Bar({ className }: { className?: string }) {
  return <div className={cn("bg-foreground/8 h-1.75 shrink-0 rounded-full", className)} />
}

const railIcons = [
  { id: "home", Icon: HouseIcon },
  { id: "chat", Icon: MessageCircleIcon },
  { id: "schedule", Icon: CalendarDaysIcon },
  { id: "approvals", Icon: ShieldCheckIcon },
  { id: "reports", Icon: ChartLineIcon },
]

function WorkspaceWindow() {
  return (
    <div
      className={cn(
        cardClass,
        floatClass,
        "top-14 left-10 flex h-101 w-130 flex-col overflow-hidden"
      )}
    >
      <div className="bg-foreground/2 flex h-11 shrink-0 items-center gap-2.5 border-b px-3.5">
        <div className="bg-primary size-4.5 rounded-[5px]" />
        <Bar className="bg-foreground/20 w-21.5" />
        <ChevronRightIcon className="text-muted-foreground/60 size-3" strokeWidth={2.5} />
        <Bar className="w-16" />
        <div className="ml-auto flex items-center gap-2">
          <div className="flex -space-x-1.75">
            {["bg-agent-1", "bg-agent-6", "bg-agent-3"].map((color) => (
              <div
                key={color}
                className={cn("border-card size-5.5 rounded-[7px] border-2", color)}
              />
            ))}
          </div>
          <div className="bg-primary/20 size-6 rounded-full" />
        </div>
      </div>
      <div className="flex min-h-0 flex-1">
        <div className="bg-foreground/2 flex w-13 shrink-0 flex-col items-center gap-1.5 border-r pt-3">
          {railIcons.map(({ id, Icon }) => (
            <div
              key={id}
              className={cn(
                "flex size-8 items-center justify-center rounded-[9px]",
                id === "chat" ? "bg-primary/12 text-primary" : "text-muted-foreground/80"
              )}
            >
              <Icon className="size-4.25" />
            </div>
          ))}
        </div>
        <Conversation />
      </div>
    </div>
  )
}

function Conversation() {
  return (
    <div className="bg-card flex min-w-0 flex-1 flex-col gap-3.5 px-5 pt-4.5 pb-3.5">
      <div className="bg-primary/10 flex flex-col items-end gap-1.75 self-end rounded-xl rounded-br-sm px-3 py-2.75">
        <Bar className="bg-primary/20 w-42" />
        <Bar className="bg-primary/20 w-26" />
      </div>
      <div className="flex items-start gap-2.5">
        <div className="bg-agent-1 text-primary-foreground flex size-6.5 shrink-0 items-center justify-center rounded-lg">
          <SparklesIcon className="size-3.5" strokeWidth={2.4} />
        </div>
        <div className="flex flex-1 flex-col gap-2 pt-0.75">
          <div className="flex gap-1.5">
            <Bar className="bg-foreground/20 w-13.5" />
            <Bar className="bg-foreground/5 h-1.5 w-7" />
          </div>
          <Bar className="w-[92%]" />
          <Bar className="w-[74%]" />
          <ToolSteps />
        </div>
      </div>
      <div className="mt-auto flex h-9.5 shrink-0 items-center gap-2 rounded-[11px] border pr-1.25 pl-3">
        <PaperclipIcon className="text-muted-foreground/70 size-3.75" />
        <div className="bg-foreground h-4 w-px animate-pulse motion-reduce:animate-none" />
        <div className="bg-foreground/8 text-muted-foreground ml-auto flex size-7 items-center justify-center rounded-lg">
          <ArrowUpIcon className="size-3.5" strokeWidth={2.4} />
        </div>
      </div>
    </div>
  )
}

const chartBars = ["h-1.75", "h-2.75", "h-2.25", "h-3.75", "h-4.5"]

function ToolSteps() {
  return (
    <div className="mt-1 overflow-hidden rounded-[10px] border">
      <div className="flex items-center gap-2.5 px-2.75 py-2.25">
        <div className="bg-link/12 text-link flex size-5.5 shrink-0 items-center justify-center rounded-md">
          <MailIcon className="size-3.25" strokeWidth={2.2} />
        </div>
        <Bar className="bg-foreground/20 w-19" />
        <Bar className="bg-foreground/5 h-1.5 w-13" />
        <div className="bg-success/12 text-success ml-auto flex h-5 items-center gap-1.25 rounded-full px-2">
          <CheckIcon className="size-2.75" strokeWidth={3} />
          <div className="bg-success/30 h-1.25 w-4.5 rounded-full" />
        </div>
      </div>
      <div className="flex items-center gap-2.5 border-t px-2.75 py-2.25">
        <div className="bg-agent-2/12 text-agent-2 flex size-5.5 shrink-0 items-center justify-center rounded-md">
          <ChartColumnIcon className="size-3.25" strokeWidth={2.2} />
        </div>
        <Bar className="bg-foreground/20 w-16" />
        <Bar className="bg-foreground/5 h-1.5 w-10" />
        <div className="ml-auto flex h-4.5 items-end gap-0.75">
          {chartBars.map((height, index) => (
            <div
              key={height}
              className={cn(
                "w-1.25 rounded-xs",
                height,
                index === chartBars.length - 1 ? "bg-agent-2" : "bg-agent-2/25"
              )}
            />
          ))}
        </div>
      </div>
      <div className="bg-primary/4 flex items-center gap-2.5 border-t px-2.75 py-2.25">
        <div className="border-primary/20 border-t-primary size-4.5 shrink-0 animate-spin rounded-full border-[2.4px] motion-reduce:animate-none" />
        <Bar className="bg-primary/15 w-24" />
        <div className="ml-auto flex gap-1">
          {["", "[animation-delay:150ms]", "[animation-delay:300ms]"].map((delay) => (
            <span
              key={delay}
              className={cn(
                "bg-muted-foreground size-1.25 animate-pulse rounded-full motion-reduce:animate-none",
                delay
              )}
            />
          ))}
        </div>
      </div>
    </div>
  )
}

const weekDays = [
  { day: "mon", state: "planned" },
  { day: "tue", state: "planned" },
  { day: "wed", state: "today" },
  { day: "thu", state: "planned" },
  { day: "fri", state: "planned" },
  { day: "sat", state: "off" },
  { day: "sun", state: "off" },
]

function ScheduleCard() {
  return (
    <div
      className={cn(
        cardClass,
        floatClass,
        "top-0 left-0 z-10 flex w-59 flex-col gap-3 p-3.5 [animation-delay:-3s]"
      )}
    >
      <div className="flex items-center gap-2.75">
        <div className="bg-link/12 text-link flex size-8.5 shrink-0 items-center justify-center rounded-[10px]">
          <ClockIcon className="size-4.25" />
        </div>
        <div className="flex flex-1 flex-col gap-1.75">
          <Bar className="bg-foreground/20 w-23" />
          <Bar className="bg-foreground/5 h-1.5 w-15" />
        </div>
        <div className="bg-primary relative h-4.5 w-8 shrink-0 rounded-full">
          <div className="bg-primary-foreground absolute top-0.5 right-0.5 size-3.5 rounded-full shadow-sm" />
        </div>
      </div>
      <div className="grid grid-cols-7 gap-1">
        {weekDays.map(({ day, state }) => (
          <div
            key={day}
            className={cn(
              "h-4.5 rounded-[5px]",
              state === "today" && "bg-primary",
              state === "planned" && "bg-primary/12",
              state === "off" && "bg-foreground/5"
            )}
          />
        ))}
      </div>
    </div>
  )
}

const approvalRows = [
  { color: "bg-agent-1", name: "w-19.5", before: "w-7.5", after: "w-7.5" },
  { color: "bg-agent-7", name: "w-24", before: "w-6", after: "w-9" },
  { color: "bg-agent-5", name: "w-16", before: "w-8.5", after: "w-7" },
]

function ApprovalCard() {
  return (
    <div
      className={cn(
        cardClass,
        floatClass,
        "top-75 left-81 z-20 flex w-87 flex-col gap-3.25 p-4 [animation-delay:-6s]"
      )}
    >
      <div className="flex items-center gap-2.75">
        <div className="bg-primary/12 text-primary flex size-8 shrink-0 items-center justify-center rounded-[10px]">
          <ShieldCheckIcon className="size-4.25" />
        </div>
        <div className="flex flex-1 flex-col gap-1.75">
          <Bar className="bg-foreground/20 w-30" />
          <Bar className="bg-foreground/5 h-1.5 w-19.5" />
        </div>
        <div className="bg-primary/12 flex h-5.5 items-center gap-1.25 rounded-full px-2.25">
          <div className="bg-primary size-1.5 rounded-full" />
          <div className="bg-primary/30 h-1.25 w-6.5 rounded-full" />
        </div>
      </div>
      <div className="overflow-hidden rounded-[10px] border">
        <div className="bg-foreground/3 flex items-center gap-2.5 border-b px-2.75 py-2">
          <Bar className="bg-foreground/10 h-1.5 w-11.5" />
          <Bar className="bg-foreground/10 ml-auto h-1.5 w-7.5" />
          <Bar className="bg-foreground/10 ml-8.5 h-1.5 w-7.5" />
        </div>
        {approvalRows.map((row) => (
          <div
            key={row.color}
            className="flex items-center gap-2.5 border-b px-2.75 py-2.5 last:border-b-0"
          >
            <div className={cn("size-4.5 shrink-0 rounded-[5px]", row.color)} />
            <Bar className={cn("bg-foreground/20", row.name)} />
            <Bar className={cn("bg-foreground/6 ml-auto", row.before)} />
            <ArrowRightIcon className="text-muted-foreground/60 size-3.25" strokeWidth={2.4} />
            <Bar className={cn("bg-success/30", row.after)} />
          </div>
        ))}
      </div>
      <div className="flex justify-end gap-2">
        <div className="text-muted-foreground bg-card flex h-8.5 items-center gap-2 rounded-[9px] border px-3.5">
          <XIcon className="size-3.25" strokeWidth={2.6} />
          <Bar className="bg-foreground/10 w-8.5" />
        </div>
        <div className="bg-primary text-primary-foreground relative flex h-8.5 items-center gap-2 rounded-[9px] px-3.5 shadow-[0_4px_10px_-4px_color-mix(in_oklch,var(--primary)_60%,transparent)]">
          <CheckIcon className="size-3.25" strokeWidth={3} />
          <Bar className="bg-primary-foreground/55 w-11.5" />
          <MousePointer2Icon
            className="fill-foreground stroke-background absolute -right-3 -bottom-4 size-5.5 animate-[auth-press_4s_ease-in-out_infinite] drop-shadow-md motion-reduce:animate-none"
            strokeWidth={1.6}
          />
        </div>
      </div>
    </div>
  )
}
