# F07 — matriz adversarial provisória

**A matriz §22 original não foi localizada.** Nenhum ID abaixo é atribuído à pré-análise. Os IDs P-F07 são locais e rastreiam somente o briefing vinculante. A reconciliação dos identificadores e critérios originais continua pendente.

A [versão JSON](bk-019-f07-adversarial-matrix.json) contém ameaça, pré-condição, componente, propriedade, teste existente/novo, resultado, quantidade de casos executados, evidência e limitação por cenário. “Aprovado” significa execução atual de ensaio/teste sintético; não comprova infraestrutura ou operação real. Testes parametrizados são contados separadamente.

| ID local (original: indisponível) | Componente / ameaça | Propriedade e teste | Resultado |
| --- | --- | --- | --- |
| P-F07-01 | BK-016: Explorar sequência pela v1 | 404 uniforme sem queries/redirect/schema; `test_retired_namespace_methods_aliases_schema_and_no_queries` | aprovado em PostgreSQL descartável (1) |
| P-F07-02 | BK-016: Perder credenciais/sessões/histórico | v2 preserva história/renovação/Feedback; `test_actual_retirement_existing_credentials_sessions_history_and_feedback` | aprovado em PostgreSQL descartável (1) |
| P-F07-03 | BK-016: Reexpor PK em v2 | Somente UUIDv4; `test_A02_A03_intra_turn_interleaving` | aprovado em PostgreSQL descartável (2) |
| P-F07-04 | BK-016: Cruzar tenant ou identidade | Lookup escopado e erros uniformes; `test_identity_scoped_before_lookup_for_reads_and_writes` | aprovado em PostgreSQL descartável (4) |
| P-F07-05 | BK-016: Retornar ID inteiro após retirada | v1 ausente no URLconf real; `test_G06_legacy_routes_retired_in_F07` | aprovado em PostgreSQL descartável (1) |
| P-F07-06 | BK-016: OpenAPI inseguro | UUID, segurança sessão e credential exchange; `test_integration_schema_contract_and_channel_security` | aprovado em PostgreSQL descartável (1) |
| P-F07-07 | Preparação: Omitir tenants inativos/sem tráfego | Mesmos dois escopos para todas; `test_all_institutions_including_inactive_idempotent_and_verify_read_only` | aprovado em PostgreSQL descartável (1) |
| P-F07-08 | Preparação: Alterar deadlines por retry | Idempotência byte a byte dos registros; `test_all_institutions_including_inactive_idempotent_and_verify_read_only` | aprovado em PostgreSQL descartável (1) |
| P-F07-09 | Preparação: Duplicar sob concorrência | Dois escopos únicos, prazos preservados; `test_preparation_concurrent_preserves_deadlines` | aprovado em PostgreSQL descartável (1) |
| P-F07-10 | Preparação: Parar frota por um tenant | Continuar demais e exit não zero; `test_preparation_partial_failure_continues_and_sanitizes` | aprovado em PostgreSQL descartável (1) |
| P-F07-11 | Preparação: Seleção temporal incorreta | Próxima coorte e fronteira exata; `test_utc_milestones_and_missed_deadline` | aprovado em PostgreSQL descartável (3) |
| P-F07-12 | Preparação: Preparar retroativamente | Falha sem escrita; futura coorte continua; `test_utc_milestones_and_missed_deadline` | aprovado em PostgreSQL descartável (3) |
| P-F07-13 | Preparação: Verify criar evidência ausente | Falha sem mudança persistida; `test_verify_missing_does_not_prepare` | aprovado em PostgreSQL descartável (1) |
| P-F07-14 | Preparação: Verify executar escrita acidental | PostgreSQL READ ONLY impede escrita; `test_verify_is_enforced_read_only_by_postgresql` | aprovado em PostgreSQL descartável (1) |
| P-F07-15 | Preparação: Argumentos ambíguos | Recusa inclusive call_command; `test_preparation_ambiguous_arguments_rejected` | aprovado em PostgreSQL descartável (4) |
| P-F07-16 | Cleanup: Publicar v4 por engano | Sem snapshots/cobrança/publicação; `test_cleanup_only_never_calls_publication` | aprovado em PostgreSQL descartável (1) |
| P-F07-17 | Cleanup: Configuração incompatível liberar efeito lateral | Falha e nenhuma publicação; `test_cleanup_incompatible_configuration_never_publishes` | aprovado em PostgreSQL descartável (1) |
| P-F07-18 | Cleanup: Mascarar falha parcial | Outra limpa; exit1; dados privados ausentes; `test_cleanup_partial_failure_continues_without_publication` | aprovado em PostgreSQL descartável (1) |
| P-F07-19 | Cleanup: Repetir e exceder efeito | Contagem confirmada e retry idempotente UTC; `test_cleanup_command_reports_exact_committed_counts_and_utc` | aprovado em PostgreSQL descartável (1) |
| P-F07-20 | Cleanup: Deletar sem invalidar cobertura | Rollback atômico; `test_cleanup_failure_rolls_back_new_deadline_and_deletion` | aprovado em PostgreSQL descartável (1) |
| P-F07-21 | Cleanup: Extender prazo expirado | Expiração monotônica; `test_ten_day_expiry_survives_increase_and_fresh_execution_without_cleanup` | aprovado em PostgreSQL descartável (1) |
| P-F07-22 | Cleanup: Apagar marca de coorte seguinte | Correção HIGH F05 preservada; `test_three_consecutive_consuming_cohorts` | aprovado em PostgreSQL descartável (1) |
| P-F07-23 | Cleanup: Corrida captura/publicação/limpeza | Ownership e locks preservam contribuição; `test_owned_publication_cleanup_capture_race_and_retry` | aprovado em PostgreSQL descartável (1) |
| P-F07-24 | Ledger: Auditoria escrever/ignorar snapshot perdido | SELECTs e achado correto; `test_audit_read_only_detects_missing_snapshot` | aprovado em PostgreSQL descartável (1) |
| P-F07-25 | Ledger: Custo/células adulterados | Achado de release inválida; `test_corrupt_protected_cells_and_ledger_cost_detected` | aprovado em PostgreSQL descartável (1) |
| P-F07-26 | Ledger: Desativar append-only | Triggers proíbem mutação; `test_database_append_only` | aprovado em PostgreSQL descartável (6) |
| P-F07-27 | Ledger: Cobrança duplicada concorrente | Uma amostra por célula/uma release; `test_concurrent_same_family_one_sampling_and_charge` | aprovado em PostgreSQL descartável (1) |
| P-F07-28 | Ledger: Perfil elevar orçamento retroativamente | Reserva/teto preservados; `test_duplicate_profile_change_and_unchanged_ceiling` | aprovado em PostgreSQL descartável (1) |
| P-F07-29 | Ledger: Perder isolamento no erro local | Outro tenant continua quando evidência externa compatível; `test_command_isolates_legacy_or_invalid_ledger` | aprovado em PostgreSQL descartável (2) |
| P-F07-30 | Recuperação: Redraw ou consulta privada | Payload/timestamp exatos; ledger inalterado; `test_recovery_exact_no_raw_inputs_redraw_or_accounting_change` | aprovado em PostgreSQL descartável (3) |
| P-F07-31 | Recuperação: Fabricar células | Falha sem refund/cobrança; `test_recovery_refuses_missing_cells_and_does_not_refund` | aprovado em PostgreSQL descartável (1) |
| P-F07-32 | Recuperação: Reconstruir sem proveniência original | Recusa evidência insuficiente; `test_recovery_requires_original_snapshot_evidence` | aprovado em PostgreSQL descartável (1) |
| P-F07-33 | Recuperação: Reconstruir mês nunca publicado | Falha sem criação; `test_recovery_refuses_unpublished_period` | aprovado em PostgreSQL descartável (1) |
| P-F07-34 | Recuperação: Repetir reconstrução | Mesmo registro sem overwrite; `test_recovery_exact_no_raw_inputs_redraw_or_accounting_change` | aprovado em PostgreSQL descartável (3) |
| P-F07-35 | Recuperação: Concorrer com publicação | Uma reconstrução; zero redraw/recharge; `test_concurrent_recovery_and_publication_never_redraw` | aprovado em PostgreSQL descartável (1) |
| P-F07-36 | Âncora: Confiar somente no banco | Recuperação bloqueada; `test_recovery_without_trusted_anchor_fails_closed` | aprovado em PostgreSQL descartável (1) |
| P-F07-37 | Âncora: Aceitar arquivo não autenticado | Publicação bloqueada antes do ruído; `test_external_anchor_digest_mismatch_and_missing_block_publication` | aprovado em PostgreSQL descartável (1) |
| P-F07-38 | Âncora: Restaurar banco antigo | Divergência detectada e publicação bloqueada; `test_restore_old_database_detected_and_publication_blocked` | aprovado em PostgreSQL descartável (1) |
| P-F07-39 | Âncora: Usar checkpoint como liberação permanente | Segundo draw precisa avanço externo; `test_external_checkpoint_is_single_head_not_a_permanent_unlock` | aprovado em PostgreSQL descartável (1) |
| P-F07-40 | Âncora: Crash depois de sorteio antes de commit | Intent fsync fica queimado; todas novas publicações bloqueadas; `test_draw_rollback_burns_external_intent_and_fences_all_new_publication` | aprovado em PostgreSQL descartável (1) |
| P-F07-41 | Âncora: Restore antes de avançar checkpoint | Intenção perdida detecta rollback mesmo com head coincidente; `test_restore_before_checkpoint_advance_still_fenced_by_external_intent` | aprovado em PostgreSQL descartável (1) |
| P-F07-42 | Âncora: Exportar candidato e sobrescrever aprovação | Exportação read-only e exclusive create; `test_audit_export_is_read_only_and_does_not_overwrite_anchor` | aprovado em PostgreSQL descartável (1) |
| P-F07-43 | Observabilidade: Vazar exceção privada em preparação | JSON UTC estável, partial, totais e sem segredo; `test_preparation_partial_failure_continues_and_sanitizes` | aprovado em PostgreSQL descartável (1) |
| P-F07-44 | Observabilidade: Ocultar ausência de reconciliação | Auditoria exit1 e findings sem células; `test_audit_command_no_external_anchor_nonzero_sanitized` | aprovado em PostgreSQL descartável (1) |
| P-F07-45 | Observabilidade: Vazar SQL/conteúdo no cleanup | Mensagem fixa e falha explícita; `test_cleanup_command_failure_has_nonzero_exit_and_sanitized_output` | aprovado em PostgreSQL descartável (1) |
| P-F07-46 | Transversal: Abrir gates/perfis | Todos fechados; `test_K01_unmocked_default_gates_remain_closed` | aprovado em PostgreSQL descartável (1) |
| P-F07-47 | Transversal: GET/HEAD causar cobrança/escrita | Read-only e isolamento; `test_v5_reader_no_business_writes_and_cross_tenant` | aprovado em PostgreSQL descartável (2) |
| P-F07-48 | Transversal: N1 atividade privada decidir disponibilidade | Estado operacional independente; `test_t_operational_availability_ignores_private_failures_and_marks` | aprovado em PostgreSQL descartável (1) |
| P-F07-49 | Transversal: Alterar H/F/T, P2 e L1=60 | Mecanismo e fórmulas preservados; `test_p2_exact_profile_ceiling_and_gate_formulas` | aprovado em PostgreSQL descartável (1) |
| P-F07-50 | Transversal: Alterar 60//k/cinco categorias | Bound T preservado; `test_t_fractional_units_distinct_categories_and_one_statement` | aprovado em PostgreSQL descartável (5) |
| P-F07-51 | Transversal: Alterar W=7 UTC | Janela e coortes disjuntas; `test_elapsed_window_utc_year_and_offset_boundaries` | aprovado em PostgreSQL descartável (2) |
| P-F07-52 | Transversal: Certificar F05 com evidência estrutural insuficiente | Gates independentes preservados; `test_T_G03_recomputed_proposal_and_declared_approvals_cannot_publish` | aprovado em PostgreSQL descartável (1) |
| P-F07-53 | Migrations: Backfill inválido ou interrupção | 0015–0017 preservadas; `test_A09_populated_empty_batched_interrupted_and_concurrent_backfill` | aprovado em PostgreSQL descartável (3) |
| P-F07-54 | Migrations: Rollback reabrir D10 | Guarda de reversão e imutabilidade; `test_A09_A10_database_uniqueness_null_version_immutability_and_rollback` | aprovado em PostgreSQL descartável (1) |
| P-F07-55 | Ledger: Deadlock entre v4/T e retenção | Institution → cobertura → ledger; sem ciclo PostgreSQL; `test_publication_fence_respects_retention_lock_order` | aprovado em PostgreSQL descartável (1) |
| P-F07-56 | BK-016: Cutover externo real | Requer evidência real independente; `procedimento humano/infra` | não executado: infraestrutura/humano (0) |
| P-F07-57 | Preparação: Scheduler e alertas reais | Requer evidência real independente; `procedimento humano/infra` | não executado: infraestrutura/humano (0) |
| P-F07-58 | Âncora: Backup/restore e journal realmente independentes | Requer evidência real independente; `procedimento humano/infra` | não executado: infraestrutura/humano (0) |
| P-F07-59 | Migrations: Capacidade/locks em clone representativo | Requer evidência real independente; `procedimento humano/infra` | não executado: infraestrutura/humano (0) |
| P-F07-60 | Transversal: Certificação humana/F08 | Requer evidência real independente; `procedimento humano/infra` | não executado: infraestrutura/humano (0) |

Limitações: fixtures de certificação e de autoridade externa são sintéticas. Os testes downstream F01–F06 usam autoridade externa simulada explicitamente; os testes F07 de ledger usam de fato o parser/pin, arquivos temporários, lock de arquivo e fsync. Nenhum backup/scheduler/alerta de produção foi configurado ou validado.
