# F07 R-01/R-02 — matriz adversarial desta remediação

IDs A01–E16 são locais desta rodada e foram definidos antes da implementação. Não há associação inventada à matriz independente ausente. A especificação completa por cenário (estado inicial, premissas, operação, evidência, orçamento, bloqueio, teste, resultado e limites) está em [verification.json](bk-019-f07-r01-r02-verification.json).

Premissa comum: base legítima fixa, cadeia completa e posição atual retida independentemente do banco e do rollback do journal; um conjunto exclusivo de writers. Arquivos locais são simulação, sem certificação de WORM. Resultados sobrepostos não devem ser somados como testes independentes.

Gasto potencial é conservado pelo hold institucional integral; não há reserva com custo inventado. Um resultado preparado não afirma commit. C18 viola deliberadamente a premissa de retenção independente e demonstra o limite, sem aprovar a garantia.

| ID | Estado/operação e resultado esperado | Draws observados | Bloqueio | Teste / execução | Estado principal |
| --- | --- | --- | --- | --- | --- |
| A01 | H consecutivo entre instituições — Avanços válidos sem repin, composição exata | 4 mecanismos / 11 chamadas de sampler no teste agregado | nenhum | [test_A01_A02_A04_A05_C04_sequential_fixed_base](../backend/tests/test_f07_remediation.py#L87); 1/1 casos referidos aprovados | RESOLVED |
| A02 | H e F na mesma coorte — Avanços válidos sem repin, composição exata | 4 mecanismos / 11 chamadas de sampler no teste agregado | nenhum | [test_A01_A02_A04_A05_C04_sequential_fixed_base](../backend/tests/test_f07_remediation.py#L87); 1/1 casos referidos aprovados | RESOLVED |
| A03 | H/F/T no teto exato, T com contexto F05 isolado — Produto H*F*T igual ao teto P2; 3 releases | 3 mecanismos / 10 chamadas | nenhum | [test_A03_D02_D18_exact_HFT_ceiling_with_real_thematic_context](../backend/tests/test_f07_remediation.py#L112); 1/1 casos referidos aprovados | RESOLVED |
| A04 | Períodos cohort distintos elegíveis — Avanços válidos sem repin, composição exata | 4 mecanismos / 11 chamadas de sampler no teste agregado | nenhum | [test_A01_A02_A04_A05_C04_sequential_fixed_base](../backend/tests/test_f07_remediation.py#L87); 1/1 casos referidos aprovados | RESOLVED |
| A05 | Repetição de publicação existente — Mesmo snapshot, nenhum novo evento | 1 mecanismo / 3 chamadas iniciais; retry 0 | nenhum | [test_B10_commit_response_loss_is_idempotent](../backend/tests/test_f07_remediation.py#L289); 1/1 casos referidos aprovados | RESOLVED |
| A06 | Mesma chave em processos independentes — Uma execução por chave; espera PostgreSQL observada até commit | 3 chamadas; retry/espera sem draw | nenhum | [test_A06_A07_D01_D13_independent_processes[same]](../backend/tests/test_f07_remediation.py#L655); [test_process_wait_observed_until_first_transaction_commits](../backend/tests/test_f07_remediation.py#L1064); 3/3 casos referidos aprovados | RESOLVED |
| A07 | Instituições distintas em processos independentes — Uma execução por chave; espera PostgreSQL observada até commit | 6 chamadas; retry/espera sem draw | nenhum | [test_A06_A07_D01_D13_independent_processes[different]](../backend/tests/test_f07_remediation.py#L655); [test_process_wait_observed_until_first_transaction_commits](../backend/tests/test_f07_remediation.py#L1064); 3/3 casos referidos aprovados | RESOLVED |
| A08 | Lote analytics_cohorts — Duas instituições confirmadas sem repin | 2 mecanismos / 6 chamadas | nenhum | [test_A08_batch_command_without_repin](../backend/tests/test_f07_remediation.py#L694); 1/1 casos referidos aprovados | RESOLVED |
| A09 | Continuação após reinício de processo — Segundo processo valida histórico atual e publica outra instituição | 3 chamadas por processo; total 6 | nenhum | [test_A09_restart_preserves_external_continuity](../backend/tests/test_f07_remediation.py#L701); 1/1 casos referidos aprovados | RESOLVED |
| A10 | Recuperação após avanços pós-base — Payload/timestamp/release originais, sem inputs privados | 6 chamadas iniciais; recuperação 0 | nenhum após recuperação | [test_A10_D11_D12_recovery_uses_postbase_result_no_inputs_or_rng](../backend/tests/test_f07_remediation.py#L528); 1/1 casos referidos aprovados | RESOLVED |
| B01 | Falha antes da intent — Sem evento, retry posterior pode publicar | 0 antes da falha; 3 no retry autorizado | nenhum | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[before]](../backend/tests/test_f07_remediation.py#L156); 1/1 casos referidos aprovados | RESOLVED |
| B02 | Append parcial — Sem RNG; arquivos preservados inválidos bloqueiam todos | 0 | global | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[partial]](../backend/tests/test_f07_remediation.py#L156); 1/1 casos referidos aprovados | RESOLVED |
| B03 | Fsync/receipt de resultado incerto — Sem RNG; tails inconsistentes globais; intent completa nunca libera chave | 0 na tentativa; outra instituição só após evidência completa | global ou instituição, conforme tails | [test_B03_uncertain_fsync_blocks_before_sampler](../backend/tests/test_f07_remediation.py#L260); 2/2 casos referidos aprovados | RESOLVED |
| B04 | Abort após intent antes do RNG — Rollback local não libera chave; outra instituição íntegra continua | 0 chamadas na tentativa; 0 em retries bloqueados; outra instituição 3 | instituição | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[input]](../backend/tests/test_f07_remediation.py#L156); [test_actual_process_death_keeps_key_and_budget_consumed[intent]](../backend/tests/test_f07_remediation.py#L1163); 2/2 casos referidos aprovados | RESOLVED |
| B05 | Falha durante vetor — Rollback local não libera chave; outra instituição íntegra continua | 2 chamadas na tentativa; 0 em retries bloqueados; outra instituição 3 | instituição | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[cell]](../backend/tests/test_f07_remediation.py#L156); 1/1 casos referidos aprovados | RESOLVED |
| B06 | Falha após RNG antes da release — Rollback local não libera chave; outra instituição íntegra continua | 3 chamadas na tentativa; 0 em retries bloqueados; outra instituição 3 | instituição | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[after]](../backend/tests/test_f07_remediation.py#L156); 1/1 casos referidos aprovados | RESOLVED |
| B07 | Falha de snapshot — Rollback local não libera chave; outra instituição íntegra continua | 3 chamadas na tentativa; 0 em retries bloqueados; outra instituição 3 | instituição | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[snapshot]](../backend/tests/test_f07_remediation.py#L156); 1/1 casos referidos aprovados | RESOLVED |
| B08 | Rollback por revalidação de gate/perfil/contexto T — Intent preservada, release/snapshot ausentes, domínio bloqueado | H: 3; T: 5; retry bloqueado 0 | instituição | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[gate]](../backend/tests/test_f07_remediation.py#L156); [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[profile]](../backend/tests/test_f07_remediation.py#L156); [test_B08_thematic_revalidation_rollback_consumes_key](../backend/tests/test_f07_remediation.py#L999); 3/3 casos referidos aprovados | RESOLVED |
| B09 | Falha temporária PostgreSQL/commit — Rollback real mantém prepared/intent e quarentena | 3 iniciais; retry 0 | instituição | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[database]](../backend/tests/test_f07_remediation.py#L156); [test_B09_B10_commit_boundary_uncertain_result[False]](../backend/tests/test_f07_remediation.py#L973); 2/2 casos referidos aprovados | RESOLVED |
| B10 | Commit efetivo com confirmação perdida — DB confirmado, retry idempotente apesar de exceção ao chamador | 3 iniciais, retry 0, outra instituição 3 | nenhum | [test_B09_B10_commit_boundary_uncertain_result[True]](../backend/tests/test_f07_remediation.py#L973); 1/1 casos referidos aprovados | RESOLVED |
| B11 | Fronteira de resultado preparado e commit — Prepared não significa commit; ausência posterior bloqueia instituição | 3 antes do rollback; retry 0 | instituição | [test_B11_prepared_result_survives_rollback_before_commit](../backend/tests/test_f07_remediation.py#L296); [test_actual_process_death_keeps_key_and_budget_consumed[prepared]](../backend/tests/test_f07_remediation.py#L1163); 2/2 casos referidos aprovados | RESOLVED |
| B12 | Retentativas nos estados relevantes — Nenhum novo RNG para ambiguidade; bloqueio global se tails inválidos | Conforme fase; retries bloqueados 0 | instituição ou global | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds](../backend/tests/test_f07_remediation.py#L156); 11/11 casos referidos aprovados | RESOLVED |
| B13 | Outra instituição após intent ambígua — Independência institucional permite continuação com protocolo íntegro | 0 na tentativa abortada; outra instituição 3 | somente instituição afetada | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[input]](../backend/tests/test_f07_remediation.py#L156); 1/1 casos referidos aprovados | RESOLVED |
| B14 | Outra família com orçamento compartilhado — Outra família bloqueada integralmente, sem supor saldo | 0 em todas as tentativas bloqueadas | instituição | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[input]](../backend/tests/test_f07_remediation.py#L156); 1/1 casos referidos aprovados | RESOLVED |
| B15 | Outro período da instituição ambígua — Bloqueio conservador também em outro mês; v4 não é esquecido | 0 no outro período | instituição | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[input]](../backend/tests/test_f07_remediation.py#L156); 1/1 casos referidos aprovados | RESOLVED |
| B16 | Reconciliação/validação repetida — Mesmos achados, nenhum write externo/DB ou liberação | 0 | instituição | [test_B16_validation_repeated_is_readonly_and_does_not_clear](../backend/tests/test_f07_remediation.py#L1036); 1/1 casos referidos aprovados | RESOLVED |
| B17 | RV1/F-01: auditoria concorrente aguarda o writer e lê snapshot pós-commit; controle negativo reproduz falha antiga e snapshot obsoleto | H: 3 samplers, uma release/custo; auditoria 0 | sem quarentena por contenção resolvida; ambiguidade real continua bloqueada | [regressão RV1](../backend/tests/test_f07_rv1.py); 20/20 casos focalizados aprovados nesta rodada; ver seção abaixo | RV1 REMEDIATED — revisão focal pendente |
| B18 | v4 não obtém reserva — Nenhuma intent nem ruído | 0 | nenhum | [test_B18_v4_no_reservation_no_intent](../backend/tests/test_f07_remediation.py#L314); 1/1 casos referidos aprovados | RESOLVED |
| C01 | Banco anterior à release, evidência atual — Nenhum redraw após perda; probe DELETE e clone pg_restore distinguidos | 3 iniciais; retry 0 | instituição | [test_C01_D04_D15_lost_release_quarantines_tenant_not_installation](../backend/tests/test_f07_remediation.py#L431); [test_C01_real_pg_dump_restore_keeps_authority_current](../backend/tests/test_f07_remediation.py#L719); 2/2 casos referidos aprovados | RESOLVED |
| C02 | Banco anterior ao checkpoint-base — Ausência de release da base bloqueia a instituição | 0 no probe; base sintética pré-provisionada | instituição | [test_restore_old_database_detected_and_publication_blocked](../backend/tests/test_f07_ledger.py#L147); 1/1 casos referidos aprovados | RESOLVED |
| C03 | Base antiga sem sufixo obrigatório — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[joint_journal_db]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| C04 | Base antiga com cadeia completa — Base continua válida; sufixo completo obrigatório | 4 mecanismos / 11 chamadas no teste agregado | nenhum | [test_A01_A02_A04_A05_C04_sequential_fixed_base](../backend/tests/test_f07_remediation.py#L87); 1/1 casos referidos aprovados | RESOLVED |
| C05 | Journal removido — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[missing]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| C06 | Linha truncada — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[partial]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| C07 | Sufixo de linhas completas removido — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[suffix]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| C08 | Journal reduzido ao cabeçalho — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[header_only]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| C09 | Evento intermediário removido — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[middle]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| C10 | Eventos reordenados — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[reorder]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| C11 | Evento/sequência duplicados — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[duplicate]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| C12 | Journal/instalação de outra identidade — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[identity]](../backend/tests/test_f07_remediation.py#L368); [test_C03_C17_global_corruption_never_localized[installation]](../backend/tests/test_f07_remediation.py#L368); 2/2 casos referidos aprovados | RESOLVED |
| C13 | Digest/base/sequência divergentes — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[digest]](../backend/tests/test_f07_remediation.py#L368); [test_C03_C17_global_corruption_never_localized[base]](../backend/tests/test_f07_remediation.py#L368); [test_C03_C17_global_corruption_never_localized[sequence]](../backend/tests/test_f07_remediation.py#L368); 3/3 casos referidos aprovados | RESOLVED |
| C14 | Release alterada sob mesma chave — Fingerprint divergente bloqueia globalmente, mesmo outra instituição | 3 iniciais; tentativa subsequente 0 | global | [test_C14_same_key_changed_content_is_not_original](../backend/tests/test_f07_remediation.py#L449); 1/1 casos referidos aprovados | RESOLVED |
| C15 | Release pós-base sem resultado verificável — Com intent conhecida: quarentena institucional; sem origem: global | Primeiro caso 3; nova família 0; extra sem origem 0 | instituição se alcance conhecido; global sem origem | [test_C15_release_with_only_intent_never_authorizes_same_tenant](../backend/tests/test_f07_remediation.py#L465); [test_unproven_extra_release_blocks_globally](../backend/tests/test_f07_remediation.py#L884); 2/2 casos referidos aprovados | RESOLVED |
| C16 | Armazenamento indisponível/incompleto — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[position_missing]](../backend/tests/test_f07_remediation.py#L368); [test_C03_C17_global_corruption_never_localized[position_partial]](../backend/tests/test_f07_remediation.py#L368); [test_C03_C17_global_corruption_never_localized[position_old]](../backend/tests/test_f07_remediation.py#L368); 3/3 casos referidos aprovados | RESOLVED |
| C17 | DB+journal antigos, posição atual preservada — Protocolo inválido não pode ser convertido em quarentena localizada | 3 iniciais; tentativa subsequente 0 | global | [test_C03_C17_global_corruption_never_localized[joint_journal_db]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| C18 | Rollback de todas as fontes sem testemunho — Demonstrar honestamente a não detecção | 6 chamadas: segundo mecanismo POSSÍVEL | não detectável | [test_C18_all_sources_rollback_is_undetectable_external_dependency](../backend/tests/test_f07_remediation.py#L480); 1/1 casos referidos aprovados | EXTERNAL OPERATIONAL DEPENDENCY |
| D01 | Instituições simultâneas — Duas chaves, dois commits e cadeia válida | 6 chamadas | nenhum | [test_A06_A07_D01_D13_independent_processes[different]](../backend/tests/test_f07_remediation.py#L655); 1/1 casos referidos aprovados | RESOLVED |
| D02 | H/F/T compartilhando coorte — Composição racional exata, não soma/float | 10 chamadas | nenhum | [test_A03_D02_D18_exact_HFT_ceiling_with_real_thematic_context](../backend/tests/test_f07_remediation.py#L112); 1/1 casos referidos aprovados | RESOLVED |
| D03 | Cobertura conservadora v4 — Histórico v4 universal/unknown bloqueante, não some por mês | 0; teste contábil | instituição | [test_v1_known_universal_coverage_unknown_is_blocker](../backend/tests/test_cohort_accounting.py#L58); 1/1 casos referidos aprovados | RESOLVED |
| D04 | Release antes contabilizada desaparece — Hold institucional conserva gasto perdido | 3 antes da perda; retry 0 | instituição | [test_C01_D04_D15_lost_release_quarantines_tenant_not_installation](../backend/tests/test_f07_remediation.py#L431); 1/1 casos referidos aprovados | RESOLVED |
| D05 | Gasto potencial preservado sem release — Sem entidade sintética: domínio inteiro bloqueado | 0; outra instituição 3 | instituição | [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[input]](../backend/tests/test_f07_remediation.py#L156); 1/1 casos referidos aprovados | RESOLVED |
| D06 | Intent e release reconciliadas uma única cobrança — Uma release por chave; intent/resultado não multiplicam custo local | 4 mecanismos / 11 chamadas no teste agregado | nenhum | [test_A01_A02_A04_A05_C04_sequential_fixed_base](../backend/tests/test_f07_remediation.py#L87); 1/1 casos referidos aprovados | RESOLVED |
| D07 | Intent v1 sem perfil/custo — Claims originais copiadas sem perfil atual retrospectivo; instituição bloqueada | 0 na instituição; outra 3 | instituição | [test_D07_legacy_unknown_cost_is_carried_without_invention](../backend/tests/test_f07_remediation.py#L495); 1/1 casos referidos aprovados | RESOLVED |
| D08 | Cohort sobre histórico v4 incompatível — Nenhum draw cohort | v4: 8 chamadas; cohort: 0 | instituição | [test_v4_sequential_and_both_history_barriers](../backend/tests/test_f07_remediation.py#L329); 1/1 casos referidos aprovados | RESOLVED |
| D09 | v4 sobre histórico cohort — Nenhuma reserva/intent/draw v4 | cohort: 3; v4: 0 | instituição | [test_D09_cohort_history_blocks_v4_without_consuming_intent](../backend/tests/test_f07_remediation.py#L928); 1/1 casos referidos aprovados | RESOLVED |
| D10 | Perfil/versão não reinicia chave ou orçamento — Mesma coorte/perfil histórico conservados; sem namespace novo | 0; contabilidade, mais regressões de retry | instituição | [test_duplicate_profile_change_and_unchanged_ceiling](../backend/tests/test_cohort_accounting.py#L116); 1/1 casos referidos aprovados | RESOLVED |
| D11 | Snapshot perdido, release/proveniência preservadas — Payload, versão, timestamp e release originais | 0 na recuperação | nenhum após recuperação | [test_A10_D11_D12_recovery_uses_postbase_result_no_inputs_or_rng](../backend/tests/test_f07_remediation.py#L528); 1/1 casos referidos aprovados | RESOLVED |
| D12 | Recuperação determinística sem inputs/RNG — Payload, versão, timestamp e release originais | 0 na recuperação | nenhum após recuperação | [test_A10_D11_D12_recovery_uses_postbase_result_no_inputs_or_rng](../backend/tests/test_f07_remediation.py#L528); 1/1 casos referidos aprovados | RESOLVED |
| D13 | Recuperação repetida e concorrente — Mesmo snapshot, uma reconstrução, ledger preservado | 0 na recuperação | nenhum após recuperação | [test_A06_A07_D01_D13_independent_processes[recover]](../backend/tests/test_f07_remediation.py#L655); [test_concurrent_recovery_and_publication_never_redraw](../backend/tests/test_f07_ledger.py#L199); 2/2 casos referidos aprovados | RESOLVED |
| D14 | Snapshot v4 perdido sem material — Recusa explícita; release e gasto permanecem | 4 iniciais; recuperação 0 | instituição | [test_D14_v4_missing_snapshot_unrecoverable](../backend/tests/test_f07_remediation.py#L944); 1/1 casos referidos aprovados | RESOLVED |
| D15 | Falha localizada não bloqueia outra instituição — Outra instituição pode avançar; auditoria global ainda reporta pendência | 3 iniciais; nova instituição 3 | somente instituição afetada | [test_C01_D04_D15_lost_release_quarantines_tenant_not_installation](../backend/tests/test_f07_remediation.py#L431); 1/1 casos referidos aprovados | RESOLVED |
| D16 | Corrupção global permanece global — Sem localização baseada em evidência incompleta | 3 iniciais; após corrupção 0 | global | [test_C03_C17_global_corruption_never_localized[header_only]](../backend/tests/test_f07_remediation.py#L368); 1/1 casos referidos aprovados | RESOLVED |
| D17 | Remoção de intent/fabricação de nova base — Cadeia/base/posição divergentes recusadas; candidato não altera autoridade | 0 depois da adulteração | global | [test_C03_C17_global_corruption_never_localized[middle]](../backend/tests/test_f07_remediation.py#L368); [test_C03_C17_global_corruption_never_localized[base]](../backend/tests/test_f07_remediation.py#L368); [test_E09_E10_audit_readonly_export_never_repins](../backend/tests/test_f07_remediation.py#L561); 3/3 casos referidos aprovados | RESOLVED |
| D18 | Teto exato e gasto potencial — Exatidão racional; ambiguidade bloqueia domínio sem estimar saldo | H/F/T 10; domínio ambíguo 0 | instituição | [test_A03_D02_D18_exact_HFT_ceiling_with_real_thematic_context](../backend/tests/test_f07_remediation.py#L112); [test_B01_B09_B12_B14_B15_ambiguity_never_refunds[input]](../backend/tests/test_f07_remediation.py#L156); 2/2 casos referidos aprovados | RESOLVED |
| E01 | Gates/perfis continuam fechados — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_production_gate_cannot_be_overridden_by_profile_alone](../backend/tests/test_cohort_publication.py#L196); 1/1 casos referidos aprovados | RESOLVED |
| E02 | W=7 e elegibilidade temporal — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_elapsed_window_utc_year_and_offset_boundaries](../backend/tests/test_cohort_inputs.py#L265); 2/2 casos referidos aprovados | RESOLVED |
| E03 | P2 e L1=60 intactos — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_A03_D02_D18_exact_HFT_ceiling_with_real_thematic_context](../backend/tests/test_f07_remediation.py#L112); 1/1 casos referidos aprovados | RESOLVED |
| E04 | Certificação F05 intacta — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [suite](../backend/tests/test_f05_contract_alignment.py#L1); 36/36 casos referidos aprovados | RESOLVED |
| E05 | Retenção/coverage/ownership intactos — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [suite](../backend/tests/test_f05_retention.py#L1); 13/13 casos referidos aprovados | RESOLVED |
| E06 | UUIDs/migrations F06 intactos — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [suite](../backend/tests/test_f06_public_identifiers.py#L1); 23/23 casos referidos aprovados | RESOLVED |
| E07 | Nenhum writer alternativo sem guarda — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_missing_anchor_is_before_any_rng](../backend/tests/test_f07_remediation.py#L963); 1/1 casos referidos aprovados | RESOLVED |
| E08 | GET/HEAD sem escrita/recovery — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_v5_reader_no_business_writes_and_cross_tenant](../backend/tests/test_cohort_publication.py#L214); 2/2 casos referidos aprovados | RESOLVED |
| E09 | Auditoria read-only — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_E09_E10_audit_readonly_export_never_repins](../backend/tests/test_f07_remediation.py#L561); 1/1 casos referidos aprovados | RESOLVED |
| E10 | Candidato não sobrescreve autoridade — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_E09_E10_audit_readonly_export_never_repins](../backend/tests/test_f07_remediation.py#L561); 1/1 casos referidos aprovados | RESOLVED |
| E11 | Recuperação não cria release nem consulta inputs — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_A10_D11_D12_recovery_uses_postbase_result_no_inputs_or_rng](../backend/tests/test_f07_remediation.py#L528); 1/1 casos referidos aprovados | RESOLVED |
| E12 | BK-016 v1 continua retirado — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_retired_namespace_methods_aliases_schema_and_no_queries](../backend/tests/test_f07_operations.py#L46); 1/1 casos referidos aprovados | RESOLVED |
| E13 | Comandos/exit codes/eventos coerentes — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [suite](../backend/tests/test_f07_operations.py#L1); 15/15 casos referidos aprovados | RESOLVED |
| E14 | Logs sem vetores/conteúdo/segredos — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_audit_command_no_external_anchor_nonzero_sanitized](../backend/tests/test_f07_ledger.py#L234); 1/1 casos referidos aprovados | RESOLVED |
| E15 | Ordem de locks F05/v4/T/cleanup/recovery — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_publication_fence_respects_retention_lock_order](../backend/tests/test_f07_ledger.py#L398); 1/1 casos referidos aprovados | RESOLVED |
| E16 | Compatibilidade e formatos antigos seguros — Contrato preservado, conforme asserções do teste e revisão do diff | Conforme fixture; leitores/auditoria/recovery/recusa: 0 | conforme contrato original | [test_E16_legacy_diagnostics_no_new_publication](../backend/tests/test_f07_remediation.py#L896); 2/2 casos referidos aprovados | RESOLVED |

Escopo real dos ensaios de restore: C01 inclui pg_dump/pg_restore em clone descartável; a perda por DELETE privilegiado é outro probe. C18 usa perda privilegiada de rows e replay dos arquivos para modelar rollback conjunto; não é restore físico do armazenamento externo. Ensaios reais de proteção contra rollback, credenciais, topologia e failover permanecem pendentes.

As fases B01–B09 registram chamadas do sampler no ponto da falha; aborts durante o vetor contam chamadas iniciadas, não vetores completos. Nas publicações H/F/T bem sucedidas são 3/2/5 chamadas por execução, respectivamente.

## Conferência final das evidências

Conferidos os SHA-256 dos logs/XMLs originais e os resultados dos dois casos de
morte real: `intent` e `prepared`, ambos PASS, com 0 e 3 chamadas ao sampler antes
do encerramento e zero nas retentativas bloqueadas. Nenhuma execução foi somada
novamente. As contagens referidas por cenário continuam sobrepostas.

Os processos e PostgreSQL foram reais; sampler e armazenamento confiável são
simulados. O pg_dump/pg_restore ocorreu em clone descartável real. Perda por DELETE
privilegiado e replay conjunto de arquivos permanecem identificados como probes,
sem equivalência a restore físico de armazenamento confiável. As dependências
externas e o limite C18 não mudaram de status. A conferência de encerramento está
registrada em `final_consolidation` no verification.json.


## B17 — RV1/F-01

Esta seção substitui a conclusão anterior de B17. As demais linhas e o
`bk-019-f07-r01-r02-verification.json` conservam evidência histórica R-01/R-02;
não representam execuções novas. O teste antigo
`test_process_wait_observed_until_first_transaction_commits` exercita dois writers
e uma chamada interna de diagnóstico durante a intent; não cobria a contenção do
comando de auditoria. Evidência atual: [relatório RV1](bk-019-f07-rv1-remediation-report.md)
e [verification RV1](bk-019-f07-rv1-verification.json).

Defeito reproduzido ANTES do patch, PostgreSQL 18.6, conexões/processos distintos,
journal/posição temporários e barreiras por pipes (2 casos aprovados enquanto
reproduções de falha, não enquanto correções):

1. Writer retém `1900701`, persiste intent/receipt, faz 3 samplers H e pausa antes
   de `record_result`. Auditoria antiga lê ledger com 0 releases, obtém arquivo;
   writer retomado falha imediatamente com `ExternalEvidenceError`, faz rollback,
   fica sem release e com intent externa pendente/quarentena institucional.
2. Writer pausa após append+fsync da intent, antes do receipt, ainda com arquivos
   retidos. Auditoria antiga produz `external_evidence_invalid`; writer retomado
   termina normalmente, e a evidência final é íntegra. Era um finding transitório falso.

Ordem anterior: writer = Institution → cobertura → PostgreSQL `1900701` → arquivos;
auditoria = snapshot RR → ledger → arquivos, sem serialização PostgreSQL.
Ordem corrigida: auditoria obtém `1900701` de sessão em transação READ ONLY curta,
termina essa transação e só então abre REPEATABLE READ READ ONLY; ledger → journal
→ posição; termina leitura e libera sessão em `finally`. Não adquire Institution
ou cobertura depois do global. Nenhum arquivo é retido enquanto espera PostgreSQL.

Snapshot: o controle negativo `stale` usa `pg_advisory_xact_lock` dentro de RR e
observa **0 releases após o commit**, com falso finding institucional. A sequência
corrigida observa **1 release**, `findings={}`, `v2_position_compared` e `completed`
nas pausas `before_intent`, `partial_intent` e `before_result`. `pg_locks` comprova
que o auditor esteve aguardando a chave, e a visão do processo coordenador antes
do commit era 0. O teste falha se a leitura continuar anterior ao commit.

Execução focalizada: **20 passed, 0 failures/errors/skips**, 88,46 s. Inclui as duas
reproduções antigas por substituição somente no processo filho, três regressões
pós-commit, controle de snapshot obsoleto, timeout, duas auditorias/writer com e sem
exceção, rollback/kill writer/kill auditor, lote e auditorias repetidas, arquivo fora
do protocolo, recusa de transações externas, dois cancelamentos SQL e três falhas
com reutilização da conexão. Processos reais usam pipes e espera observada no banco;
a proteção READ ONLY recusa UPDATE com SQLSTATE 25006. A suíte backend completa
desta rodada também passou: **2918 passed**, 1 integração Redis desmarcada, 0
failures/errors/skips, 893,44 s; inclui 136 casos F07 (83 protocolo, 18 ledger, 15
operações, 20 RV1). Não somar contagens sobrepostas. O relatório discrimina os erros
de preparação e a falha corrigida no teste de leitura sob lock Windows.

Timeout advisory: 5000 ms por padrão, configurável 1..60000 ms; erro operacional
`concurrency`, exit não zero, sem findings fabricados ou mutação/quarentena.
Contenção no arquivo por holder fora do protocolo conserva a recusa imediata e o
finding fail-closed anterior; não se implementou timeout/retry no arquivo.
Rollback/queda reais mantêm intent/resultados externos, release ausente e quarentena;
retentativa recusada sem draw. Corrupção real segue nas regressões R-01/R-02.

Limites: conexão direta/pool de sessão; não suporta pool de transação. Sem limite
agregado de duração da auditoria; limites SQL são por statement/lock, e capacidade,
I/O, frequência, rede e armazenamento confiável ainda exigem validação operacional.
Nenhum gate foi aberto. Aprovação técnica independente desta correção permanece pendente.
