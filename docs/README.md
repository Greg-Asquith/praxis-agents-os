# Documentation index

Start with the reference for the area you are changing. Implementation guides
describe maintained behaviour and constraints; architecture notes explain the
design decisions behind them. Read the relevant app's AGENTS.md first.

## Development and operations

Use these references for repository setup and maintenance:

- [Project overview](implementation/project-overview.md): processes and implemented domains.
- [Local development](implementation/local-development.md): services, tests, and live evaluations.
- [Agent instructions](guides/agent-instructions.md): instruction discovery and documentation maintenance.
- [GCP deployment](../deploy/gcp/README.md): bootstrap, deployment, and environment configuration.

## Implementation references

Use these references before changing the corresponding behaviour:

| Area | Reference | Related design |
| --- | --- | --- |
| Database roles, tenancy, and migrations | [Database](implementation/database.md) | [Threat model](architecture/threat-model.md) |
| Authentication, encryption, and audit | [Security](implementation/security.md) | [Governance](architecture/governance.md) |
| Runs, schedules, context, and recovery | [Agent runs](implementation/agent-runs.md) | [Runtime](architecture/agent-runtime.md), [streaming](architecture/agent-turn-streaming.md) |
| Registration, tool results, and approvals | [Tool dispatch](implementation/tool-dispatch.md) | Governance |
| Nested execution and transcript replay | [Code Mode](implementation/code-mode.md) | [Code Mode design](architecture/code-mode.md) |
| Third-party connections and tools | [Integrations and provider references](implementation/integrations/README.md) | [Provider packaging](architecture/integration-packaging.md) |
| Deployment-specific tools, routes, and pages | [Backend custom code](../apps/api/custom/README.md), [web custom code](../apps/web/src/custom/README.md) | [Custom code](architecture/custom-code.md) |
| Model routing, provider clients, and model lifecycle | [Model providers](implementation/model-providers.md) | Runtime |
| Native search, code, classification, and images | [Native tools](implementation/native-tools.md) | Governance |
| Web fetch, page questions, and saving fetched pages | [Web tools](implementation/web-tools.md) | [Threat model](architecture/threat-model.md) |
| Worker admission, leases, and shutdown | [Workers](implementation/workers.md) | Runtime |
| Usage recording and cost estimates | [AI usage](implementation/ai-usage.md) | Governance |
| Storage, uploads, and file references | [Storage and files](implementation/storage-and-files.md) | [Agent context](architecture/agent-context.md) |
| Home widgets: the type, tools, design kit, frame, and Home layout | [Home widgets](implementation/home-widgets.md) | [Threat model](architecture/threat-model.md) |
| Artifacts that show live data: settings, the page check, serving, the data route, and reads through a run | [Artifacts that show live data](implementation/artifacts.md) | [Artifacts that use tools](architecture/artifacts-that-use-tools.md) |
| Office document worker and tools | [Document tools](implementation/document-tools.md) | [Threat model](architecture/threat-model.md) |
| Conversation datasets and the DuckDB worker | [Datasets](implementation/datasets.md) | [Code Mode design](architecture/code-mode.md), [threat model](architecture/threat-model.md) |
| Media renderer and video operations | [Video tools](implementation/video-tools.md) | [Threat model](architecture/threat-model.md) |
| Data science service and forecasting | [Data science service](implementation/data-science-service.md) | [Threat model](architecture/threat-model.md) |
| Compute service for documents and datasets | [Compute service](implementation/compute-service.md) | [Threat model](architecture/threat-model.md) |
| Knowledge Base imports and source refresh | [Knowledge sources](implementation/knowledge-sources.md) | Agent context |
| Brand Kits and the master kit | [Brand Kits](implementation/brand-kits.md) | Agent context |
| Mail merge (bulk send) records, templates, sending budgets, skill, and evals | [Mail merge](implementation/mail-merge.md) | Governance |

## Operator guides and other design notes

These documents cover product use and additional architectural decisions.
Check each architecture note's implementation status before treating a design
as available product behaviour:

- [Share a chat with your workspace](guides/share-chats.md)
- [Skills, files, knowledge, and memories](guides/skills-files-knowledge-memories.md)
- [Microsoft Entra app registration](guides/microsoft-entra-app-registration.md)
- [Inbound integration events](architecture/integration-events.md)
- [Internal applications](architecture/internal-applications.md)
- [Account reads without a run](architecture/account-reads-without-a-run.md)
- [Artifacts that use tools](architecture/artifacts-that-use-tools.md) (reads and reads through a run implemented, the rest pending)
