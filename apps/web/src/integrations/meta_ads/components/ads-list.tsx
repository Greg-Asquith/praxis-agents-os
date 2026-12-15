// apps/web/src/integrations/meta_ads/components/ads-list.tsx

import { SearchIcon } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { PaginationControls, paginateItems } from "@/components/ui/pagination-controls"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { EditButton } from "@/integrations/ads/components/edit-button"
import { CheckMark } from "@/integrations/meta_ads/components/field-notes"
import { MediaFrame } from "@/integrations/meta_ads/components/media-frame"
import {
  adSetName,
  FORMAT_LABELS,
  type CreateAdsArgs,
} from "@/integrations/meta_ads/lib/create-ads-args"
import type { AdRow } from "@/integrations/meta_ads/lib/create-ads-checks"
import { pluralize } from "@/lib/format"

const PAGE_SIZE = 10
// Filters only earn their space once there are more ads than fit on a glance.
const FILTER_THRESHOLD = 6
const ALL_AD_SETS = "all"

// A null ad set shows the ads in every ad set.
export type AdsFilter = { adSet: string | null; flaggedOnly: boolean }

/** Every ad in the request as a table; choosing one opens its editor. */
export function AdsList({
  args,
  filter,
  onFilter,
  rows,
  onSelect,
}: {
  args: CreateAdsArgs
  // Set by a card that filters from elsewhere, such as a launch's ad set table.
  filter?: AdsFilter
  onFilter?: (filter: AdsFilter) => void
  rows: AdRow[]
  onSelect: (index: number) => void
}) {
  const [offset, setOffset] = useState(0)
  const [search, setSearch] = useState("")
  const [ownFilter, setOwnFilter] = useState<AdsFilter>({ adSet: null, flaggedOnly: false })
  const current = filter ?? ownFilter
  const adSetFilter = current.adSet ?? ALL_AD_SETS
  const flagged = rows.filter((row) => row.check !== "ready").length
  // The toggle leaves with the last flagged ad, so the filter can't outlive it.
  const flaggedOnly = current.flaggedOnly && flagged > 0
  const changeFilter = (next: AdsFilter) => {
    if (onFilter) onFilter(next)
    else setOwnFilter(next)
    setOffset(0)
  }
  const term = search.trim().toLocaleLowerCase()
  const visible = rows.filter(
    ({ ad, check }) =>
      (!flaggedOnly || check !== "ready") &&
      (adSetFilter === ALL_AD_SETS || ad.adSetIds.includes(adSetFilter)) &&
      (!term ||
        [ad.name, ad.headline, ad.primaryText].some((text) =>
          text?.toLocaleLowerCase().includes(term)
        ))
  )
  const page = paginateItems(visible, offset, PAGE_SIZE)
  const usedAdSets = [...args.adSets.values()].filter((adSet) =>
    rows.some((row) => row.ad.adSetIds.includes(adSet.id))
  )
  return (
    <section aria-label="Ads to create" className="@container grid min-w-0 gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium">
          {String(rows.length)} {pluralize(rows.length, "Ad")}
        </p>
        {rows.length > FILTER_THRESHOLD ? (
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <SearchIcon
                aria-hidden="true"
                className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2"
              />
              <Input
                aria-label="Search ads"
                className="w-44 pl-8"
                onChange={(event) => {
                  setSearch(event.currentTarget.value)
                  setOffset(0)
                }}
                placeholder="Search ads"
                type="search"
                value={search}
              />
            </div>
            {usedAdSets.length > 1 ? (
              <Select<string>
                onValueChange={(value) => {
                  changeFilter({
                    ...current,
                    adSet: value && value !== ALL_AD_SETS ? value : null,
                  })
                }}
                value={adSetFilter}
              >
                <SelectTrigger aria-label="Show ads in" className="w-40">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent align="end">
                  <SelectGroup>
                    <SelectItem label="All Ad Sets" value={ALL_AD_SETS}>
                      All Ad Sets
                    </SelectItem>
                    {usedAdSets.map((adSet) => (
                      <SelectItem key={adSet.id} label={adSet.name} value={adSet.id}>
                        {adSet.name}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            ) : null}
            {flagged > 0 ? (
              <Button
                aria-pressed={flaggedOnly}
                onClick={() => {
                  changeFilter({ ...current, flaggedOnly: !flaggedOnly })
                }}
                type="button"
                variant={flaggedOnly ? "secondary" : "outline"}
              >
                Needs Attention ({String(flagged)})
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
      <div className="overflow-hidden rounded-lg border">
        <Table className="table-fixed">
          <TableHeader>
            <TableRow>
              <TableHead>Ad</TableHead>
              <TableHead className="hidden w-[28%] @lg:table-cell">Headline</TableHead>
              <TableHead className="hidden w-[24%] @lg:table-cell">Check</TableHead>
              <TableHead className="w-24">
                <span className="sr-only">Edit</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {page.items.map((row) => {
              const { ad } = row
              const carousel = ad.format === "carousel"
              const name = ad.name || "Unnamed ad"
              return (
                <TableRow
                  key={ad.index}
                  className="cursor-pointer"
                  onClick={() => {
                    onSelect(ad.index)
                  }}
                >
                  <TableCell className="whitespace-normal">
                    <div className="flex min-w-0 items-center gap-3">
                      <MediaFrame
                        className="size-10 shrink-0 rounded-md"
                        media={ad.media ?? ad.cards[0]?.media ?? ad.post?.picture ?? null}
                        shape="square"
                      />
                      <div className="grid min-w-0 gap-0.5">
                        <p className="line-clamp-2 font-medium wrap-anywhere">{name}</p>
                        <p className="text-muted-foreground truncate">
                          {[
                            FORMAT_LABELS[ad.format],
                            carousel ? `${String(ad.cards.length)} cards` : null,
                            usedAdSets.length > 1
                              ? ad.adSetIds.map((id) => adSetName(args, id)).join(", ")
                              : null,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </p>
                        <div className="@lg:hidden">
                          <CheckMark check={row.check} checks={row.checks} />
                        </div>
                      </div>
                    </div>
                  </TableCell>
                  <TableCell className="hidden whitespace-normal @lg:table-cell">
                    <p className="line-clamp-2 wrap-anywhere">
                      {carousel
                        ? `${String(ad.cards.length)} headlines`
                        : ad.post
                          ? "From the post"
                          : ad.headline?.trim()
                            ? ad.headline
                            : "No headline"}
                    </p>
                  </TableCell>
                  <TableCell className="hidden whitespace-normal @lg:table-cell">
                    <CheckMark check={row.check} checks={row.checks} />
                  </TableCell>
                  <TableCell className="text-right">
                    <EditButton
                      name={name}
                      onClick={() => {
                        onSelect(ad.index)
                      }}
                    />
                  </TableCell>
                </TableRow>
              )
            })}
            {page.items.length === 0 ? (
              <TableRow>
                <TableCell className="text-muted-foreground text-center" colSpan={4}>
                  No ads match these filters.
                </TableCell>
              </TableRow>
            ) : null}
          </TableBody>
        </Table>
      </div>
      {visible.length > PAGE_SIZE ? (
        <PaginationControls
          ariaLabel="Ads pages"
          limit={PAGE_SIZE}
          offset={page.offset}
          onPageChange={setOffset}
          total={visible.length}
        />
      ) : null}
    </section>
  )
}
