// apps/web/src/integrations/meta_ads/components/access-problem.tsx

import { appConfig } from "@/integrations/contract"
import { Button } from "@/components/ui/button"
import { ChangeBanner } from "@/integrations/ads/components/change-banner"
import type { AccessProblem } from "@/integrations/meta_ads/lib/access-problem"

/** Explains what Praxis couldn't check and who can fix it, and checks again without approving. */
export function AccessCheck({
  disabled,
  onCheck,
  problem,
}: {
  disabled: boolean
  onCheck?: (() => void) | undefined
  // Null when only a changed Page needs checking.
  problem: AccessProblem | null
}) {
  const check = (
    <Button disabled={disabled || !onCheck} onClick={onCheck} type="button" variant="outline">
      Check Access Again
    </Button>
  )
  if (!problem) {
    return (
      <ChangeBanner
        aside={check}
        detail={`${appConfig.shortName} checks the new Page can be used with this ad account before you approve.`}
        title="Check the New Page"
      />
    )
  }
  return (
    <div className="grid min-w-0 gap-2">
      <ChangeBanner
        aside={check}
        detail={
          <div className="grid gap-1">
            <p>{problem.message} Your draft is saved.</p>
            {problem.fixer ? <p>Who can fix this: {problem.fixer}.</p> : null}
          </div>
        }
        title={problem.confirmed ? "Access Needed Before Building" : "Couldn't Verify Access"}
      />
      {problem.details.length > 0 ? (
        <details className="text-muted-foreground text-xs">
          <summary className="cursor-pointer select-none">Show Details</summary>
          <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
            {problem.details.map((item) => (
              <div key={item.label} className="contents">
                <dt>{item.label}</dt>
                <dd className="min-w-0 break-all">{item.value}</dd>
              </div>
            ))}
          </dl>
        </details>
      ) : null}
    </div>
  )
}
