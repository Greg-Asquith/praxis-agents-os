// apps/web/src/integrations/meta_ads/components/ad-editor.tsx

import { useId, type ReactNode } from "react"

import { fieldLabelClass } from "@/components/tool-ui/field-styles"
import { Checkbox } from "@/components/ui/checkbox"
import { Textarea } from "@/components/ui/textarea"
import { PostAdPreview } from "@/integrations/meta_ads/components/ad-preview"
import { AdPreviewPanel } from "@/integrations/meta_ads/components/ad-preview-panel"
import { CarouselCards } from "@/integrations/meta_ads/components/carousel-cards"
import { EditorField, LabelledInput } from "@/integrations/meta_ads/components/editor-fields"
import { CheckMessages, LengthCounter } from "@/integrations/meta_ads/components/field-notes"
import { LinkAndButton } from "@/integrations/meta_ads/components/link-and-button"
import { UrlTagsField } from "@/integrations/meta_ads/components/url-tags-field"
import {
  RECOMMENDED_LENGTHS,
  type CreateAdsArgs,
} from "@/integrations/meta_ads/lib/create-ads-args"
import {
  checksFor,
  hasError,
  type AdRow,
  type CheckField,
} from "@/integrations/meta_ads/lib/create-ads-checks"
import {
  blankToNull,
  editAd,
  followsShared,
  setFollowsShared,
  type EditableAdKey,
  type EditedAds,
  type SharedKey,
} from "@/integrations/meta_ads/lib/create-ads-edits"
import { titleCaseToken, urlDomain } from "@/lib/format"

type AdEditorProps = {
  args: CreateAdsArgs
  disabled: boolean
  // The ad as it runs now, shown as its own preview tab.
  live?: ReactNode
  onEdit: (ads: EditedAds) => void
  onEditSetting: (key: SharedKey, value: string | null) => void
  // Shows the ad's ad sets beside its name; a card that lists them itself leaves this out.
  renderAdSets?: (row: AdRow, id: string) => ReactNode
  row: AdRow
}

/** One ad: how it looks on the left, always showing, and its text and settings beside it. */
export function AdEditor({
  args,
  disabled,
  live,
  onEdit,
  onEditSetting,
  renderAdSets,
  row,
}: AdEditorProps) {
  const id = useId()
  const { ad } = row
  const { post } = ad
  const instagram = post?.source === "instagram"
  const many = args.ads.length > 1
  const own = !followsShared(ad)
  const sharing = args.ads.filter(followsShared).length
  const hint =
    !own && sharing > 1
      ? `shared by ${sharing === args.ads.length ? "all " : ""}${String(sharing)} ads`
      : undefined
  const name = (
    <LabelledInput
      checks={checksFor(row, "name")}
      disabled={disabled}
      hint="only in Ads Manager"
      id={`${id}-name`}
      label="Ad Name"
      onChange={(value) => {
        onEdit(editAd(args, ad.index, "name", value))
      }}
      value={ad.name}
    />
  )
  return (
    <div className="@container grid min-w-0 gap-5">
      <div className="grid min-w-0 gap-x-6 gap-y-5 @xl:grid-cols-[min(40%,19rem)_minmax(0,1fr)]">
        {post ? (
          <div className="min-w-0">
            <PostAdPreview
              callToAction={row.callToAction}
              domain={instagram ? urlDomain(row.link) : null}
              identityName={(instagram ? args.instagramName : null) ?? args.pageName}
              pageId={instagram ? null : args.pageId}
              post={post}
            />
          </div>
        ) : (
          <AdPreviewPanel args={args} disabled={disabled} live={live} onEdit={onEdit} row={row} />
        )}
        <div className="@container grid min-w-0 content-start gap-4">
          {post ? (
            <>
              <CheckMessages checks={checksFor(row, "post")} />
              <p className="text-foreground/80 text-sm">
                This post runs as it is, with its own text and media. To change them, ask the agent
                for a new ad instead.
              </p>
            </>
          ) : (
            <AdText args={args} disabled={disabled} id={id} onEdit={onEdit} row={row} />
          )}
          {post && !instagram ? null : (
            <LinkAndButton
              allowedButtons={row.allowedButtons}
              buttonChecks={checksFor(row, "call_to_action")}
              callToAction={row.callToAction}
              disabled={disabled}
              hint={hint}
              id={id}
              link={row.link}
              linkChecks={checksFor(row, "link")}
              onChange={onEditSetting}
            />
          )}
          {renderAdSets ? null : name}
        </div>
      </div>
      {renderAdSets ? (
        <div className="grid min-w-0 gap-4 @xl:grid-cols-2">
          {name}
          <EditorField id={`${id}-adset`} label="Ad Set">
            {renderAdSets(row, `${id}-adset`)}
          </EditorField>
        </div>
      ) : null}
      {many && !post ? (
        <div className="grid min-w-0 gap-3">
          <label
            className="flex w-fit cursor-pointer items-center gap-2 text-sm"
            htmlFor={`${id}-own`}
          >
            <Checkbox
              checked={own}
              disabled={disabled}
              id={`${id}-own`}
              onCheckedChange={(checked) => {
                onEdit(setFollowsShared(args, ad.index, !checked))
              }}
            />
            Use a different link, button and URL tags for this ad
          </label>
          {own ? (
            <UrlTagsField
              disabled={disabled}
              id={id}
              onChange={(value) => {
                onEditSetting("url_tags", value)
              }}
              row={row}
            />
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

/** The ad's own words: its text, then a headline and description or its carousel cards. */
function AdText({
  args,
  disabled,
  id,
  onEdit,
  row,
}: Pick<AdEditorProps, "args" | "disabled" | "onEdit" | "row"> & { id: string }) {
  const { ad } = row
  const carousel = ad.format === "carousel"
  const edit = (key: EditableAdKey, value: string | null) => {
    onEdit(editAd(args, ad.index, key, value))
  }
  // A check for a field this format doesn't show still needs to be seen.
  const hidden: readonly CheckField[] = carousel ? ["headline", "description"] : ["cards"]
  return (
    <>
      <CheckMessages checks={row.checks.filter((check) => hidden.includes(check.field))} />
      <EditorField
        checks={checksFor(row, "primary_text")}
        counter={
          <LengthCounter length={ad.primaryText.length} limit={RECOMMENDED_LENGTHS.primaryText} />
        }
        id={`${id}-primary`}
        label="Primary Text"
      >
        <Textarea
          aria-invalid={hasError(checksFor(row, "primary_text"))}
          className="min-h-32 text-sm"
          disabled={disabled}
          id={`${id}-primary`}
          onChange={(event) => {
            edit("primary_text", event.currentTarget.value)
          }}
          value={ad.primaryText}
        />
      </EditorField>
      {carousel ? (
        <CarouselCards
          args={args}
          checks={[...checksFor(row, "cards"), ...checksFor(row, "media")]}
          disabled={disabled}
          onEdit={onEdit}
          row={row}
        />
      ) : (
        <>
          <LabelledInput
            checks={checksFor(row, "headline")}
            counter={
              <LengthCounter
                length={ad.headline?.length ?? 0}
                limit={RECOMMENDED_LENGTHS.headline}
              />
            }
            disabled={disabled}
            id={`${id}-headline`}
            label="Headline"
            onChange={(value) => {
              edit("headline", value)
            }}
            value={ad.headline ?? ""}
          />
          <LabelledInput
            checks={checksFor(row, "description")}
            counter={
              <LengthCounter
                length={ad.description?.length ?? 0}
                limit={RECOMMENDED_LENGTHS.description}
              />
            }
            disabled={disabled}
            id={`${id}-description`}
            label="Description"
            onChange={(value) => {
              edit("description", blankToNull(value))
            }}
            placeholder="Optional"
            value={ad.description ?? ""}
          />
        </>
      )}
      {ad.disclaimer ? (
        <div className="grid gap-0.5 text-sm">
          <p className={fieldLabelClass}>{titleCaseToken(ad.disclaimer.type, "Disclaimer")}</p>
          <p className="wrap-anywhere whitespace-pre-line">{ad.disclaimer.text}</p>
          {ad.disclaimer.url ? (
            <p className="text-muted-foreground text-sm wrap-anywhere">{ad.disclaimer.url}</p>
          ) : null}
        </div>
      ) : null}
    </>
  )
}
