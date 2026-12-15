// apps/web/src/integrations/meta_ads/components/ad-preview-panel.tsx

import { ImageUpIcon, PlusIcon, XIcon } from "lucide-react"
import type { ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { AdPreview } from "@/integrations/meta_ads/components/ad-preview"
import { CheckMessages } from "@/integrations/meta_ads/components/field-notes"
import { MediaPicker } from "@/integrations/meta_ads/components/media-picker"
import type { CreateAdsArgs } from "@/integrations/meta_ads/lib/create-ads-args"
import {
  adPreviewProps,
  checksFor,
  type AdRow,
} from "@/integrations/meta_ads/lib/create-ads-checks"
import { setAdMedia, type EditedAds } from "@/integrations/meta_ads/lib/create-ads-edits"

/** The ad as it looks in each place, with the picture or video for that place under it. */
export function AdPreviewPanel({
  args,
  disabled,
  live,
  onEdit,
  row,
}: {
  args: CreateAdsArgs
  disabled: boolean
  // The ad as it runs now, for an edit to an ad that already exists.
  live?: ReactNode
  onEdit: (ads: EditedAds) => void
  row: AdRow
}) {
  const { ad } = row
  const props = adPreviewProps(args, row)
  const kind = ad.format === "video" ? "video" : "image"
  const noun = kind === "video" ? "Video" : "Image"
  const accept = [kind] as const
  // A carousel's media is chosen on its cards.
  const carousel = ad.format === "carousel"
  return (
    <div className="grid min-w-0 content-start gap-2">
      <Tabs className="gap-3" defaultValue="feed">
        <TabsList className="w-full justify-start border-b">
          <TabsTrigger className="flex-none" value="feed">
            Feed
          </TabsTrigger>
          <TabsTrigger className="flex-none" value="stories">
            Stories and Reels
          </TabsTrigger>
          {live ? (
            <TabsTrigger className="flex-none" value="live">
              Live Now
            </TabsTrigger>
          ) : null}
        </TabsList>
        <TabsContent className="grid content-start gap-3" value="feed">
          <AdPreview {...props} placement="feed" />
          {carousel ? null : (
            <div>
              <MediaPicker
                accept={accept}
                description="Shown in Feed, and in Stories and Reels unless the ad has a vertical version."
                disabled={disabled}
                onChoose={(value) => {
                  onEdit(setAdMedia(args, ad.index, "media", value))
                }}
                title={`Change the ${noun}`}
              >
                <ImageUpIcon />
                Change {noun}
              </MediaPicker>
            </div>
          )}
        </TabsContent>
        <TabsContent className="grid content-start gap-3" value="stories">
          <AdPreview {...props} placement="stories" />
          {carousel ? null : (
            <>
              {ad.verticalMedia ? null : (
                <p className="text-muted-foreground text-sm">
                  There&apos;s no vertical version, so Meta fits the main {kind} in.
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                <MediaPicker
                  accept={accept}
                  description={`A 9:16 ${kind} for Stories and Reels, so Meta doesn't crop the main one.`}
                  disabled={disabled}
                  onChoose={(value) => {
                    onEdit(setAdMedia(args, ad.index, "vertical_media", value))
                  }}
                  title={`${ad.verticalMedia ? "Change the" : "Add a"} Vertical ${noun}`}
                >
                  {ad.verticalMedia ? <ImageUpIcon /> : <PlusIcon />}
                  {ad.verticalMedia ? "Change" : "Add"} Vertical {noun}
                </MediaPicker>
                {ad.verticalMedia ? (
                  <Button
                    disabled={disabled}
                    onClick={() => {
                      onEdit(setAdMedia(args, ad.index, "vertical_media", null))
                    }}
                    type="button"
                    variant="ghost"
                  >
                    <XIcon />
                    Remove
                  </Button>
                ) : null}
              </div>
            </>
          )}
        </TabsContent>
        {live ? <TabsContent value="live">{live}</TabsContent> : null}
      </Tabs>
      {carousel ? null : <CheckMessages checks={checksFor(row, "media")} />}
    </div>
  )
}
