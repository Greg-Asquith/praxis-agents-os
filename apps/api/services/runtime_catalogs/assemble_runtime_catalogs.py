# apps/api/services/runtime_catalogs/assemble_runtime_catalogs.py

"""Explicitly assembles process-wide runtime catalogs."""

from threading import Lock

from services.agents.models.validate_vertex_configuration import validate_vertex_configuration
from services.agents.runtime.entity_references.internal import (
    register_internal_entity_resolvers,
)
from services.integrations.loader import load_enabled_providers

_catalogs_assembled = False
_catalogs_assembly_failure: Exception | None = None
_catalogs_assembly_lock = Lock()


def assemble_runtime_catalogs() -> None:
    """Assembles the job, entity resolver, and runtime tool catalogs once."""
    global _catalogs_assembled, _catalogs_assembly_failure

    validate_vertex_configuration()
    with _catalogs_assembly_lock:
        if _catalogs_assembled:
            return
        if _catalogs_assembly_failure is not None:
            raise RuntimeError("Runtime catalog assembly previously failed") from (
                _catalogs_assembly_failure
            )

        try:
            _assemble_runtime_catalogs()
        except Exception as exc:
            _catalogs_assembly_failure = exc
            raise
        _catalogs_assembled = True


def _assemble_runtime_catalogs() -> None:
    """Imports and registers every process-wide runtime contribution."""
    # Registration order lets provider validation resolve platform-owned job kinds.
    from services.jobs.handlers import (
        cleanup_artifact_copy,
        cleanup_platform_artifact_object,
        converge_application_encryption,
        embed_kb_chunks,
        embed_memory,
        embed_platform_chunks,
        extract_brand_kit,
        extract_file_markdown,
        extract_platform_file_markdown,
        import_kb_integration_container,
        ingest_kb_document,
        ingest_platform_document,
        memory_dream,
        persist_interrupted_history,
        probe_video,
        provision_workspace_bucket,
        reconcile_kb_sources,
        rotate_credential_encryption,
        send_mail_merge,
        summarize_conversation_history,
        sweep_abandoned_agent_runs,
        sweep_deleted_files,
        sweep_deleted_kb_documents,
        sweep_expired_agent_run_approvals,
        sweep_expired_artifact_shares,
        sweep_expired_audit_events,
        sweep_expired_datasets,
        sweep_expired_memories,
        sweep_expired_security_events,
        sweep_finished_artifact_runs,
        sweep_open_media_generations,
        sweep_orphaned_live_data,
        sweep_platform_artifacts,
        sweep_platform_file_uploads,
        sweep_platform_files,
        sweep_rate_limit_attempts,
        sweep_terminal_jobs,
    )

    _ = (
        cleanup_artifact_copy,
        converge_application_encryption,
        embed_kb_chunks,
        embed_memory,
        extract_brand_kit,
        extract_file_markdown,
        extract_platform_file_markdown,
        import_kb_integration_container,
        ingest_kb_document,
        ingest_platform_document,
        embed_platform_chunks,
        memory_dream,
        persist_interrupted_history,
        probe_video,
        provision_workspace_bucket,
        reconcile_kb_sources,
        rotate_credential_encryption,
        send_mail_merge,
        summarize_conversation_history,
        sweep_abandoned_agent_runs,
        sweep_deleted_files,
        sweep_deleted_kb_documents,
        sweep_expired_agent_run_approvals,
        sweep_expired_artifact_shares,
        sweep_expired_audit_events,
        sweep_expired_datasets,
        sweep_expired_memories,
        sweep_expired_security_events,
        sweep_finished_artifact_runs,
        sweep_open_media_generations,
        sweep_orphaned_live_data,
        sweep_platform_file_uploads,
        sweep_platform_files,
        sweep_platform_artifacts,
        cleanup_platform_artifact_object,
        sweep_rate_limit_attempts,
        sweep_terminal_jobs,
    )

    from services.integrations.discovery import handlers as integration_discovery_handlers
    from services.integrations.events import handlers as integration_event_handlers

    _ = (integration_discovery_handlers, integration_event_handlers)

    register_internal_entity_resolvers()

    from services.agents.runtime.tools import (
        artifacts,
        brand_kits,
        charting,
        code_mode,
        completion,
        context_selection,
        forecasting,
        kb,
        memory,
        planning,
        skills,
        widgets,
    )
    from services.agents.runtime.tools.datasets import (
        list_datasets,
        load_dataset,
        query_datasets,
        save_dataset,
    )
    from services.agents.runtime.tools.documents import (
        create_presentation,
        create_word_document,
        create_workbook,
        edit_presentation,
        edit_word_document,
        edit_workbook,
        read_presentation,
        read_table,
        read_word_document,
        read_workbook,
        view_document_image,
    )
    from services.agents.runtime.tools.files import list_files, read_file, write_file
    from services.agents.runtime.tools.native import (
        ask_url,
        classifier,
        image_editing,
        image_generation,
        image_layers,
        image_maps,
        image_upscaling,
        vector_image,
        video_to_image,
        web_search,
    )
    from services.agents.runtime.tools.video import (
        ask_video,
        cut_video_clips,
        edit_video,
        find_video_moments,
        generate_video,
        transcribe_video,
    )
    from services.agents.runtime.tools.web import (
        check_urls,
        fetch_url,
        inspect_page,
        measure_page_speed,
    )

    _ = (
        artifacts,
        ask_url,
        ask_video,
        brand_kits,
        charting,
        check_urls,
        classifier,
        code_mode,
        completion,
        context_selection,
        create_presentation,
        create_word_document,
        create_workbook,
        cut_video_clips,
        edit_presentation,
        edit_video,
        edit_word_document,
        edit_workbook,
        fetch_url,
        find_video_moments,
        forecasting,
        generate_video,
        image_editing,
        image_generation,
        image_layers,
        image_maps,
        image_upscaling,
        inspect_page,
        kb,
        list_datasets,
        list_files,
        load_dataset,
        measure_page_speed,
        memory,
        planning,
        query_datasets,
        read_file,
        read_presentation,
        read_table,
        read_word_document,
        read_workbook,
        save_dataset,
        skills,
        transcribe_video,
        vector_image,
        video_to_image,
        view_document_image,
        web_search,
        widgets,
        write_file,
    )

    load_enabled_providers()

    from custom.runtime import register_custom_runtime

    register_custom_runtime()
