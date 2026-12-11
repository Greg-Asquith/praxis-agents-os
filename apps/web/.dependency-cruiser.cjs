// apps/web/.dependency-cruiser.cjs

/** @type {import("dependency-cruiser").IConfiguration} */
module.exports = {
  forbidden: [
    {
      name: "google-ads-presenters-compose-components",
      severity: "error",
      comment: "Google Ads presenters compose shared approval and outcome components.",
      from: { path: "^src/integrations/google_ads/presenters/" },
      to: { path: "^src/components/ui/(stat|badge)(/|\\.)" },
    },
    {
      name: "google-ads-write-presenters-use-outcome-table",
      severity: "error",
      comment: "Only read report presenters use the generic table directly.",
      from: {
        path: "^src/integrations/google_ads/presenters/",
        pathNot: "^src/integrations/google_ads/presenters/report(-fields)?\\.tsx$",
      },
      to: { path: "^src/components/ui/data-table(/|\\.)" },
    },
    {
      name: "no-circular",
      severity: "error",
      comment: "Circular dependencies make app behavior harder to reason about.",
      from: {},
      to: { circular: true },
    },
    {
      name: "ui-components-stay-generic",
      severity: "error",
      comment: "Shared UI primitives must not depend on app, route, feature, or config code.",
      from: { path: "^src/components/ui/" },
      to: { path: "^src/(app|routes|features|config)/" },
    },
    {
      name: "api-client-stays-framework-light",
      severity: "error",
      comment: "API helpers should stay usable outside React components and routes.",
      from: { path: "^src/lib/api/" },
      to: { path: "^src/(app|routes|features|components)/" },
    },
    {
      name: "config-has-no-runtime-app-dependencies",
      severity: "error",
      comment: "Configuration should be plain data and environment parsing.",
      from: { path: "^src/config/" },
      to: { path: "^src/(app|routes|features|components)/" },
    },
    {
      name: "features-do-not-import-route-shell",
      severity: "error",
      comment:
        "Feature modules should expose behavior upward instead of reaching into route shells.",
      from: { path: "^src/features/" },
      to: { path: "^src/(app|routes)/" },
    },
    {
      name: "routes-do-not-import-app-bootstrap",
      severity: "error",
      comment: "Route modules should not depend on app bootstrapping internals.",
      from: { path: "^src/routes/" },
      to: { path: "^src/app/" },
    },
    {
      name: "integration-modules-use-published-seams",
      severity: "error",
      comment: "Integration UI modules use only published shared components and helpers.",
      from: { path: "^src/integrations/(?!contract\\.ts$)" },
      to: {
        path: "^src/",
        pathNot: "^src/(components/(ui|tool-ui|markdown|editor)/|lib/|integrations/)",
      },
    },
    {
      name: "tool-ui-kits-stay-generic",
      severity: "error",
      comment: "Shared tool UI kits depend only on shared UI primitives, helpers, and each other.",
      from: { path: "^src/components/tool-ui/" },
      to: {
        path: "^src/",
        pathNot: "^src/(components/(ui|tool-ui|editor)/|lib/)",
      },
    },
    {
      name: "editors-stay-generic",
      severity: "error",
      comment: "The shared editors depend only on shared UI primitives and helpers.",
      from: { path: "^src/components/editor/" },
      to: {
        path: "^src/",
        pathNot: "^src/(components/(ui|editor)/|lib/)",
      },
    },
    {
      name: "frames-stay-standalone",
      severity: "error",
      comment:
        "Email frame scripts are separate bundles in opaque origins; they share only helpers with the app.",
      from: { path: "^src/frames/" },
      to: { path: "^src/", pathNot: "^src/(frames|lib)/" },
    },
    {
      name: "app-does-not-import-frames",
      severity: "error",
      comment: "The app talks to the email frames by message, never by importing their code.",
      from: { path: "^src/", pathNot: "^src/frames/" },
      to: { path: "^src/frames/" },
    },
    {
      name: "integration-modules-enter-through-registry",
      severity: "error",
      comment: "Application code reaches provider UI only through its public registry or contract.",
      from: { path: "^src/(components|features|routes|app|custom)/" },
      to: {
        path: "^src/integrations/",
        pathNot: "^src/integrations/(registry|contract)\\.ts$",
      },
    },
    {
      name: "integration-providers-do-not-import-siblings",
      severity: "error",
      comment:
        "A provider UI package must not depend on another provider package. Ad providers share the ads card kit, which depends on no provider.",
      from: { path: "^src/integrations/([^/]+)/" },
      to: { path: "^src/integrations/(?!$1(?:/|$)|ads/)[^/]+/" },
    },
    {
      name: "ads-kit-stays-provider-neutral",
      severity: "error",
      comment: "The shared ads card kit must not depend on any provider package.",
      from: { path: "^src/integrations/ads/" },
      to: { path: "^src/integrations/(?!ads/)[^/]+/" },
    },
    {
      name: "integration-providers-do-not-import-registry",
      severity: "error",
      comment: "Provider UI packages depend on the contract, never the shared loader registry.",
      from: { path: "^src/integrations/[^/]+/" },
      to: { path: "^src/integrations/registry\\.ts$" },
    },
    {
      name: "custom-code-enters-through-named-seams",
      severity: "error",
      comment:
        "Core reaches deployment code in src/custom only from these four files. Never add to this list to make a core feature depend on custom code.",
      from: {
        path: "^src/",
        pathNot: [
          "^src/custom/",
          "^src/app/router\\.tsx$",
          "^src/routes/tools\\.tsx$",
          "^src/components/shell/primary-navigation\\.tsx$",
          "^src/features/conversations/components/tool-rows/tool-call-row-registry\\.tsx$",
        ],
      },
      to: { path: "^src/custom/" },
    },
    {
      name: "custom-code-exposes-only-its-index",
      severity: "error",
      comment: "Core imports the custom module's index file, never a file below it.",
      from: { path: "^src/", pathNot: "^src/custom/" },
      to: { path: "^src/custom/", pathNot: "^src/custom/index\\.ts$" },
    },
    {
      name: "custom-code-does-not-import-app-bootstrap",
      severity: "error",
      comment:
        "Deployment code receives its parent routes from the router instead of importing it.",
      from: { path: "^src/custom/" },
      to: { path: "^src/app/" },
    },
  ],
  options: {
    doNotFollow: {
      path: "node_modules",
    },
    enhancedResolveOptions: {
      conditionNames: ["import", "types", "browser", "default"],
      exportsFields: ["exports"],
      extensions: [".ts", ".tsx", ".js", ".jsx", ".json"],
    },
    tsConfig: {
      fileName: "tsconfig.app.json",
    },
  },
}
