// apps/web/src/integrations/meta_ads/components/object-details.tsx

import { ChevronRightIcon } from "lucide-react"
import { Fragment, useId, useState } from "react"

import { Badge } from "@/components/ui/badge"
import { MediaFrame } from "@/integrations/meta_ads/components/media-frame"
import { MetaAdsLink } from "@/integrations/meta_ads/components/outcome-table"
import { adsManagerObjectUrl } from "@/integrations/meta_ads/lib/ads-manager-link"
import { MediaAccountContext } from "@/integrations/meta_ads/lib/meta-pictures"
import type {
  AdDetails,
  MetaAdsDetails,
  ObjectDetails,
} from "@/integrations/meta_ads/lib/object-details"
import { titleCaseToken } from "@/lib/format"
import { cn } from "@/lib/utils"

// Up to this many open at once; past it only the first does, so the rest can be scanned.
const MAX_OPEN = 3

/** Campaigns, ad sets, or ads as rows that open to the ad itself or a plain summary. */
export function ObjectDetailsList({
  accountId,
  details: { objects, objectType },
}: {
  accountId: string
  details: MetaAdsDetails
}) {
  return (
    <MediaAccountContext value={accountId}>
      <ul className="divide-border grid min-w-0 divide-y overflow-hidden rounded-lg border">
        {objects.map((object, index) => (
          <ObjectRow
            key={object.settings.id}
            defaultOpen={index === 0 || objects.length <= MAX_OPEN}
            managerUrl={adsManagerObjectUrl(objectType, accountId, object.settings.id)}
            object={object}
          />
        ))}
      </ul>
    </MediaAccountContext>
  )
}

function ObjectRow({
  defaultOpen,
  managerUrl,
  object,
}: {
  defaultOpen: boolean
  managerUrl: string | null
  object: ObjectDetails
}) {
  const id = useId()
  const [open, setOpen] = useState(defaultOpen)
  const { ad, settings } = object
  const status = settings.effective_status ?? settings.status
  const thumbnail = ad?.media ?? ad?.cards[0]?.media ?? null
  const line = object.summary ?? ad?.headline ?? ad?.primaryText ?? object.rows[0]?.value
  return (
    <li className="min-w-0">
      <button
        aria-controls={open ? id : undefined}
        aria-expanded={open}
        className="hover:bg-muted/40 focus-visible:ring-ring/50 flex min-h-12 w-full min-w-0 cursor-pointer items-center gap-3 p-3 text-left outline-none focus-visible:ring-3 focus-visible:ring-inset"
        onClick={() => {
          setOpen(!open)
        }}
        type="button"
      >
        <ChevronRightIcon
          aria-hidden="true"
          className={cn("size-4 shrink-0 transition-transform", open && "rotate-90")}
        />
        {!open && thumbnail ? (
          <MediaFrame className="size-12 shrink-0 rounded-md" media={thumbnail} shape="square" />
        ) : null}
        <span className="grid min-w-0 flex-1 gap-0.5 text-sm">
          <span className="font-semibold wrap-anywhere">{settings.name ?? "Unnamed"}</span>
          {!open && line ? <span className="text-muted-foreground truncate">{line}</span> : null}
        </span>
        {status ? (
          <Badge variant={status === "ACTIVE" ? "success" : "outline"}>
            {titleCaseToken(status.toLowerCase(), status)}
          </Badge>
        ) : null}
      </button>
      {open ? (
        <div className="grid min-w-0 gap-4 px-3 pt-1 pb-4 text-sm sm:pl-10" id={id}>
          <ObjectBody managerUrl={managerUrl} object={object} />
        </div>
      ) : null}
    </li>
  )
}

function ObjectBody({
  managerUrl,
  object: { ad, cannotEdit, interests, otherSettings, previewUrl, rows, summary },
}: {
  managerUrl: string | null
  object: ObjectDetails
}) {
  const facts = (
    <>
      {cannotEdit ? <p>{cannotEdit}</p> : null}
      <dl className="grid min-w-0 gap-2.5">
        {interests ? (
          <Fact label="Interests">
            <Interests groups={interests} />
          </Fact>
        ) : null}
        {rows.map(({ href, label, value }) => (
          <Fact key={label} label={label}>
            {href ? <MetaAdsLink href={href}>{value}</MetaAdsLink> : value}
          </Fact>
        ))}
      </dl>
      {otherSettings.length > 0 ? (
        <p className="text-muted-foreground">
          More settings to see in Ads Manager: {otherSettings.join(", ")}.
        </p>
      ) : null}
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {previewUrl ? <MetaAdsLink href={previewUrl}>{"See Meta's Preview"}</MetaAdsLink> : null}
        {managerUrl ? <MetaAdsLink href={managerUrl}>Open in Ads Manager</MetaAdsLink> : null}
      </div>
    </>
  )
  if (!ad?.media)
    return (
      <>
        {summary ? <p className="text-pretty wrap-anywhere">{summary}</p> : null}
        {ad ? <AdWords ad={ad} /> : null}
        {ad && ad.cards.length > 0 ? <Cards cards={ad.cards} /> : null}
        {facts}
      </>
    )
  return (
    <div className="grid min-w-0 items-start gap-4 sm:grid-cols-[15rem_minmax(0,1fr)] sm:gap-6">
      <AdMedia ad={ad} />
      <div className="grid min-w-0 gap-4">
        <AdWords ad={ad} />
        {facts}
      </div>
    </div>
  )
}

function AdMedia({ ad }: { ad: AdDetails }) {
  if (!ad.verticalMedia)
    return <MediaFrame className="rounded-lg" media={ad.media} shape="natural" />
  return (
    <div className="grid grid-cols-2 items-start gap-2">
      {(
        [
          ["Main", ad.media],
          ["Stories and Reels", ad.verticalMedia],
        ] as const
      ).map(([label, media]) => (
        <figure key={label} className="grid min-w-0 gap-1">
          <MediaFrame className="rounded-lg" media={media} shape="natural" />
          <figcaption className="text-muted-foreground text-xs">{label}</figcaption>
        </figure>
      ))}
    </div>
  )
}

function AdWords({ ad: { button, description, headline, primaryText } }: { ad: AdDetails }) {
  return (
    <>
      {primaryText ? (
        <p className="leading-relaxed text-pretty wrap-anywhere whitespace-pre-line">
          {primaryText}
        </p>
      ) : null}
      {headline || description || button ? (
        <div className="bg-muted/50 flex min-w-0 items-center justify-between gap-3 rounded-lg px-3 py-2.5">
          <div className="min-w-0 wrap-anywhere">
            {headline ? <p className="font-semibold">{headline}</p> : null}
            {description ? <p className="text-muted-foreground">{description}</p> : null}
          </div>
          {button ? (
            <span className="bg-background shrink-0 rounded-md border px-3 py-1.5 text-xs font-semibold">
              {button}
            </span>
          ) : null}
        </div>
      ) : null}
    </>
  )
}

function Cards({ cards }: { cards: AdDetails["cards"] }) {
  return (
    <ol className="grid min-w-0 grid-cols-2 gap-3 sm:grid-cols-4">
      {cards.map((card) => (
        <li key={card.position} className="grid min-w-0 content-start gap-2">
          <MediaFrame className="rounded-lg" media={card.media} shape="square" />
          <div className="grid min-w-0 gap-0.5 wrap-anywhere">
            <p className="font-semibold">{card.headline ?? "No headline"}</p>
            {card.description ? <p className="text-muted-foreground">{card.description}</p> : null}
            {card.link ? <p className="text-muted-foreground text-xs">{card.link}</p> : null}
          </div>
        </li>
      ))}
    </ol>
  )
}

function Fact({ children, label }: { children: React.ReactNode; label: string }) {
  return (
    <div className="grid min-w-0 items-baseline gap-x-3 gap-y-0.5 sm:grid-cols-[9rem_minmax(0,1fr)]">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 wrap-anywhere">{children}</dd>
    </div>
  )
}

/** Tags where one of each group must match, so "or" joins a group and "and also" joins groups. */
function Interests({ groups }: { groups: string[][] }) {
  if (groups.length === 0) return "None"
  return (
    <span className="flex flex-wrap items-center gap-1.5">
      {groups.map((group, groupIndex) => (
        <Fragment key={group.join("\n")}>
          {groupIndex > 0 ? <span className="text-muted-foreground">and also</span> : null}
          {group.map((name, index) => (
            <Fragment key={name}>
              {index > 0 ? <span className="text-muted-foreground">or</span> : null}
              <Badge
                className="h-auto max-w-full shrink text-sm font-normal whitespace-normal"
                variant="secondary"
              >
                {name}
              </Badge>
            </Fragment>
          ))}
        </Fragment>
      ))}
    </span>
  )
}
