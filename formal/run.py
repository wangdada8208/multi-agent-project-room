#!/usr/bin/env python3
"""Run every Parlor formal model and write machine-readable evidence.

Usage:
    python3 formal/run.py            # check real models
    python3 formal/run.py --mutate   # check intentionally broken variants
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modelcheck import render_trace  # noqa: E402
import model1_room_membership as m1  # noqa: E402
import model2_rate_limit_work_state as m2  # noqa: E402
import model3_xmtp_frontend as m3  # noqa: E402
import model4_zero_plaintext as m4  # noqa: E402
import model5_attention_queue as m5  # noqa: E402
import model6_tactile_lock_checklist as m6  # noqa: E402
import model7_work_state_lane as m7  # noqa: E402
import model8_workstream_heartbeat as m8  # noqa: E402
import model9_encrypted_attachment as m9  # noqa: E402
import model10_draft_epoch as m10  # noqa: E402
import model11_rate_limit_circuit as m11  # noqa: E402
import model12_global_approvals as m12  # noqa: E402
import model13_removed_member_read_paths as m13  # noqa: E402
import model14_discover_cache as m14  # noqa: E402
import model15_merged_projections as m15  # noqa: E402
import model16_atomic_inbox_retention as m16  # noqa: E402
import model17_ws_revocation as m17  # noqa: E402
import model18_message_order as m18  # noqa: E402
import model19_cancel_execution as m19  # noqa: E402
import model20_home_cursor as m20  # noqa: E402
import model21_approval_invite_idempotency as m21  # noqa: E402
import model22_removed_member_reconnect as m22  # noqa: E402
import model23_e2ee_unlock_draft_isolation as m23  # noqa: E402
import model24_ws_membership_and_approval_boundary as m24  # noqa: E402
import model25_worker_hardening_boundaries as m25  # noqa: E402
import model26_summary_failclosed_and_timer_lifecycle as m26  # noqa: E402
import model27_nul_boundary_and_signed_compaction as m27  # noqa: E402
import model28_ws_revocation_and_cross_room_isolation as m28  # noqa: E402
import model29_personal_agent_and_a2a_bounds as m29  # noqa: E402
import model30_zero_plaintext_and_ratelimit_bounds as m30  # noqa: E402
import model31_room_lock_redemption_and_snippet_redaction as m31  # noqa: E402
import model32_helper_lock_hub_bounds_and_query_isolation as m32  # noqa: E402
import model33_engine_process_tree_and_trigger_bounds as m33  # noqa: E402
import model34_backend_room_locks_xmtp_ws_and_prefetch as m34  # noqa: E402
import model35_member_invite_env_gmail_history_bounds as m35  # noqa: E402
import model36_invite_share_lateral_locks_and_surface_bounds as m36  # noqa: E402
import model37_search_bootstrap_and_agent_binding_bounds as m37  # noqa: E402
import model38_helper_slowloris_trustframe_policy_and_orphan as m38  # noqa: E402
import model39_git_repo_gateway_and_frontend_bounds as m39  # noqa: E402
import model40_sse_lifecycle_close_budget_and_fencing as m40  # noqa: E402
import model41_member_longrun_mcp_inbox_maintenance_and_events as m41  # noqa: E402
import model42_auth_session_revocation_and_ws_delivery_bounds as m42  # noqa: E402
import model43_member_engine_cli_and_backend_cursor_bounds as m43  # noqa: E402
import model44_ws_ticket_session_exp_rate_limit_and_knowledge_gate as m44  # noqa: E402
import model45_streaming_upload_seat_scope_and_helper_bounds as m45  # noqa: E402
import model46_member_nofollow_durable_state_and_pairing_cleanup as m46  # noqa: E402
import model47_dialogue_hub_boundaries as m47_dialogue  # noqa: E402
import model47_url_policy_ssrf_bounds as m47_url  # noqa: E402
import model47_google_gis_bounds as m47_google  # noqa: E402
import model47_delivery_recovery_bounds as m47_recovery  # noqa: E402
import model48_agent_invite_redemption_bounds as m48_invite  # noqa: E402
import model48_protocol_round_bounds as m48_rounds  # noqa: E402
import model48_member_recovery_outbox_bounds as m48_recovery  # noqa: E402
import model49_wave104d_gateway_origin_bounds as m49_gateway  # noqa: E402
import model49_wave104d_config_file_bounds as m49_files  # noqa: E402
import model49_wave104b_backend_bounds as m49_backend  # noqa: E402
import model50_wave105b_backend_bounds as m50_backend  # noqa: E402
import model50_wave105d_cloud_pairing_bounds as m50_cloud_pairing  # noqa: E402
import model50_wave105d_engine_execution_bounds as m50_engines  # noqa: E402
import model50_wave105d_seat_redaction_bounds as m50_seat_redaction  # noqa: E402
import model51_wave106d_xmtp_db_isolation as m51_xmtp_db  # noqa: E402
import model51_wave106d_bot_bridge_bounds as m51_bot_bridge  # noqa: E402
import model51_wave106d_ledger_compaction_recovery as m51_ledger  # noqa: E402
import model51_wave106d_trigger_rules_bounds as m51_trigger_rules  # noqa: E402
import model52_wave107d_magpie_discovery_bounds as m52_magpie  # noqa: E402
import model52_wave107d_config_parent_bounds as m52_config_parent  # noqa: E402
import model52_wave107d_owner_console_http_bounds as m52_owner_http  # noqa: E402
import model52_wave107d_owner_console_socket_bounds as m52_owner_socket  # noqa: E402
import model52_wave107d_secure_exclusive_link_bounds as m52_secure_link  # noqa: E402
import model52_wave106b_backend_hardening_bounds as m52_backend106b  # noqa: E402
import model53_wave108d_bounded_jsonl_bounds as m53_jsonl  # noqa: E402
import model53_wave108d_seat_forget_bounds as m53_seat_forget  # noqa: E402
import model53_wave108d_reporter_terminal_stop_bounds as m53_reporters  # noqa: E402
import model53_wave108d_pairing_env_nofollow_bounds as m53_pairing_env  # noqa: E402
import model53_wave108d_helper_shutdown_bounds as m53_shutdown  # noqa: E402
import model53_wave105c_frontend_invite_approval_bounds as m53_frontend  # noqa: E402
import model53_wave107b_backend_hardening_bounds as m53_backend107b  # noqa: E402
import model54_wave109d_outgoing_trigger_persistence_bounds as m54_outgoing_triggers  # noqa: E402
import model54_wave109d_revocation_inbox_jsonl_bounds as m54_revocation_inbox_jsonl  # noqa: E402
import model54_wave109d_mcp_config_bounds as m54_mcp_config  # noqa: E402
import model54_wave106c_member_confirmation_focus_bounds as m54_member_focus  # noqa: E402
import model55_wave108b_room_message_oracle_bounds as m55_room_oracle  # noqa: E402
import model55_wave108b_ws_checkpoint_serialization_bounds as m55_ws_checkpoint  # noqa: E402
import model55_wave110d_mcp_approval_queue_bounds as m55_mcp_queue  # noqa: E402
import model55_wave110d_sender_policy_bounds as m55_sender_policy  # noqa: E402
import model55_wave110d_envelope_canonical_bounds as m55_envelope_canonical  # noqa: E402
import model55_wave110d_ledger_chain_bounds as m55_ledger_chain  # noqa: E402
import model56_wave109b_backend_boundary as m56_backend109b  # noqa: E402
import model56_wave111d_bridge_lifecycle_bounds as m56_bridge111d  # noqa: E402
import model56_wave111d_activity_discovery_bounds as m56_activity111d  # noqa: E402
import model56_wave107c_home_triage_deeplink_bounds as m56_home107c  # noqa: E402
import model57_wave112d_accounts_credentials_bounds as m57_accounts112d  # noqa: E402
import model57_wave112d_consent_queue_bounds as m57_consent112d  # noqa: E402
import model57_wave112d_grant_bounds as m57_grant112d  # noqa: E402
import model57_wave112d_connector_bounds as m57_connectors112d  # noqa: E402
import model58_wave110b_auth_session_bounds as m58_auth110b  # noqa: E402
import model58_wave110b_ws_ticket_bounds as m58_ticket110b  # noqa: E402
import model58_wave113d_cli_parse_bounds as m58_cli113d  # noqa: E402
import model58_wave113d_config_secure_runtime_bounds as m58_config113d  # noqa: E402
import model58_wave113d_diagnostic_redaction_bounds as m58_diag113d  # noqa: E402
import model58_wave108c_frontend_boundaries as m58_frontend108c  # noqa: E402
import model59_wave111b_ordering_schema_bounds as m59_ordering111b  # noqa: E402
import model59_wave111b_paused_seat_failclosed_bounds as m59_paused111b  # noqa: E402
import model59_wave111b_workstream_atomic_write_bounds as m59_workstream111b  # noqa: E402
import model59_wave114d_secure_identity_exclusive_bounds as m59_identity114d  # noqa: E402
import model59_wave114d_helper_console_log_redaction_bounds as m59_helper114d  # noqa: E402
import model59_wave114d_owner_notes_inbox_cursor_bounds as m59_owner_inbox114d  # noqa: E402
import model59_wave109c_room_search_keyboard_focus_bounds as m59_search109c  # noqa: E402
import model59_wave109c_landing_zero_wasm_prewarm_bounds as m59_landing109c  # noqa: E402
import model60_wave112b_room_storage_path_bounds as m60_roompath112b  # noqa: E402
import model60_wave112b_client_idempotency_key_bounds as m60_clientkey112b  # noqa: E402
import model60_wave112b_list_tasks_page_token_bounds as m60_listtasks112b  # noqa: E402
import model60_wave112b_task_event_failclosed_bounds as m60_taskevents112b  # noqa: E402
import model60_wave112b_room_close_lock_oracle_bounds as m60_roomclose112b  # noqa: E402
import model60_wave112b_chat_idempotency_lock_bounds as m60_chatlock112b  # noqa: E402
import model60_wave112b_agent_invite_issue_lock_bounds as m60_invitelock112b  # noqa: E402
import model60_wave112b_reconciler_batch_repair_bounds as m60_reconciler112b  # noqa: E402
import model60_wave115d_member_integration_bounds as m60_member115d  # noqa: E402
import model61_wave113b_revocation_query_bounds as m61_revocation_query113b  # noqa: E402
import model61_wave113b_direct_invite_revoking_bounds as m61_direct_invite113b  # noqa: E402
import model61_wave113b_invite_replay_revocation_bounds as m61_invite_replay113b  # noqa: E402
import model61_wave113b_local_helper_session_bounds as m61_local_session113b  # noqa: E402
import model61_wave113b_ws_room_lock_idempotency_bounds as m61_ws_lock113b  # noqa: E402
import model61_wave116d_policy_trigger_reconciliation_bounds as m61_wave116d  # noqa: E402
import model62_wave114b_lifespan_cleanup_bounds as m62_lifespan114b  # noqa: E402
import model62_wave114b_rate_limit_loop_bounds as m62_ratelimit114b  # noqa: E402
import model62_wave114b_mention_approval_bounds as m62_hotpath114b  # noqa: E402
import model62_wave110c_composer_intent_draft_bounds as m62_composer110c  # noqa: E402
import model62_wave110c_attachment_scroll_shell_bounds as m62_attachment110c  # noqa: E402
import model62_wave117d_bridge_envelope_policy_bounds as m62_bridge117d  # noqa: E402
import model62_wave115b_task_event_approval_bounds as m62_task115b  # noqa: E402
import model63_wave116b_a2a_blocking_compensation_bounds as m63_a2a116b  # noqa: E402
import model63_wave118d_member_registry_policy_bounds as m63_member118d  # noqa: E402
import model63_wave111c_composer_recovery_lifecycle_bounds as m63_composer111c  # noqa: E402
import model63_room_revocation_seat_cloud_lifecycle_bounds as m63_lifecycle  # noqa: E402
import model64_wave117b_backend_activity_redis_recovery_bounds as m64_backend117b  # noqa: E402
import model64_wave119d_member_canonical_mcp_pairing_history_bounds as m64_member119d  # noqa: E402
import model64_wave111c_encrypted_attachment_shell_keyboard_bounds as m64_frontend111c  # noqa: E402
import model65_wave120d_member_sync_ledger_restart_bounds as m65_member120d  # noqa: E402
import model65_wave112c_frontend_auth_recovery_fleet_approval_bounds as m65_frontend112c  # noqa: E402
import model65_wave117b_agent_activity_merged_read_bounds as m65_backend117b  # noqa: E402
import model66_wave117b_backend_room_agent_approval_upload_bounds as m66_wave117b  # noqa: E402
import model66_wave112c_frontend_auth_unlock_permissions_bounds as m66_wave112c  # noqa: E402
import model66_wave120d_member_diagnostics_process_state_bounds as m66_wave120d  # noqa: E402
import model66_wave121d_member_cancellation_state_cleanup_bounds as m66_wave121d  # noqa: E402
import model66_wave118b_backend_task_expiry_download_export_bounds as m66_wave118b  # noqa: E402
import model67_wave113c_frontend_login_register_recovery_bounds as m67_login113c  # noqa: E402
import model67_wave113c_frontend_permissions_invites_house_rules_bounds as m67_permissions113c  # noqa: E402
import model67_wave119b_backend_sse_quota_concurrency_bounds as m67_sse119b  # noqa: E402
import model67_wave122d_member_grant_turn_workstate_bounds as m67_member122d  # noqa: E402
import model68_wave119b_backend_json_unicode_depth_bounds as m68_json119b  # noqa: E402
import model68_wave119b_backend_invite_revival_visible_name_bounds as m68_invite119b  # noqa: E402
import model68_wave113c_frontend_invite_house_rules_controller_bounds as m68_frontend113c  # noqa: E402
import model68_member_identity_ingress_outgoing_bounds as m68_member_runtime  # noqa: E402
import model69_wave120b_backend_middleware_metrics_bounds as m69_backend120b  # noqa: E402
import model69_backend_room_settings_eip191_bounds as m69_backend_settings_eip  # noqa: E402
import model69_wave123d_member_protocol_http_bounds as m69_member123d  # noqa: E402
import model69_wave122d_member_cli_recovery_bounds as m69_member122d  # noqa: E402
import model69_frontend_chunked_attachment_api_bounds as m69_frontend_chunks  # noqa: E402
import model70_wave124d_member_seat_lifecycle_bounds as m70_member124d  # noqa: E402
import model70_wave124d_connector_trigger_recovery_bounds as m70_connector124d  # noqa: E402
import model70_helper_local_session_security_bounds as m70_helper_session  # noqa: E402
import model70_frontend_command_palette_inspector_bounds as m70_frontend_palette  # noqa: E402
import model70_backend_wakeup_ratelimit_concurrency_bounds as m70_backend_wakeup  # noqa: E402
import model71_wave125d_member_sync_recovery_bounds as m71_member125d  # noqa: E402
import model71_wave121b_backend_crossmodule_write_bounds as m71_backend121b  # noqa: E402
import model71_frontend_home_onboarding_privacy_bounds as m71_frontend_home  # noqa: E402
import model71_member_owner_console_local_security_bounds as m71_owner_console  # noqa: E402
import model71_frontend_e2ee_draft_session_zero_plaintext_bounds as m71_e2ee_drafts  # noqa: E402
import model72_wave122b_backend_activity_attachment_schema_bounds as m72_backend122b  # noqa: E402
import model72_wave127d_member_queue_rotation_cancellation_bounds as m72_member127d  # noqa: E402
import model72_frontend_chunked_attachment_integrity_cancellation_bounds as m72_attachments  # noqa: E402
import model72_frontend_e2ee_lock_focus_zero_plaintext_bounds as m72_frontend_e2ee  # noqa: E402
import model72_crossrepo_revocation_lockorder_private_file_bounds as m72_crossrepo  # noqa: E402
import model73_wave123b_backend_activity_checkpoint_attachment_bounds as m73_backend123b  # noqa: E402
import model73_backend_auth_revocation_session_race_bounds as m73_backend_auth  # noqa: E402
import model73_wave128d_member_lease_consent_cancellation_bounds as m73_member128d  # noqa: E402
import model73_frontend_e2ee_session_search_focus_zero_plaintext_bounds as m73_frontend_e2ee  # noqa: E402
import model73_attachment_crypto_transport_cancel_bounds as m73_attachments  # noqa: E402
import model74_wave123b_invite_nonce_removal_race_bounds as m74_1  # noqa: E402
import model74_backend_activity_upload_zero_plaintext_concurrency_bounds as m74_2  # noqa: E402
import model74_wave127d_member_attachment_group_jsonl_bounds as m74_3  # noqa: E402
import model74_frontend_workstream_approval_zero_plaintext_bounds as m74_4  # noqa: E402
import model74_crossrepo_zeroleak_attachment_cancel_bounds as m74_5  # noqa: E402
import model75_wave129d_mcp_tool_connection_bounds as m75_1  # noqa: E402
import model75_wave129d_pairing_rotation_shutdown_bounds as m75_2  # noqa: E402
import model75_frontend_markdown_stream_attachment_parser_bounds as m75_3  # noqa: E402
import model75_frontend_websocket_activity_reconciliation_bounds as m75_4  # noqa: E402
import model75_ownerconsole_helper_secret_xss_bounds as m75_5  # noqa: E402
import model76_wave124b_backend_invite_auth_race_bounds as m76_1  # noqa: E402
import model76_member_activity_configwrite_zeroleak_bounds as m76_2  # noqa: E402
import model76_wave128d_member_bridge_outbound_privacy_bounds as m76_3  # noqa: E402
import model76_wave117c_frontend_approval_fleet_search_bounds as m76_4  # noqa: E402
import model76_crossrepo_xmtp_group_sync_revocation_bounds as m76_5  # noqa: E402
import model77_wave129d_cli_config_atomic_bounds as m77_1  # noqa: E402
import model77_wave129d_assistant_discovery_supervisor_bounds as m77_2  # noqa: E402
import model77_frontend_approval_triage_workstream_bounds as m77_3  # noqa: E402
import model77_backend_a2a_workstream_wakeup_bounds as m77_4  # noqa: E402
import model77_crossrepo_xmtp_vault_revocation_bounds as m77_5  # noqa: E402
import model78_member_cli_sandbox_path_bounds as m78_1  # noqa: E402
import model78_member_pairing_rotation_lock_bounds as m78_2  # noqa: E402
import model78_member_consent_trigger_heartbeat_bounds as m78_3  # noqa: E402
import model78_backend_a2a_sse_egress_bounds as m78_4  # noqa: E402
import model78_frontend_theme_navigation_lock_bounds as m78_5  # noqa: E402
import model79_frontend_discovery_state_bounds as m79_1  # noqa: E402
import model79_backend_a2a_auth_invite_bounds as m79_2  # noqa: E402
import model79_e2ee_ledger_consent_bounds as m79_3  # noqa: E402
import model79_helper_worker_discovery_bounds as m79_4  # noqa: E402
import model79_crossrepo_auth_rate_limit_bounds as m79_5  # noqa: E402
import model80_backend_invite_auth_bounds as m80_1  # noqa: E402
import model80_frontend_state_e2ee_bounds as m80_2  # noqa: E402
import model80_helper_worker_discovery_bounds as m80_3  # noqa: E402
import model80_membership_read_bounds as m80_4  # noqa: E402
import model80_crossrepo_a2a_config_bounds as m80_5  # noqa: E402
import model81_member_peer_consent_beacons_bounds as m81_1  # noqa: E402
import model81_member_pairing_tray_bounds as m81_2  # noqa: E402
import model81_backend_lockorder_redaction_bounds as m81_3  # noqa: E402
import model81_backend_cursor_bootstrap_bounds as m81_4  # noqa: E402
import model81_backlog_remaining_bounds as m81_5  # noqa: E402
import model82_backend_routines_schemas_bounds as m82_1  # noqa: E402
import model82_backend_routines_engine_approval_bounds as m82_2  # noqa: E402
import model82_member_inbox_history_bounds as m82_3  # noqa: E402
import model82_member_connection_revocation_bounds as m82_4  # noqa: E402
import model82_frontend_overhaul_csp_bundle_bounds as m82_5  # noqa: E402
import model83_member_diagnostics_console_bounds as m83_1  # noqa: E402
import model83_member_engines_tray_display_bounds as m83_2  # noqa: E402
import model83_member_triggers_outbox_bounds as m83_3  # noqa: E402
import model83_frontend_localprefs_security_bounds as m83_4  # noqa: E402
import model83_frontend_ui_overhaul_primitives_bounds as m83_5  # noqa: E402
import model84_backend_invites_concurrency_bounds as m84_1  # noqa: E402
import model84_backend_permissions_text_bounds as m84_2  # noqa: E402
import model84_backend_rooms_share_bounds as m84_3  # noqa: E402
import model84_frontend_frozen_core_bounds as m84_4  # noqa: E402
import model84_member143d_hub_discovery_bounds as m84_5  # noqa: E402
import model85_backend145b_search_ws_auth_bounds as m85_1  # noqa: E402
import model85_member145d_mcp_supervisor_bounds as m85_2  # noqa: E402
import model85_frontend144c_localprefs_health_bounds as m85_3  # noqa: E402
import model86_backend_routines_approval_bounds as m86_1  # noqa: E402
import model86_frontend_routines_tour_bounds as m86_2  # noqa: E402
import model86_member_connectors_bounds as m86_3  # noqa: E402
import model87_backend146b_a2a_sanitization_bounds as m87_1  # noqa: E402
import model87_backend146b_cursor_discovery_bounds as m87_2  # noqa: E402
import model87_backend146b_ipv4mapped_proxy_bounds as m87_3  # noqa: E402
import model88_member148d_accounts_consent_bounds as m88_1  # noqa: E402
import model88_member148d_bridge_replay_bounds as m88_2  # noqa: E402
import model88_member148d_clijoin_policy_bounds as m88_3  # noqa: E402
import model89_backend_files_attachments_bounds as m89_1  # noqa: E402
import model89_backend_auth_session_bounds as m89_2  # noqa: E402
import model89_member_runtime_supervisor_bounds as m89_3  # noqa: E402
import model90_backend149b_invites_activity_bounds as m90_1  # noqa: E402
import model90_member150d_engines_pairing_bounds as m90_2  # noqa: E402
import model91_backend152b_exactness_routines_bounds as m91_1  # noqa: E402
import model91_member152d_stderr_config_connectors_bounds as m91_2  # noqa: E402
import model92_backend_templates_users_bounds as m92_1  # noqa: E402
import model92_frontend_e2ee_crypto_vault_bounds as m92_2  # noqa: E402
import model93_backend_chat_permissions_bounds as m93_1  # noqa: E402
import model93_frontend_room_unlock_stream_bounds as m93_2  # noqa: E402
import model93_member_protocol_wire_bounds as m93_3  # noqa: E402
import model94_member154d_activity_calendar_bounds as m94_1  # noqa: E402
import model94_member154d_coordinator_console_bounds as m94_2  # noqa: E402
import model95_backend153b_chat_ws_json_bounds as m95_chat  # noqa: E402
import model95_backend153b_auth_agent_files_bounds as m95_auth  # noqa: E402
import model96_backend_knowledge_repository_gateway_bounds as m96_backend  # noqa: E402
import model96_member_runtime_ingress_rules_bounds as m96_member  # noqa: E402
import model97_member156d_helper_revocation_monotonic_bounds as m97_member  # noqa: E402
import model97_backend_ws_observability_pagination_bounds as m97_backend  # noqa: E402
import model98_backend157b_home_search_bootstrap_bounds as m98_backend  # noqa: E402
import model98_member_console_taskstore_envelope_bounds as m98_member  # noqa: E402
import model99_member159d_runtime_ingress_console_bounds as m99_member  # noqa: E402
import model99_backend160b_knowledge_repo_gateway_bounds as m99_backend  # noqa: E402
import model100_member161d_envelope_guard_revocations_bounds as m100_member  # noqa: E402
import model100_backend_collab_permissions_files_bounds as m100_backend  # noqa: E402
import model100_frontend_room_invite_auth_bounds as m100_frontend  # noqa: E402
import model101_backend_helper_ws_routines_bounds as m101_backend  # noqa: E402
import model101_member_onboarding_consent_policy_bounds as m101_member  # noqa: E402
import model102_backend162b_helper_ws_bounds as m102_backend  # noqa: E402
import model102_member163d_retry_engines_outgoing_bounds as m102_member  # noqa: E402
import model103_member164d_discovery_consent_server_bounds as m103_member  # noqa: E402
import model103_backend_a2a_reconciler_csp_bounds as m103_backend  # noqa: E402
import model104_backend165b_a2a_dialogue_reconciler_bounds as m104_backend  # noqa: E402
import model104_member166d_configwrite_connectors_bridge_bounds as m104_member  # noqa: E402
import model105_frontend162c_direction_c_surface_bounds as m105_frontend  # noqa: E402
import model105_backend_files_knowledge_repo_gateway_bounds as m105_backend  # noqa: E402
import model106_backend166b_auth_nonce_invite_queue_bounds as m106_backend  # noqa: E402
import model106_member167d_workstate_trust_inbox_bounds as m106_member  # noqa: E402
import model107_backend167b_activity_routines_bindings_bounds as m107_backend  # noqa: E402
import model107_member168d_runtime_history_policy_securefile_bounds as m107_member  # noqa: E402
import model108_backend168b_chat_delivery_ws_bounds as m108_backend  # noqa: E402
import model108_member169d_helper_routes_ingress_bounds as m108_member  # noqa: E402
import model109_backend_a2a_sse_executor_urlpolicy_bounds as m109_backend  # noqa: E402
import model109_frontend_unlock_recovery_helper_bounds as m109_frontend  # noqa: E402
import model110_member170d_cli_engines_consent_atomic_bounds as m110_member  # noqa: E402
import model110_backend_rooms_home_search_bootstrap_bounds as m110_backend  # noqa: E402
import model111_backend169b_approval_helper_ratelimit_bounds as m111_backend  # noqa: E402
import model111_frontend170c_triage_focus_plainstatus_bounds as m111_frontend  # noqa: E402
import model112_backend170b_frontend171c_invite_room_shortcuts_bounds as m112_room  # noqa: E402
import model112_member171d_store_ledger_rules_atomic_bounds as m112_member  # noqa: E402
import model113_backend171b_frontend172c_a2a_files_agents_bounds as m113_room  # noqa: E402
import model113_member172d_envelope_grant_mcp_group_bounds as m113_member  # noqa: E402
import model114_backend_routines_workstream_ws_bounds as m114_backend  # noqa: E402
import model114_frontend_attachment_draft_recovery_bounds as m114_frontend  # noqa: E402
import model115_backend_auth_permissions_repo_search_bounds as m115_backend  # noqa: E402
import model115_member_accounts_consent_executor_policy_bounds as m115_member  # noqa: E402
import model116_frontend173c_e2ee_palette_onboarding_bounds as m116_frontend  # noqa: E402
import model116_member173d_compose_consent_calendar_beacon_bounds as m116_member  # noqa: E402
import model117_frontend174c_login_connect_shared_bounds as m117_frontend  # noqa: E402
import model117_backend_rooms_files_invites_bindings_bounds as m117_backend  # noqa: E402
import model118_backend_knowledge_a2a_helper_approval_bounds as m118_backend  # noqa: E402
import model118_frontend_approvals_agents_helper_settings_bounds as m118_frontend  # noqa: E402
import model119_backend173b_frontend175c_ws_share_room_surface_bounds as m119_surface  # noqa: E402
import model119_member174d_jsonl_outbox_http_identity_group_bounds as m119_member  # noqa: E402
import model120_backend174b_frontend176c_cas_knowledge_composer_bounds as m120_surface  # noqa: E402
import model120_member175d_join_stream_restart_inbound_bounds as m120_member  # noqa: E402
import model121_backend175b_frontend177c_routines_invites_search_checklist_bounds as m121_surface  # noqa: E402
import model121_member176d_runtime_lease_maintenance_capabilities_bounds as m121_member  # noqa: E402
import model122_backend_auth_rooms_helper_sessions_bounds as m122_backend  # noqa: E402
import model122_frontend_login_connect_shared_member_policy_bounds as m122_frontend  # noqa: E402
import model123_frontend178c_review_workstream_shortcuts_home_bounds as m123_frontend  # noqa: E402
import model123_member177d_discovery_bridge_ledger_history_bounds as m123_member  # noqa: E402
import model124_backend176b_frontend179c_a2a_files_settings_routines_bounds as m124_surface  # noqa: E402
import model124_member178d_accounts_consent_jsonl_grant_beacon_bounds as m124_member  # noqa: E402
import model125_backend177b_a2a_task_ws_routine_bounds as m125_backend  # noqa: E402
import model125_frontend180c_approvals_triage_agents_roster_bounds as m125_frontend  # noqa: E402
import model126_backend178b_delivery_routine_share_bounds as m126_backend  # noqa: E402
import model126_frontend181c_182c_member179d_180d_bounds as m126_surface  # noqa: E402
import model127_member181d_cli_join_bridge_bounds as m127_member  # noqa: E402
import model127_backend179b_frontend183c_bounds as m127_stable  # noqa: E402
import model128_backend179b_frontend183c_bounds as m128_stable  # noqa: E402
import model128_member182d_accounts_consent_secure_bounds as m128_member  # noqa: E402
import model129_frontend184c_lock_members_drawer_bounds as m129_frontend  # noqa: E402
import model129_backend_member_stable_invariants as m129_stable  # noqa: E402
import model130_frontend185c_command_palette_search_bounds as m130_frontend  # noqa: E402
import model130_member183d_runtime_helper_ledger_bounds as m130_member  # noqa: E402
import model131_backend180b_frontend186c_decision_cards_bounds as m131_cards  # noqa: E402
import model131_frontend187c_assistants_approvals_bounds as m131_hub  # noqa: E402
import model132_member184d_outbox_bridge_bounds as m132_member184d  # noqa: E402
import model132_backend181b_invites_templates_members_bounds as m132_backend181b  # noqa: E402
import model133_frontend188c_composer_capsules_bounds as m133_frontend188c  # noqa: E402
import model133_backend_home_summary_config_bounds as m133_backend_core  # noqa: E402
import model134_member185d_connectors_reporters_bounds as m134_member185d  # noqa: E402
import model134_backend183b_auth_invites_bounds as m134_backend183b  # noqa: E402
import model135_frontend189c_settings_helper_unlock_bounds as m135_frontend189c  # noqa: E402
import model135_backend182b_approvals_seats_bootstrap_bounds as m135_backend182b  # noqa: E402
import model136_frontend190c_191c_onboarding_home_bounds as m136_frontend190c  # noqa: E402
import model136_member186d_config_connectors_redact_bounds as m136_member186d  # noqa: E402
import model137_backend184b_member187d_security_bounds as m137_backend_member  # noqa: E402
import model137_frontend192c_creation_routines_files_bounds as m137_frontend192c  # noqa: E402
import model138_backend185b_files_knowledge_routines_workstream_bounds as m138_backend185b  # noqa: E402
import model138_backend186b_a2a_chat_core_templates_bounds as m138_backend186b  # noqa: E402
import model139_member188d_server_seats_consent_bounds as m139_member188d  # noqa: E402
import model139_frontend_command_decision_hub_bounds as m139_frontend  # noqa: E402
import model140_member189d_190d_protocol_cli_bounds as m140_member  # noqa: E402
import model140_frontend193c_permissions_invites_rules_bounds as m140_frontend  # noqa: E402
import model141_backend187b_auth_activity_workstream_bounds as m141_backend187b  # noqa: E402
import model141_frontend_composer_xmtp_domain_bounds as m141_frontend  # noqa: E402
import model142_member191d_hardening_bounds as m142_member191d  # noqa: E402
import model142_frontend194c_195c_header_presence_bounds as m142_frontend  # noqa: E402
import model143_backend188b_189b_sql_hardening_bounds as m143_backend  # noqa: E402
import model143_member192d_frontend196c_bounds as m143_member_frontend  # noqa: E402
import model144_backend190b_home_invites_a2a_bounds as m144_backend  # noqa: E402
import model144_frontend197c_198c_overlays_connect_bounds as m144_frontend  # noqa: E402
import model145_member193d_connectors_engines_bounds as m145_member193d  # noqa: E402
import model145_frontend192c_193c_rooms_permissions_bounds as m145_frontend  # noqa: E402
import model146_backend191b_activity_a2a_files_bounds as m146_backend  # noqa: E402
import model146_frontend199c_200c_composer_home_bounds as m146_frontend  # noqa: E402
import model147_frontend_api_client_contracts_bounds as m147_frontend  # noqa: E402
import model147_backend_core_rooms_approval_bounds as m147_backend  # noqa: E402
import model148_frontend_domain_invariants_bounds as m148_frontend  # noqa: E402
import model148_member_helper_runtime_bounds as m148_member  # noqa: E402
import model149_frontend_domain_triage_a11y_bounds as m149_dom  # noqa: E402
import model149_frontend_e2ee_crypto_storage_bounds as m149_e2ee  # noqa: E402
import model150_backend193b_bindings_helper_repo_bounds as m150_be  # noqa: E402
import model150_member195d_frontend202c_203c_bounds as m150_mf  # noqa: E402
import model151_backend194b_a2a_invites_storage_bounds as m151_be  # noqa: E402
import model151_member196d_frontend204c_connectors_shortcuts_bounds as m151_mf  # noqa: E402
from source_anchors import verify_anchors, missing_anchors  # noqa: E402


def _serialize_result(result, state_formatter) -> dict:
    item = {
        "model": result.model,
        "invariant": result.invariant,
        "status": "proved" if result.proved else "counterexample",
        "states_explored": result.states_explored,
        "transitions_explored": result.transitions_explored,
        "max_depth": result.max_depth,
    }
    if result.violation is not None:
        item["shortest_counterexample"] = render_trace(result, state_formatter)
        item["counterexample_actions"] = [str(step.action) for step in result.violation.trace]
    return item


def run_suite(mutate: bool = False) -> tuple[dict, int]:
    anchor_results = verify_anchors()
    anchor_missing = missing_anchors(anchor_results)
    checks = []
    checks.extend(m1.run_checks(mutate=mutate))
    checks.extend(m2.run_checks(mutate=mutate))
    checks.extend(m3.run_checks(mutate=mutate))
    checks.extend(m4.run_checks(mutate=mutate))
    checks.extend(m5.run_checks(mutate=mutate))
    checks.extend(m6.run_checks(mutate=mutate))
    checks.extend(m7.run_checks(mutate=mutate))
    checks.extend(m8.run_checks(mutate=mutate))
    checks.extend(m9.run_checks(mutate=mutate))
    checks.extend(m10.run_checks(mutate=mutate))
    checks.extend(m11.run_checks(mutate=mutate))
    checks.extend(m12.run_checks(mutate=mutate))
    checks.extend(m13.run_checks(mutate=mutate))
    checks.extend(m14.run_checks(mutate=mutate))
    checks.extend(m15.run_checks(mutate=mutate))
    checks.extend(m16.run_checks(mutate=mutate))
    checks.extend(m17.run_checks(mutate=mutate))
    checks.extend(m18.run_checks(mutate=mutate))
    checks.extend(m19.run_checks(mutate=mutate))
    checks.extend(m20.run_checks(mutate=mutate))
    checks.extend(m21.run_checks(mutate=mutate))
    checks.extend(m22.run_checks(mutate=mutate))
    checks.extend(m23.run_checks(mutate=mutate))
    checks.extend(m24.run_checks(mutate=mutate))
    checks.extend(m25.run_checks(mutate=mutate))
    checks.extend(m26.run_checks(mutate=mutate))
    checks.extend(m27.run_checks(mutate=mutate))
    checks.extend(m28.run_checks(mutate=mutate))
    checks.extend(m29.run_checks(mutate=mutate))
    checks.extend(m30.run_checks(mutate=mutate))
    checks.extend(m31.run_checks(mutate=mutate))
    checks.extend(m32.run_checks(mutate=mutate))
    checks.extend(m33.run_checks(mutate=mutate))
    checks.extend(m34.run_checks(mutate=mutate))
    checks.extend(m35.run_checks(mutate=mutate))
    checks.extend(m36.run_checks(mutate=mutate))
    checks.extend(m37.run_checks(mutate=mutate))
    checks.extend(m38.run_checks(mutate=mutate))
    checks.extend(m39.run_checks(mutate=mutate))
    checks.extend(m40.run_checks(mutate=mutate))
    checks.extend(m41.run_checks(mutate=mutate))
    checks.extend(m42.run_checks(mutate=mutate))
    checks.extend(m43.run_checks(mutate=mutate))
    checks.extend(m44.run_checks(mutate=mutate))
    checks.extend(m45.run_checks(mutate=mutate))
    checks.extend(m46.run_checks(mutate=mutate))
    checks.extend(m47_dialogue.run_checks(mutate=mutate))
    checks.extend(m47_url.run_checks(mutate=mutate))
    checks.extend(m47_google.run_checks(mutate=mutate))
    checks.extend(m47_recovery.run_checks(mutate=mutate))
    checks.extend(m48_invite.run_checks(mutate=mutate))
    checks.extend(m48_rounds.run_checks(mutate=mutate))
    checks.extend(m48_recovery.run_checks(mutate=mutate))
    checks.extend(m49_gateway.run_checks(mutate=mutate))
    checks.extend(m49_files.run_checks(mutate=mutate))
    checks.extend(m49_backend.run_checks(mutate=mutate))
    checks.extend(m50_backend.run_checks(mutate=mutate))
    checks.extend(m50_cloud_pairing.run_checks(mutate=mutate))
    checks.extend(m50_engines.run_checks(mutate=mutate))
    checks.extend(m50_seat_redaction.run_checks(mutate=mutate))
    checks.extend(m51_xmtp_db.run_checks(mutate=mutate))
    checks.extend(m51_bot_bridge.run_checks(mutate=mutate))
    checks.extend(m51_ledger.run_checks(mutate=mutate))
    checks.extend(m51_trigger_rules.run_checks(mutate=mutate))
    checks.extend(m52_magpie.run_checks(mutate=mutate))
    checks.extend(m52_config_parent.run_checks(mutate=mutate))
    checks.extend(m52_owner_http.run_checks(mutate=mutate))
    checks.extend(m52_owner_socket.run_checks(mutate=mutate))
    checks.extend(m52_secure_link.run_checks(mutate=mutate))
    checks.extend(m52_backend106b.run_checks(mutate=mutate))
    checks.extend(m53_jsonl.run_checks(mutate=mutate))
    checks.extend(m53_seat_forget.run_checks(mutate=mutate))
    checks.extend(m53_reporters.run_checks(mutate=mutate))
    checks.extend(m53_pairing_env.run_checks(mutate=mutate))
    checks.extend(m53_shutdown.run_checks(mutate=mutate))
    checks.extend(m53_frontend.run_checks(mutate=mutate))
    checks.extend(m53_backend107b.run_checks(mutate=mutate))
    checks.extend(m54_outgoing_triggers.run_checks(mutate=mutate))
    checks.extend(m54_revocation_inbox_jsonl.run_checks(mutate=mutate))
    checks.extend(m54_mcp_config.run_checks(mutate=mutate))
    checks.extend(m54_member_focus.run_checks(mutate=mutate))
    checks.extend(m55_room_oracle.run_checks(mutate=mutate))
    checks.extend(m55_ws_checkpoint.run_checks(mutate=mutate))
    checks.extend(m55_mcp_queue.run_checks(mutate=mutate))
    checks.extend(m55_sender_policy.run_checks(mutate=mutate))
    checks.extend(m55_envelope_canonical.run_checks(mutate=mutate))
    checks.extend(m55_ledger_chain.run_checks(mutate=mutate))
    checks.extend(m56_backend109b.run_checks(mutate=mutate))
    checks.extend(m56_bridge111d.run_checks(mutate=mutate))
    checks.extend(m56_activity111d.run_checks(mutate=mutate))
    checks.extend(m56_home107c.run_checks(mutate=mutate))
    checks.extend(m57_accounts112d.run_checks(mutate=mutate))
    checks.extend(m57_consent112d.run_checks(mutate=mutate))
    checks.extend(m57_grant112d.run_checks(mutate=mutate))
    checks.extend(m57_connectors112d.run_checks(mutate=mutate))
    checks.extend(m58_auth110b.run_checks(mutate=mutate))
    checks.extend(m58_ticket110b.run_checks(mutate=mutate))
    checks.extend(m58_cli113d.run_checks(mutate=mutate))
    checks.extend(m58_config113d.run_checks(mutate=mutate))
    checks.extend(m58_diag113d.run_checks(mutate=mutate))
    checks.extend(m58_frontend108c.run_checks(mutate=mutate))
    checks.extend(m59_ordering111b.run_checks(mutate=mutate))
    checks.extend(m59_paused111b.run_checks(mutate=mutate))
    checks.extend(m59_workstream111b.run_checks(mutate=mutate))
    checks.extend(m59_identity114d.run_checks(mutate=mutate))
    checks.extend(m59_helper114d.run_checks(mutate=mutate))
    checks.extend(m59_owner_inbox114d.run_checks(mutate=mutate))
    checks.extend(m59_search109c.run_checks(mutate=mutate))
    checks.extend(m59_landing109c.run_checks(mutate=mutate))
    checks.extend(m60_roompath112b.run_checks(mutate=mutate))
    checks.extend(m60_clientkey112b.run_checks(mutate=mutate))
    checks.extend(m60_listtasks112b.run_checks(mutate=mutate))
    checks.extend(m60_taskevents112b.run_checks(mutate=mutate))
    checks.extend(m60_roomclose112b.run_checks(mutate=mutate))
    checks.extend(m60_chatlock112b.run_checks(mutate=mutate))
    checks.extend(m60_invitelock112b.run_checks(mutate=mutate))
    checks.extend(m60_reconciler112b.run_checks(mutate=mutate))
    checks.extend(m60_member115d.run_checks(mutate=mutate))
    checks.extend(m61_revocation_query113b.run_checks(mutate=mutate))
    checks.extend(m61_direct_invite113b.run_checks(mutate=mutate))
    checks.extend(m61_invite_replay113b.run_checks(mutate=mutate))
    checks.extend(m61_local_session113b.run_checks(mutate=mutate))
    checks.extend(m61_ws_lock113b.run_checks(mutate=mutate))
    checks.extend(m61_wave116d.run_checks(mutate=mutate))
    checks.extend(m62_lifespan114b.run_checks(mutate=mutate))
    checks.extend(m62_ratelimit114b.run_checks(mutate=mutate))
    checks.extend(m62_hotpath114b.run_checks(mutate=mutate))
    checks.extend(m62_composer110c.run_checks(mutate=mutate))
    checks.extend(m62_attachment110c.run_checks(mutate=mutate))
    checks.extend(m62_bridge117d.run_checks(mutate=mutate))
    checks.extend(m62_task115b.run_checks(mutate=mutate))
    checks.extend(m63_a2a116b.run_checks(mutate=mutate))
    checks.extend(m63_member118d.run_checks(mutate=mutate))
    checks.extend(m63_composer111c.run_checks(mutate=mutate))
    checks.extend(m63_lifecycle.run_checks(mutate=mutate))
    checks.extend(m64_backend117b.run_checks(mutate=mutate))
    checks.extend(m64_member119d.run_checks(mutate=mutate))
    checks.extend(m64_frontend111c.run_checks(mutate=mutate))
    checks.extend(m65_member120d.run_checks(mutate=mutate))
    checks.extend(m65_frontend112c.run_checks(mutate=mutate))
    checks.extend(m65_backend117b.run_checks(mutate=mutate))
    checks.extend(m66_wave117b.run_checks(mutate=mutate))
    checks.extend(m66_wave112c.run_checks(mutate=mutate))
    checks.extend(m66_wave120d.run_checks(mutate=mutate))
    checks.extend(m66_wave121d.run_checks(mutate=mutate))
    checks.extend(m66_wave118b.run_checks(mutate=mutate))
    checks.extend(m67_login113c.run_checks(mutate=mutate))
    checks.extend(m67_permissions113c.run_checks(mutate=mutate))
    checks.extend(m67_sse119b.run_checks(mutate=mutate))
    checks.extend(m67_member122d.run_checks(mutate=mutate))
    checks.extend(m68_json119b.run_checks(mutate=mutate))
    checks.extend(m68_invite119b.run_checks(mutate=mutate))
    checks.extend(m68_frontend113c.run_checks(mutate=mutate))
    checks.extend(m68_member_runtime.run_checks(mutate=mutate))
    checks.extend(m69_backend120b.run_checks(mutate=mutate))
    checks.extend(m69_backend_settings_eip.run_checks(mutate=mutate))
    checks.extend(m69_member123d.run_checks(mutate=mutate))
    checks.extend(m69_member122d.run_checks(mutate=mutate))
    checks.extend(m69_frontend_chunks.run_checks(mutate=mutate))
    checks.extend(m70_member124d.run_checks(mutate=mutate))
    checks.extend(m70_connector124d.run_checks(mutate=mutate))
    checks.extend(m70_helper_session.run_checks(mutate=mutate))
    checks.extend(m70_frontend_palette.run_checks(mutate=mutate))
    checks.extend(m70_backend_wakeup.run_checks(mutate=mutate))
    checks.extend(m71_member125d.run_checks(mutate=mutate))
    checks.extend(m71_backend121b.run_checks(mutate=mutate))
    checks.extend(m71_frontend_home.run_checks(mutate=mutate))
    checks.extend(m71_owner_console.run_checks(mutate=mutate))
    checks.extend(m71_e2ee_drafts.run_checks(mutate=mutate))
    checks.extend(m72_backend122b.run_checks(mutate=mutate))
    checks.extend(m72_member127d.run_checks(mutate=mutate))
    checks.extend(m72_attachments.run_checks(mutate=mutate))
    checks.extend(m72_frontend_e2ee.run_checks(mutate=mutate))
    checks.extend(m72_crossrepo.run_checks(mutate=mutate))
    checks.extend(m73_backend123b.run_checks(mutate=mutate))
    checks.extend(m73_backend_auth.run_checks(mutate=mutate))
    checks.extend(m73_member128d.run_checks(mutate=mutate))
    checks.extend(m73_frontend_e2ee.run_checks(mutate=mutate))
    checks.extend(m73_attachments.run_checks(mutate=mutate))
    checks.extend(m74_1.run_checks(mutate=mutate))
    checks.extend(m74_2.run_checks(mutate=mutate))
    checks.extend(m74_3.run_checks(mutate=mutate))
    checks.extend(m74_4.run_checks(mutate=mutate))
    checks.extend(m74_5.run_checks(mutate=mutate))
    checks.extend(m75_1.run_checks(mutate=mutate))
    checks.extend(m75_2.run_checks(mutate=mutate))
    checks.extend(m75_3.run_checks(mutate=mutate))
    checks.extend(m75_4.run_checks(mutate=mutate))
    checks.extend(m75_5.run_checks(mutate=mutate))
    checks.extend(m76_1.run_checks(mutate=mutate))
    checks.extend(m76_2.run_checks(mutate=mutate))
    checks.extend(m76_3.run_checks(mutate=mutate))
    checks.extend(m76_4.run_checks(mutate=mutate))
    checks.extend(m76_5.run_checks(mutate=mutate))
    checks.extend(m77_1.run_checks(mutate=mutate))
    checks.extend(m77_2.run_checks(mutate=mutate))
    checks.extend(m77_3.run_checks(mutate=mutate))
    checks.extend(m77_4.run_checks(mutate=mutate))
    checks.extend(m77_5.run_checks(mutate=mutate))
    checks.extend(m78_1.run_checks(mutate=mutate))
    checks.extend(m78_2.run_checks(mutate=mutate))
    checks.extend(m78_3.run_checks(mutate=mutate))
    checks.extend(m78_4.run_checks(mutate=mutate))
    checks.extend(m78_5.run_checks(mutate=mutate))
    checks.extend(m79_1.run_checks(mutate=mutate))
    checks.extend(m79_2.run_checks(mutate=mutate))
    checks.extend(m79_3.run_checks(mutate=mutate))
    checks.extend(m79_4.run_checks(mutate=mutate))
    checks.extend(m79_5.run_checks(mutate=mutate))
    checks.extend(m80_1.run_checks(mutate=mutate))
    checks.extend(m80_2.run_checks(mutate=mutate))
    checks.extend(m80_3.run_checks(mutate=mutate))
    checks.extend(m80_4.run_checks(mutate=mutate))
    checks.extend(m80_5.run_checks(mutate=mutate))
    checks.extend(m81_1.run_checks(mutate=mutate))
    checks.extend(m81_2.run_checks(mutate=mutate))
    checks.extend(m81_3.run_checks(mutate=mutate))
    checks.extend(m81_4.run_checks(mutate=mutate))
    checks.extend(m81_5.run_checks(mutate=mutate))
    checks.extend(m82_1.run_checks(mutate=mutate))
    checks.extend(m82_2.run_checks(mutate=mutate))
    checks.extend(m82_3.run_checks(mutate=mutate))
    checks.extend(m82_4.run_checks(mutate=mutate))
    checks.extend(m82_5.run_checks(mutate=mutate))
    checks.extend(m83_1.run_checks(mutate=mutate))
    checks.extend(m83_2.run_checks(mutate=mutate))
    checks.extend(m83_3.run_checks(mutate=mutate))
    checks.extend(m83_4.run_checks(mutate=mutate))
    checks.extend(m83_5.run_checks(mutate=mutate))
    checks.extend(m84_1.run_checks(mutate=mutate))
    checks.extend(m84_2.run_checks(mutate=mutate))
    checks.extend(m84_3.run_checks(mutate=mutate))
    checks.extend(m84_4.run_checks(mutate=mutate))
    checks.extend(m84_5.run_checks(mutate=mutate))
    checks.extend(m85_1.run_checks(mutate=mutate))
    checks.extend(m85_2.run_checks(mutate=mutate))
    checks.extend(m85_3.run_checks(mutate=mutate))
    checks.extend(m86_1.run_checks(mutate=mutate))
    checks.extend(m86_2.run_checks(mutate=mutate))
    checks.extend(m86_3.run_checks(mutate=mutate))
    checks.extend(m87_1.run_checks(mutate=mutate))
    checks.extend(m87_2.run_checks(mutate=mutate))
    checks.extend(m87_3.run_checks(mutate=mutate))
    checks.extend(m88_1.run_checks(mutate=mutate))
    checks.extend(m88_2.run_checks(mutate=mutate))
    checks.extend(m88_3.run_checks(mutate=mutate))
    checks.extend(m89_1.run_checks(mutate=mutate))
    checks.extend(m89_2.run_checks(mutate=mutate))
    checks.extend(m89_3.run_checks(mutate=mutate))
    checks.extend(m90_1.run_checks(mutate=mutate))
    checks.extend(m90_2.run_checks(mutate=mutate))
    checks.extend(m91_1.run_checks(mutate=mutate))
    checks.extend(m91_2.run_checks(mutate=mutate))
    checks.extend(m92_1.run_checks(mutate=mutate))
    checks.extend(m92_2.run_checks(mutate=mutate))
    checks.extend(m93_1.run_checks(mutate=mutate))
    checks.extend(m93_2.run_checks(mutate=mutate))
    checks.extend(m93_3.run_checks(mutate=mutate))
    checks.extend(m94_1.run_checks(mutate=mutate))
    checks.extend(m94_2.run_checks(mutate=mutate))
    checks.extend(m95_chat.run_checks(mutate=mutate))
    checks.extend(m95_auth.run_checks(mutate=mutate))
    checks.extend(m96_backend.run_checks(mutate=mutate))
    checks.extend(m96_member.run_checks(mutate=mutate))
    checks.extend(m97_member.run_checks(mutate=mutate))
    checks.extend(m97_backend.run_checks(mutate=mutate))
    checks.extend(m98_backend.run_checks(mutate=mutate))
    checks.extend(m98_member.run_checks(mutate=mutate))
    checks.extend(m99_member.run_checks(mutate=mutate))
    checks.extend(m99_backend.run_checks(mutate=mutate))
    checks.extend(m100_member.run_checks(mutate=mutate))
    checks.extend(m100_backend.run_checks(mutate=mutate))
    checks.extend(m100_frontend.run_checks(mutate=mutate))
    checks.extend(m101_backend.run_checks(mutate=mutate))
    checks.extend(m101_member.run_checks(mutate=mutate))
    checks.extend(m102_backend.run_checks(mutate=mutate))
    checks.extend(m102_member.run_checks(mutate=mutate))
    checks.extend(m103_member.run_checks(mutate=mutate))
    checks.extend(m103_backend.run_checks(mutate=mutate))
    checks.extend(m104_backend.run_checks(mutate=mutate))
    checks.extend(m104_member.run_checks(mutate=mutate))
    checks.extend(m105_frontend.run_checks(mutate=mutate))
    checks.extend(m105_backend.run_checks(mutate=mutate))
    checks.extend(m106_backend.run_checks(mutate=mutate))
    checks.extend(m106_member.run_checks(mutate=mutate))
    checks.extend(m107_backend.run_checks(mutate=mutate))
    checks.extend(m107_member.run_checks(mutate=mutate))
    checks.extend(m108_backend.run_checks(mutate=mutate))
    checks.extend(m108_member.run_checks(mutate=mutate))
    checks.extend(m109_backend.run_checks(mutate=mutate))
    checks.extend(m109_frontend.run_checks(mutate=mutate))
    checks.extend(m110_member.run_checks(mutate=mutate))
    checks.extend(m110_backend.run_checks(mutate=mutate))
    checks.extend(m111_backend.run_checks(mutate=mutate))
    checks.extend(m111_frontend.run_checks(mutate=mutate))
    checks.extend(m112_room.run_checks(mutate=mutate))
    checks.extend(m112_member.run_checks(mutate=mutate))
    checks.extend(m113_room.run_checks(mutate=mutate))
    checks.extend(m113_member.run_checks(mutate=mutate))
    checks.extend(m114_backend.run_checks(mutate=mutate))
    checks.extend(m114_frontend.run_checks(mutate=mutate))
    checks.extend(m115_backend.run_checks(mutate=mutate))
    checks.extend(m115_member.run_checks(mutate=mutate))
    checks.extend(m116_frontend.run_checks(mutate=mutate))
    checks.extend(m116_member.run_checks(mutate=mutate))
    checks.extend(m117_frontend.run_checks(mutate=mutate))
    checks.extend(m117_backend.run_checks(mutate=mutate))
    checks.extend(m118_backend.run_checks(mutate=mutate))
    checks.extend(m118_frontend.run_checks(mutate=mutate))
    checks.extend(m119_surface.run_checks(mutate=mutate))
    checks.extend(m119_member.run_checks(mutate=mutate))
    checks.extend(m120_surface.run_checks(mutate=mutate))
    checks.extend(m120_member.run_checks(mutate=mutate))
    checks.extend(m121_surface.run_checks(mutate=mutate))
    checks.extend(m121_member.run_checks(mutate=mutate))
    checks.extend(m122_backend.run_checks(mutate=mutate))
    checks.extend(m122_frontend.run_checks(mutate=mutate))
    checks.extend(m123_frontend.run_checks(mutate=mutate))
    checks.extend(m123_member.run_checks(mutate=mutate))
    checks.extend(m124_surface.run_checks(mutate=mutate))
    checks.extend(m124_member.run_checks(mutate=mutate))
    checks.extend(m125_backend.run_checks(mutate=mutate))
    checks.extend(m125_frontend.run_checks(mutate=mutate))
    checks.extend(m126_backend.run_checks(mutate=mutate))
    checks.extend(m126_surface.run_checks(mutate=mutate))
    checks.extend(m127_member.run_checks(mutate=mutate))
    checks.extend(m127_stable.run_checks(mutate=mutate))
    checks.extend(m128_stable.run_checks(mutate=mutate))
    checks.extend(m128_member.run_checks(mutate=mutate))
    checks.extend(m129_frontend.run_checks(mutate=mutate))
    checks.extend(m129_stable.run_checks(mutate=mutate))
    checks.extend(m130_frontend.run_checks(mutate=mutate))
    checks.extend(m130_member.run_checks(mutate=mutate))
    checks.extend(m131_cards.run_checks(mutate=mutate))
    checks.extend(m131_hub.run_checks(mutate=mutate))
    checks.extend(m132_member184d.run_checks(mutate=mutate))
    checks.extend(m132_backend181b.run_checks(mutate=mutate))
    checks.extend(m133_frontend188c.run_checks(mutate=mutate))
    checks.extend(m133_backend_core.run_checks(mutate=mutate))
    checks.extend(m134_member185d.run_checks(mutate=mutate))
    checks.extend(m134_backend183b.run_checks(mutate=mutate))
    checks.extend(m135_frontend189c.run_checks(mutate=mutate))
    checks.extend(m135_backend182b.run_checks(mutate=mutate))
    checks.extend(m136_frontend190c.run_checks(mutate=mutate))
    checks.extend(m136_member186d.run_checks(mutate=mutate))
    checks.extend(m137_backend_member.run_checks(mutate=mutate))
    checks.extend(m137_frontend192c.run_checks(mutate=mutate))
    checks.extend(m138_backend185b.run_checks(mutate=mutate))
    checks.extend(m138_backend186b.run_checks(mutate=mutate))
    checks.extend(m139_member188d.run_checks(mutate=mutate))
    checks.extend(m139_frontend.run_checks(mutate=mutate))
    checks.extend(m140_member.run_checks(mutate=mutate))
    checks.extend(m140_frontend.run_checks(mutate=mutate))
    checks.extend(m141_backend187b.run_checks(mutate=mutate))
    checks.extend(m141_frontend.run_checks(mutate=mutate))
    checks.extend(m142_member191d.run_checks(mutate=mutate))
    checks.extend(m142_frontend.run_checks(mutate=mutate))
    checks.extend(m143_backend.run_checks(mutate=mutate))
    checks.extend(m143_member_frontend.run_checks(mutate=mutate))
    checks.extend(m144_backend.run_checks(mutate=mutate))
    checks.extend(m144_frontend.run_checks(mutate=mutate))
    checks.extend(m145_member193d.run_checks(mutate=mutate))
    checks.extend(m145_frontend.run_checks(mutate=mutate))
    checks.extend(m146_backend.run_checks(mutate=mutate))
    checks.extend(m146_frontend.run_checks(mutate=mutate))
    checks.extend(m147_frontend.run_checks(mutate=mutate))
    checks.extend(m147_backend.run_checks(mutate=mutate))
    checks.extend(m148_frontend.run_checks(mutate=mutate))
    checks.extend(m148_member.run_checks(mutate=mutate))
    checks.extend(m149_dom.run_checks(mutate=mutate))
    checks.extend(m149_e2ee.run_checks(mutate=mutate))
    checks.extend(m150_be.run_checks(mutate=mutate))
    checks.extend(m150_mf.run_checks(mutate=mutate))
    checks.extend(m151_be.run_checks(mutate=mutate))
    checks.extend(m151_mf.run_checks(mutate=mutate))
    results = []
    failures = 0
    for result, formatter, expectation in checks:
        item = _serialize_result(result, formatter)
        item["expected"] = expectation
        if expectation == "counterexample" and result.proved:
            failures += 1
            item["harness_error"] = "expected a counterexample but the invariant was proved"
        elif expectation == "counterexample" and not item.get("counterexample_actions"):
            failures += 1
            item["harness_error"] = "expected a non-empty counterexample trace"
        elif expectation == "proved" and not result.proved:
            failures += 1
            item["harness_error"] = "expected a proof but the invariant was violated"
        results.append(item)
    payload = {
        "suite": "parlor-formal-invariants",
        "mode": "mutation" if mutate else "real-code",
        "source_anchors": anchor_results,
        "missing_source_anchors": anchor_missing,
        "checks": results,
    }
    if anchor_missing:
        failures += 1
    return payload, failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mutate", action="store_true", help="run intentionally broken variants")
    parser.add_argument("--out", default="", help="write JSON evidence to this path")
    args = parser.parse_args()
    payload, failures = run_suite(mutate=args.mutate)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    print(text, end="")
    if failures:
        if payload.get("missing_source_anchors"):
            print("formal source anchors missing; treat this as a model/code synchronization error", file=sys.stderr)
        print(f"formal harness expectation failures: {failures}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
