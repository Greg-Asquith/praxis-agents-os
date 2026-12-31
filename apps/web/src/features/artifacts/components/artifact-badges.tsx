// apps/web/src/features/artifacts/components/artifact-badges.tsx

import { Badge } from "@/components/ui/badge"
import { publicationLabel, type ArtifactBadgeSource } from "@/features/artifacts/format"

export function ArtifactBadges({ artifact }: { artifact: ArtifactBadgeSource }) {
  // Only a workspace Artifact shows live data, so the two kinds of badge never meet.
  if (artifact.is_live) return <LiveBadge />
  if (artifact.scope !== "platform") return null
  const publication = publicationLabel(artifact)
  return (
    <>
      <Badge variant="secondary">Shared</Badge>
      {publication ? <Badge variant="outline">{publication}</Badge> : null}
    </>
  )
}

export function LiveBadge() {
  return (
    <Badge title="Stays up to date while it is open in the app" variant="success">
      Live
    </Badge>
  )
}
