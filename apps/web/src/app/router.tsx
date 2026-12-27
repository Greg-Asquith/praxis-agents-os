// apps/web/src/app/router.tsx

import { validateKnowledgeSearch } from "@/features/knowledge/search"
import type { QueryClient } from "@tanstack/react-query"
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  lazyRouteComponent,
  notFound,
  Outlet,
  redirect,
} from "@tanstack/react-router"

import { customAppRoutes, customPublicRoutes } from "@/custom"
import { agentQueryOptions } from "@/features/agents/api/get-agent"
import { agentsQueryOptions } from "@/features/agents/api/list-agents"
import {
  validateArtifactDetailSearch,
  validateArtifactsSearch,
  validateArtifactViewSearch,
} from "@/features/artifacts/search"
import { getOptionalCurrentUser } from "@/features/auth/api/get-current-user"
import { isOauthLinkState, validateOAuthCallbackSearch } from "@/features/auth/oauth-callback"
import { OAUTH_LOGIN_CALLBACK_PATH } from "@/features/auth/oauth-login-constants"
import { loadOAuthLinkCallback } from "@/features/auth/routes/oauth-link-callback-loader"
import { loadOAuthLoginCallback } from "@/features/auth/routes/oauth-login-callback-loader"
import { conversationQueryOptions } from "@/features/conversations/api/get-conversation"
import { loadIntegrationOAuthCallback } from "@/features/integrations/routes/oauth-callback-loader"
import { validateIntegrationsSearch } from "@/features/integrations/search"
import { contextGroupsQueryOptions } from "@/features/integrations/api/list-context-groups"
import { defaultContextQueryOptions } from "@/features/integrations/api/get-default-context"
import { integrationResourcesQueryOptions } from "@/features/integrations/api/list-integration-resources"
import { integrationConnectionsQueryOptions } from "@/features/integrations/api/list-connections"
import { integrationProvidersQueryOptions } from "@/features/integrations/api/list-providers"
import { validateFilesSearch } from "@/features/files/search"
import { validateWorkspaceSettingsSearch } from "@/features/workspaces/search"
import { modelCatalogQueryOptions } from "@/features/models/api/list-model-catalog"
import { memoriesQueryOptions } from "@/features/memories/api/list-memories"
import {
  DEFAULT_MEMORY_FILTERS,
  memoryListParams,
} from "@/features/memories/components/memory-filters"
import { validateNewConversationSearch } from "@/features/conversations/new-conversation-search"
import { scheduleQueryOptions } from "@/features/schedules/api/get-schedule"
import { workspacesQueryOptions } from "@/features/workspaces/api/list-workspaces"
import { loadAcceptInvitation } from "@/features/workspaces/routes/accept-invitation-loader"
import { ErrorRoute } from "@/routes/error-route"
import { NotFoundRoute } from "@/routes/not-found"
import { PendingRoute } from "@/routes/pending"
import { RoutePendingFallback } from "@/routes/route-pending"
import { safeRedirectPath, validateAuthRedirectSearch } from "@/lib/safe-redirect"
import { isRecord } from "@/lib/guards"
import { validatePagedSearch } from "@/lib/list-search"
import { setActiveUserId } from "@/lib/workspace"

type RouterContext = {
  queryClient: QueryClient
}

const rootRoute = createRootRouteWithContext<RouterContext>()({
  component: () => <Outlet />,
  errorComponent: ({ error }) => <ErrorRoute error={error} />,
  notFoundComponent: NotFoundRoute,
  pendingComponent: PendingRoute,
})

const authRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: "auth",
  beforeLoad: async ({ context, location }) => {
    const user = await getOptionalCurrentUser(context.queryClient)
    if (user) {
      const search = isRecord(location.search) ? location.search : {}
      throw redirect({ href: safeRedirectPath(search["redirect"]) ?? "/" })
    }
  },
  pendingComponent: PendingRoute,
  component: lazyRouteComponent(() => import("@/routes/auth-layout"), "AuthLayoutRoute"),
})

const loginRoute = createRoute({
  getParentRoute: () => authRoute,
  path: "/login",
  validateSearch: validateAuthRedirectSearch,
  component: lazyRouteComponent(() => import("@/features/auth/routes/login-route"), "LoginRoute"),
})

const registerRoute = createRoute({
  getParentRoute: () => authRoute,
  path: "/register",
  validateSearch: validateAuthRedirectSearch,
  component: lazyRouteComponent(
    () => import("@/features/auth/routes/register-route"),
    "RegisterRoute"
  ),
})

// Sign-in and account linking share one redirect URI, so this sits outside the signed-out gate.
const oauthCallbackLayoutRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: "oauth-callback",
  pendingComponent: PendingRoute,
  component: lazyRouteComponent(() => import("@/routes/auth-layout"), "AuthLayoutRoute"),
})

const oauthCallbackRoute = createRoute({
  getParentRoute: () => oauthCallbackLayoutRoute,
  path: OAUTH_LOGIN_CALLBACK_PATH,
  validateSearch: validateOAuthCallbackSearch,
  beforeLoad: async ({ context, search }) => {
    if (!isOauthLinkState(search.state) && (await getOptionalCurrentUser(context.queryClient))) {
      throw redirect({ href: "/" })
    }
  },
  loaderDeps: ({ search }) => search,
  loader: ({ context, deps }) =>
    isOauthLinkState(deps.state)
      ? loadOAuthLinkCallback({ queryClient: context.queryClient, search: deps })
      : loadOAuthLoginCallback({ queryClient: context.queryClient, search: deps }),
  staleTime: Infinity,
  component: lazyRouteComponent(
    () => import("@/features/auth/routes/oauth-callback-route"),
    "OAuthCallbackRoute"
  ),
})

const appRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: "app",
  beforeLoad: async ({ context, location }) => {
    const user = await getOptionalCurrentUser(context.queryClient)
    if (!user) {
      throw redirect({
        to: "/login",
        search: { redirect: `${location.pathname}${location.searchStr}` },
      })
    }

    setActiveUserId(user.id)
    await context.queryClient.query({ ...workspacesQueryOptions(), staleTime: "static" })
  },
  pendingComponent: PendingRoute,
  component: lazyRouteComponent(() => import("@/routes/app-layout"), "AppLayoutRoute"),
})

const homeRoute = createRoute({
  getParentRoute: () => conversationRuntimeRoute,
  path: "/",
  component: lazyRouteComponent(() => import("@/routes/home"), "HomeRoute"),
})

const contextRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/context",
  component: lazyRouteComponent(() => import("@/routes/context"), "ContextRoute"),
})

const toolsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/tools",
  component: lazyRouteComponent(() => import("@/routes/tools"), "ToolsRoute"),
})

const workspacesRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/workspaces",
  component: lazyRouteComponent(
    () => import("@/features/workspaces/routes/workspaces-route"),
    "WorkspacesRoute"
  ),
})

const acceptInvitationRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/invitations/accept",
  validateSearch: (search): { token?: string } =>
    typeof search["token"] === "string" ? { token: search["token"] } : {},
  loaderDeps: ({ search }) => search,
  loader: ({ context, deps }) =>
    loadAcceptInvitation({ queryClient: context.queryClient, token: deps.token }),
  staleTime: Infinity,
  component: lazyRouteComponent(
    () => import("@/features/workspaces/routes/accept-invitation-route"),
    "AcceptInvitationRoute"
  ),
})

const conversationsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/conversations",
  component: lazyRouteComponent(
    () => import("@/features/conversations/routes/conversations-route"),
    "ConversationsRoute"
  ),
})

const conversationRuntimeRoute = createRoute({
  getParentRoute: () => appRoute,
  id: "conversation-runtime",
  component: lazyRouteComponent(
    () => import("@/features/conversations/routes/conversation-runtime-route"),
    "ConversationRuntimeRoute"
  ),
})

const newConversationRoute = createRoute({
  getParentRoute: () => conversationRuntimeRoute,
  path: "/conversations/new",
  validateSearch: validateNewConversationSearch,
  pendingMs: Infinity,
  loader: async ({ context }) => {
    await Promise.all([
      context.queryClient.query({
        ...agentsQueryOptions({ includeInactive: false, limit: 100 }),
        staleTime: "static",
      }),
      context.queryClient.query({ ...modelCatalogQueryOptions(), staleTime: "static" }),
    ])
  },
  component: lazyRouteComponent(
    () => import("@/features/conversations/routes/new-conversation-route"),
    "NewConversationRoute"
  ),
})

const conversationRoute = createRoute({
  getParentRoute: () => conversationRuntimeRoute,
  path: "/conversations/$conversationId",
  pendingMs: Infinity,
  loader: async ({ context, params }) => {
    const conversation = await context.queryClient.query({
      ...conversationQueryOptions(params.conversationId),
      staleTime: "static",
    })
    if (!conversation || conversation.access === "viewer") return
    await Promise.all([
      context.queryClient.query({ ...modelCatalogQueryOptions(), staleTime: "static" }),
      ...(conversation.active_agent_id
        ? [
            context.queryClient.query({
              ...agentQueryOptions(conversation.active_agent_id),
              staleTime: "static",
            }),
          ]
        : []),
    ])
  },
  component: lazyRouteComponent(
    () => import("@/features/conversations/routes/conversation-route"),
    "ConversationRoute"
  ),
})

const sharedChatRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/shared-chats/$workspaceId/$conversationId",
  component: lazyRouteComponent(
    () => import("@/features/conversations/routes/shared-chat-route"),
    "SharedChatRoute"
  ),
})

const agentsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/agents",
  validateSearch: validatePagedSearch,
  component: lazyRouteComponent(
    () => import("@/features/agents/routes/agents-route"),
    "AgentsRoute"
  ),
})

const newAgentRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/agents/new",
  component: lazyRouteComponent(
    () => import("@/features/agents/routes/new-agent-route"),
    "NewAgentRoute"
  ),
})

const agentDetailRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/agents/$agentId",
  component: lazyRouteComponent(
    () => import("@/features/agents/routes/agent-detail-route"),
    "AgentDetailRoute"
  ),
})

const skillsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/skills",
  validateSearch: validatePagedSearch,
  component: lazyRouteComponent(
    () => import("@/features/skills/routes/skills-route"),
    "SkillsRoute"
  ),
})

const newSkillRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/skills/new",
  component: lazyRouteComponent(
    () => import("@/features/skills/routes/new-skill-route"),
    "NewSkillRoute"
  ),
})

const skillDetailRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/skills/$skillId",
  component: lazyRouteComponent(
    () => import("@/features/skills/routes/skill-detail-route"),
    "SkillDetailRoute"
  ),
})

const memoriesRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/memories",
  loader: async ({ context }) => {
    await Promise.all([
      context.queryClient.query({
        ...agentsQueryOptions({ includeInactive: true, limit: 100 }),
        staleTime: "static",
      }),
      context.queryClient.query({
        ...memoriesQueryOptions(memoryListParams(DEFAULT_MEMORY_FILTERS, 0)),
        staleTime: "static",
      }),
    ])
  },
  component: lazyRouteComponent(
    () => import("@/features/memories/routes/memories-route"),
    "MemoriesRoute"
  ),
})

const filesRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/files",
  validateSearch: validateFilesSearch,
  component: lazyRouteComponent(() => import("@/features/files/routes/files-route"), "FilesRoute"),
})

const artifactsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/artifacts",
  validateSearch: validateArtifactsSearch,
  component: lazyRouteComponent(
    () => import("@/features/artifacts/routes/artifacts-route"),
    "ArtifactsRoute"
  ),
})

const artifactDetailRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/artifacts/$artifactId",
  validateSearch: validateArtifactDetailSearch,
  component: lazyRouteComponent(
    () => import("@/features/artifacts/routes/artifact-detail-route"),
    "ArtifactDetailRoute"
  ),
})

const artifactViewRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/artifacts/$artifactId/view",
  validateSearch: validateArtifactViewSearch,
  component: lazyRouteComponent(
    () => import("@/features/artifacts/routes/artifact-view-route"),
    "ArtifactViewRoute"
  ),
})

const knowledgeRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/knowledge",
  validateSearch: validateKnowledgeSearch,
  component: lazyRouteComponent(
    () => import("@/features/knowledge/routes/knowledge-route"),
    "KnowledgeRoute"
  ),
})

const knowledgeDocumentRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/knowledge/$documentId",
  validateSearch: (search: Record<string, unknown>) => ({
    ...(search["platform"] === true ? { platform: true } : {}),
  }),
  component: lazyRouteComponent(
    () => import("@/features/knowledge/routes/document-detail-route"),
    "KnowledgeDocumentRoute"
  ),
})

const schedulesRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/schedules",
  validateSearch: validatePagedSearch,
  component: lazyRouteComponent(
    () => import("@/features/schedules/routes/schedules-route"),
    "SchedulesRoute"
  ),
})

const integrationsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/integrations",
  validateSearch: validateIntegrationsSearch,
  loader: async ({ context }) => {
    await Promise.all([
      context.queryClient.query({ ...integrationProvidersQueryOptions(), staleTime: "static" }),
      context.queryClient.query({ ...integrationConnectionsQueryOptions(), staleTime: "static" }),
    ])
  },
  component: lazyRouteComponent(
    () => import("@/features/integrations/routes/integrations-route"),
    "IntegrationsRoute"
  ),
})

const integrationContextGroupsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/integrations/context-groups",
  loader: async ({ context }) => {
    await Promise.all([
      context.queryClient.query({ ...contextGroupsQueryOptions(), staleTime: "static" }),
      context.queryClient.query({ ...integrationProvidersQueryOptions(), staleTime: "static" }),
      context.queryClient.query({ ...integrationResourcesQueryOptions(), staleTime: "static" }),
    ])
  },
  component: lazyRouteComponent(
    () => import("@/features/integrations/routes/context-groups-route"),
    "IntegrationContextGroupsRoute"
  ),
})

const integrationProviderRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/integrations/$providerKey",
  validateSearch: validateIntegrationsSearch,
  loader: async ({ context, params }) => {
    const [providers] = await Promise.all([
      context.queryClient.query({ ...integrationProvidersQueryOptions(), staleTime: "static" }),
      context.queryClient.query({ ...integrationConnectionsQueryOptions(), staleTime: "static" }),
    ])
    if (!providers.some((provider) => provider.provider_key === params.providerKey)) {
      throw notFound()
    }
  },
  component: lazyRouteComponent(
    () => import("@/features/integrations/routes/integration-provider-route"),
    "IntegrationProviderRoute"
  ),
})

const newScheduleRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/schedules/new",
  loader: async ({ context }) => {
    await Promise.all([
      context.queryClient.query({
        ...agentsQueryOptions({ includeInactive: false, limit: 100 }),
        staleTime: "static",
      }),
      context.queryClient.query({ ...contextGroupsQueryOptions(), staleTime: "static" }),
      context.queryClient.query({ ...integrationResourcesQueryOptions(), staleTime: "static" }),
      context.queryClient.query({ ...defaultContextQueryOptions(), staleTime: "static" }),
    ])
  },
  component: lazyRouteComponent(
    () => import("@/features/schedules/routes/new-schedule-route"),
    "NewScheduleRoute"
  ),
})

const scheduleDetailRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/schedules/$scheduleId",
  loader: async ({ context, params }) => {
    await Promise.all([
      context.queryClient.query({
        ...scheduleQueryOptions(params.scheduleId),
        staleTime: "static",
      }),
      context.queryClient.query({
        ...agentsQueryOptions({ includeInactive: true, limit: 100 }),
        staleTime: "static",
      }),
      context.queryClient.query({ ...contextGroupsQueryOptions(), staleTime: "static" }),
      context.queryClient.query({ ...integrationResourcesQueryOptions(), staleTime: "static" }),
    ])
  },
  component: lazyRouteComponent(
    () => import("@/features/schedules/routes/schedule-detail-route"),
    "ScheduleDetailRoute"
  ),
})

const workspaceSettingsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/workspace-settings",
  validateSearch: validateWorkspaceSettingsSearch,
  component: lazyRouteComponent(
    () => import("@/features/workspaces/routes/workspace-settings-route"),
    "WorkspaceSettingsRoute"
  ),
})

const profileRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/profile",
  component: lazyRouteComponent(
    () => import("@/features/auth/routes/profile-route"),
    "ProfileRoute"
  ),
})

const integrationOauthCallbackRoute = createRoute({
  getParentRoute: () => appRoute,
  path: "/integrations/oauth/callback",
  validateSearch: validateOAuthCallbackSearch,
  loaderDeps: ({ search }) => search,
  loader: ({ deps }) => loadIntegrationOAuthCallback(deps),
  staleTime: Infinity,
  component: lazyRouteComponent(
    () => import("@/features/integrations/routes/oauth-callback-route"),
    "IntegrationOAuthCallbackRoute"
  ),
})

const routeTree = rootRoute.addChildren([
  authRoute.addChildren([loginRoute, registerRoute]),
  oauthCallbackLayoutRoute.addChildren([oauthCallbackRoute]),
  ...customPublicRoutes(rootRoute),
  appRoute.addChildren([
    contextRoute,
    toolsRoute,
    ...customAppRoutes(appRoute),
    conversationsRoute,
    sharedChatRoute,
    conversationRuntimeRoute.addChildren([homeRoute, newConversationRoute, conversationRoute]),
    agentsRoute,
    newAgentRoute,
    agentDetailRoute,
    skillsRoute,
    newSkillRoute,
    skillDetailRoute,
    memoriesRoute,
    knowledgeRoute,
    knowledgeDocumentRoute,
    filesRoute,
    artifactsRoute,
    artifactDetailRoute,
    artifactViewRoute,
    schedulesRoute,
    integrationsRoute,
    integrationContextGroupsRoute,
    integrationProviderRoute,
    newScheduleRoute,
    scheduleDetailRoute,
    workspacesRoute,
    acceptInvitationRoute,
    workspaceSettingsRoute,
    profileRoute,
    integrationOauthCallbackRoute,
  ]),
])

export function createAppRouter(queryClient: QueryClient) {
  return createRouter({
    context: { queryClient },
    defaultPendingComponent: RoutePendingFallback,
    defaultPreload: "intent",
    routeTree,
  })
}
