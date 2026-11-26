# BK-020 — Fase C (T08) — relatório para revisão independente

## 1. Executive Summary

Implementado o management command operacional com `validate`, `prepare-corpus` e
`run`, guardas de banco/settings/storage, orçamento por chamada efetiva ao SDK,
preparação sintética idempotente, adapters para os contratos puros, relatórios
atômicos e interrupção segura. Nenhuma chamada paga ou baseline real foi realizada.
Não há aprovação humana independente atribuída a esta entrega.

Runner e guardas estão implementados e a execução controlada com SDK falso foi
comprovada. A suíte completa tem falhas ambientais/preexistentes fora da Fase C,
portanto não é apresentada como aprovada. O manual é [PHASE_C.md](PHASE_C.md).

## 2. Git Baseline

Branch `feat/bk-020-ai-evaluation`; HEAD inicial `77b5b05`.
Status inicial limpo, diff vazio e staging vazio. Foram executados exatamente
status short, branch atual, log -8, diff stat e diff cached name-status.
O log confirmou os commits das Fases A/B existentes. Não foi encontrado AGENTS.md
na raiz, ancestrais pertinentes ou subtree backend. Nenhuma alteração preexistente
precisou ser descartada ou incorporada. Não houve commit, staging ou operação remota.

## 3. Approved Decisions

D-21: teto explícito positivo, sem default global, reserva antes de cada create,
telemetria confiável separada de estimativas, reservas retidas em erro ambíguo,
retries limitadas e orçamentadas, regra inteira `10 * I > N`.

D-22: somente CLI manual, perfil exclusivo, PostgreSQL/pgvector dedicado,
identidade externa conferida contra servidor e marcador, role sem administração
ou ownership do banco, namespace e storage privados. Não há RBAC CLI novo.

D-08: métricas existentes chamadas sem alteração de suas fórmulas.
D-25: catálogo adversarial global, exclusão de evidência positiva e incidentes
fora dos denominadores semânticos. Dataset/schema/corpus preservados.

A pré-análise integral, Artefatos E/I/J/K integrais e o relatório independente da
Fase B não foram localizados no repositório. Aplicaram-se os contratos e cenários
fornecidos na solicitação e o código aprovado efetivo. Não se declara leitura de
artefatos indisponíveis. Materiais de testes B foram encontrados em scratchpad
externo; não substituem o relatório independente ausente.

## 4. Architecture

| Módulo | Responsabilidade |
|---|---|
| evaluation/corpus.py | Validação, catálogo, identidade, guardas e preparação limitada |
| evaluation/budget.py | Estimativas/reservas, SDK scoped e classificação de erros |
| evaluation/adapters.py | Identidades autorizadas, spans, ranking e sources |
| evaluation/runner.py | Seleção, orquestração síncrona e integração B |
| evaluation/reporting.py | Resumo, identidade Git e JSON atômico privado |
| config/settings/evaluation.py | Perfil explícito e storage de avaliação |

Reutilizados validation/schema/digests/extraction/spans/contracts/metrics/sources/
grounding/answerability da avaliação; processing/indexing/chunking/rag/generation
reais, sem editar os serviços. Sem app, models, migrations ou dependências novas.

Matriz inicial confirmada antes da implementação:

| Fronteira | Entrada real | Saída real | Adapter |
|---|---|---|---|
| Processamento | IDs Document/DocumentFile + generation | processed_text no Document | Serviço real + digest |
| Indexação | document_id + processing_attempt | Chunks no banco | Serviço real + identidade do conjunto |
| Retrieval | institution_id, assistant_id, query, limit | lista de Chunk com score | Ranking e spans verificados |
| RAG | Assistant, question, max_output_tokens | RAGResult | Observação interna e sources |
| Contexto | RAGSource.document_id/chunk_ids | IDs agrupados por documento | Resolução no índice; sem ranking fictício |
| Avaliadores | PreparedCase, Chunk, Source, Response | resultados puros | Funções existentes |

`Message.sources` foi inspecionado como contrato de persistência de conversas;
a avaliação usa RAGResult diretamente e não cria Message ou Conversation.

## 5. CLI

Interface `evaluate_rag`, preservando o parser standalone validate-only.
Novas opções: split (dev default), limit-cases, case-id repetível, max-tokens,
max-attempts (1 default, máximo 3), report, database-identity, institution-slug e
dry-run. Não há force, compare, judge, record-regression ou resume.
Exemplos operacionais completos em PHASE_C.md, sem teto pago arbitrário sugerido.

## 6. Environment Isolation

Perfil obrigatório `config.settings.evaluation`, flag específica e veto ao perfil
production. Banco e role com prefixos exclusivos, pin independente, endereço/porta
reais, OID, current_database/current_user/session_user e UUID no comentário do
PostgreSQL. pgvector e role sem privilégios/ownership verificados antes de efeitos.
FileSystemStorage local fora do repositório, com raiz própria de avaliação.

Advisory lock serializa CLIs no banco. Dados de negócio externos são recusados;
configuração global CaptureEpoch semeada por migrations não é corpus nem avaliação.
Todas as Institutions existentes precisam de namespace e conteúdo sintético
verificado. O runner fixa as identidades/digests aprovados do corpus 1.0.0 e dataset
2.0.0; recalcular hashes em outro manifest não autoriza novos dados. O validador
genérico A não foi restringido ou modificado. Não basta renomear um tenant. Shell, credenciais e ACLs ficam sob a
operação técnica futura. Não há suposição de produção real existente.

## 7. Prepare-corpus

Dez arquivos reais sintéticos TXT/PDF/DOCX são persistidos como DocumentFiles,
processados pelo serviço real, conferidos por digest e âncoras, e indexados
individualmente. A publicação Celery downstream fica suspensa apenas no escopo
síncrono da CLI. Não se chama indexação global.

O teste PostgreSQL conta dez processamentos/dez indexações; a segunda preparação
não duplica objetos, não reprocessa e não chama embeddings. Documento extra,
arquivo/texto/posição/vetor/modelo alterado são recusados antes de novas chamadas.
Nenhum dado ou índice incompatível é removido automaticamente.

## 8. Index Identity

Identidade: corpus version/digest, hashes dos arquivos e processed_texts, hash do
chunker, modelo/dimensões e hash dos textos de chunks. Índice persistido tem digest
por documento incluindo vetores lidos do PostgreSQL. O relatório inclui os digests
observados. Outra configuração recebe outra Institution por default; coexistência
foi testada sem apagar a variante anterior. PK nunca é ground truth permanente.

## 9. Retrieval Adapter

A busca diagnóstica real tem limit=20 e escopo explícito. Preserva rank, score,
modelo e IDs transitórios; resolve documento por metadados/arquivo verificados.
Spans usam map_chunks da Fase A com todos os chunks em posição lógica. Nenhuma
ocorrência ambígua é escolhida, nem erro de span vira retrieval zero.

## 10. RAG Adapter

`answer_question` continua usando sua própria query embedding, retrieval e seleção.
O runner observa candidatos internos e valida o escopo antes da geração. Confere
a entrada contra os builders reais. Contexto deriva de sources/chunk_ids e deve
coincidir com a seleção efetivamente observada. Sources agrupadas não fornecem
ranking global. Modelo/usage retornados são registrados separadamente.

## 11. Observation Consistency

Diagnóstico e busca interna são duas observações, mesmo com prefixo coincidente.
Divergências mantêm ambos os rankings e o contexto; a causa fica desconhecida.
Selection loss fica inconclusiva quando os prefixos divergem, com cálculo bruto
B preservado separadamente. Não há equivalência de embeddings presumida.
Índice é verificado antes/depois de cada caso; alteração invalida o caso.
Diagnósticos internos distinguem threshold e orçamento usando os candidatos reais
e a seleção conferida; não viram trace fictício para a outra busca. Não há source
attribution por afirmação.

## 12. B-01

Incidentes de escopo interrompem a run. Documento/chunk não autorizado,
Assistant incompatível, cross-tenant, decoy, não READY ou fonte fora do manifest
não são doc-precision baixa. Registro sanitizado inclui caso, componente,
referência autorizada, tipo e ação; não inclui conteúdo estrangeiro ou exceção
arbitrária. Nenhuma métrica semântica é incluída para o caso afetado.

## 13. B-02

Todo o dataset validado participa da construção do catálogo com helpers públicos
A existentes, incluindo declarações adversariais de outros casos e canário do
manifest. Anchors globais são transmitidos explicitamente a prepare_case. Um caso
sem grupo adversarial local reconhece conteúdo hostil declarado em outro caso.
O catálogo não promove spans hostis para required, supporting ou supported_by.

## 14. B-03

A/B vigentes permitem supporting em conjunto com pelo menos um required.
Essa restrição foi preservada. Testes verificam a disponibilidade individual de
supporting e que o denominador de Required-coverage é apenas required. Supporting
isolado e adversarial não são promovidos a suporte permitido por conveniência.
Disponibilidade continua sem representar groundedness semântica.

## 15. Evaluators

Reutilizadas evaluate_retrieval, evaluate_sources, evaluate_grounding e
evaluate_answerability, alimentadas por PreparedCase/Chunk/Source/Response reais
adaptados. Spy confirma passagem do catálogo global ao contrato puro. Checks
literais mantêm human_review_pending; answered não equivale a alucinação.
Nenhuma fórmula, schema, dado ou módulo da Fase B foi alterado.

## 16. Budget

max-tokens positivo e explícito precede operação potencialmente paga. O wrapper
reserva cada create/batch efetivo e cada retry, com SDK retries=0. Estimativa usa
bytes UTF-8, margens documentadas e limite de saída efetivamente transmitido.
Input/output/total reais só são medidos quando usage confiável é observado no SDK.
Sem usage ou em erro ambíguo, conserva-se a reserva. Usage maior que reserva bloqueia
novas chamadas. Recusas registram demanda/saldo. Não há garantia absoluta de tokens
faturados, preço em moeda ou teto global arbitrário.

## 17. Dry-run

Valida, seleciona, calcula chunks e estima chamadas/tokens sem DB, provider ou
escrita de negócio. Pode gravar relatório privado com status dry_run. Assume
preparação integral sem índice reutilizável e geração conservadora com todo corpus.
Modelos, digests, teto opcional e incertezas são explícitos. Foram exercitados os
dois comandos novos e o CLI real com artefato externo privado.

## 18. Failure Taxonomy

Mantidos evaluated/skipped, infra_timeout/provider_unavailable/auth/rate_limited,
dataset_invalid/corpus_incompatible/internal_error. Adicionados somente
budget_exhausted, isolation_violated, index_integrity, context_inconsistent e
invalid_span. Infra/contrato não entram nos denominadores. Auth aborta sem retry;
transientes admitem tentativas limitadas por caso e orçamento. Preparação não faz
retry automática. Falhas de preflight também tornam os casos perdidos explícitos.

## 19. Incompleteness Threshold

Comparação inteira `10 * I > N`; testes 0/10, 1/10, 2/10, 1/9, 5/48 e 4/48,
além de N=0. Qualquer lacuna mantém incomplete, inclusive abaixo de 10%.
Aborto fatal conserva status aborted e completeness incomplete com flag do limiar
explícita; é a precedência da exigência específica de auth/segurança. Tentativa
infra sem sucesso final continua contada quando uma retry esbarra no orçamento.

## 20. JSON Reports

Schema clarus.ai-evaluation.run/1, UUID, UTC/duração, commit/dirty, seleção/digests,
corpus, índice, pipeline/prompts, modelos configurados/observados, reasoning,
temperatura ausente, max_output_tokens, observações, métricas, diagnósticos,
usage, reservas, tentativas e resumos por dimensão. Sem score único de qualidade.

Destino default externo ao repo/media/static e arquivo exclusivo. JSON inicial
válido, temporário/flush/fsync/replace e sync de diretório POSIX. Ctrl-C preserva
último caso e reservas; erro na substituição preserva JSON anterior. Não há
sobrescrita de baseline existente ou resume. Modelo falso nos testes é registrado
como falso; nenhuma execução paga é alegada.

## 21. Adversarial Matrix

Todos os cenários abaixo passaram nas suítes C, com provider falso. Testes
PostgreSQL usam pgvector real; cenários puramente operacionais usam fakes
controlados onde apropriado. Nenhum resultado implica qualidade semântica real.

| Cenário | Evidência principal |
|---|---|
| C-01 produção | test_C01_production_refused_before_connection |
| C-02 banco inadequado | test_C02_bad_database_refused_before_connection; test_C02_server_marker_mismatch_refuses_before_write |
| C-03 namespace | test_C03_namespace |
| C-04 extra | test_C04_extra_document_refused_without_removal_or_provider |
| C-05 índice | test_C05_C24_incompatible_existing_corpus_refused; test_C05_other_embedding_variant_is_separate_institution |
| C-06 decoy | test_C06_decoy_and_C07_cross_tenant_adapter; test_C06_runner_incident_aborts_without_semantic_metrics |
| C-07 tenant | test_C07_cross_tenant_fake_search_aborts_before_generation |
| C-08 global | test_C08_global_adversarial_from_other_case |
| C-09 supported_by | test_C09_supporting_availability_separate_from_required |
| C-10 seleção | test_C10_threshold_selection_loss_has_real_missing_evidence |
| C-11 fontes agrupadas | test_C11_document_grouping_never_replaces_diagnostic_order |
| C-12 span | test_C12_unmappable_chunk_is_structural |
| C-13 observações | test_C13_distinct_embedding_observations |
| C-14 dry-run | test_C14_dry_run_no_business_db_or_provider |
| C-15 orçamento ausente | test_C15_live_missing_budget_refuses_before_side_effects |
| C-16 corte | test_C16_actual_provider_not_called_with_insufficient_budget |
| C-17 retry | test_C17_actual_retry_keeps_ambiguous_reservation |
| C-18 autenticação | test_C18_embedding_auth_raw_error_aborts_without_retry |
| C-19 transientes | test_C18_C19_provider_taxonomy; test_C17_retry_limited_and_attempts_preserved |
| C-20 10% | test_C20_exact_threshold |
| C-21 interrupção | test_C21_interrupt_actual_provider_preserves_reservation; test_ctrl_c_preflight_marks_pending_cases_honestly |
| C-22 relatório | test_C22_real_rag_fake_boundaries_evaluators; test_atomic_report_failure_preserves_previous |
| C-23 idempotência | test_C23_real_processing_indexing_repeated_without_cost |
| C-24 dados externos | test_C24_real_data_disguised_by_reserved_slug_refused; testes de arquivo alterado |

## 22. PostgreSQL Tests

Container novo `clarus-bk020-phasec-postgres`, imagem local pgvector/pgvector:pg18,
publicação somente em 127.0.0.1:55439. Nenhum container alheio foi iniciado ou
alterado. Bancos clarus_eval_phasec e test_clarus_eval_phasec criados exclusivamente
para esta verificação. Não se usaram SQLite, PostgreSQL institucional ou .env para
obter credenciais do banco de teste. Provider sempre falso e bloqueado pelo guard
existente.

A lista independente dos seis testes pendentes não foi localizada. Foi identificada
a suíte equivalente pela evidência disponível: PHASE_B_REPORT.md §19 registra
exatamente seis deselected na regressão com `-m 'not django_db and not integration'`.
A coleta de test_rag.py com `-m django_db` retorna exatamente:

| Teste | Resultado individual na execução equivalente |
|---|---|
| test_real_search_scopes_before_limit | PASS |
| test_real_search_insufficient[no_chunks] | PASS |
| test_real_search_insufficient[below_threshold] | PASS |
| test_real_deferred_no_lazy_queries[institution_id] | PASS |
| test_real_deferred_no_lazy_queries[is_active] | PASS |
| test_real_deferred_no_lazy_queries[system_prompt] | PASS |

Comando efetivo: `P -m pytest backend/tests/test_rag.py -m django_db -q -v --tb=short --reuse-db`.
Resultado: 6 passed, 85 deselected, sem skips, 21.28 s. P é o launcher externo
privado descrito na seção seguinte, usando venv/Scripts/python.exe. Não se afirma
comprovação da lista original do relatório independente ausente.

## 23. Test Results

Ambiente: venv Windows existente, Python 3.13.15; Django 6.1.2; pytest 9.1.1;
PostgreSQL 18.6 (Debian, x86_64) real com pgvector 0.8.7. Nenhuma dependência instalada/modificada.
Launcher externo privado em Temp/clarus-bk020-phasec/run.py configura somente a
conexão do container descartável e TEST.NAME. Não lê segredos do .env; credencial
local descartável não é credencial real institucional.

Resultados intermediários reais:

| Verificação | Resultado |
|---|---|
| Fases A+B | 372 passed, 142.12 s |
| C offline inicial corrigida | 47 passed |
| C PostgreSQL inicial completa | 14 passed, 27.86 s |
| Regressão Documents/RAG+C | 485 passed, 55.79 s |
| C ampliada (offline+PostgreSQL) | 67 passed, 46.19 s |
| C offline com preflight infra/interrupt | 52 passed, 19.83 s |
| Ruff check e format check | PASS |
| manage.py check | PASS, 0 issues |
| makemigrations --check --dry-run | PASS, no changes detected |

A regressão focada incluiu test_evaluation_phase_c.py, test_evaluation_phase_c_postgres.py,
test_rag.py, test_indexing.py, test_indexing_unit.py, test_document_processing.py,
test_chunking.py, test_generation.py e test_embeddings.py, com --reuse-db.
Os totais intermediários não são somados como testes distintos.

Ocorrências durante desenvolvimento, corrigidas: import httpx ajustado ao httpx2
já usado pelo projeto; launcher externo corrigiu TEST sem remover defaults Django;
ordem de overrides SETTINGS_MODULE; leitura UTF-8 no Windows; respeito ao cliente
retornado por __enter__; exclusão de configuração global de migration da guarda
de dados de negócio; fixtures ajustadas à identidade observada de índice.
Nenhuma dessas falhas foi escondida como resultado semântico ou skip.

A suíte completa foi efetivamente executada com `P -m pytest -q --tb=short
--reuse-db --junitxml=<privado>/full.xml`: **2773 passed, 376 failed, 226 errors,
1 deselected, 2 warnings, 734.71 s**. Não houve skips silenciosos. Não é uma suíte
completa aprovada. O XML registra A=239, B=133, C offline=50 e C PostgreSQL=17,
todos PASS nessa rodada, além de RAG=91, indexação=35 e processamento=61 PASS.
Refinamentos posteriores de preflight/contabilidade/diagnósticos são cobertos na
regressão focada final, com a fonte final.

Causa dominante: política Unicode BK-019 recusa o arquivo confusables-15.1-pt.json
com `INVALID_CORPUS: confusable mapping digest mismatch`. Foram observados:

- SHA-256 do checkout CRLF: `87c4f9553fd39eb980141085d5e2e203a0ba900a59e59d925a4bb44e74cd2954`.
- SHA-256 do blob HEAD LF: `3a4211e6c6fe19efa82e0fc1ab392ec1d8298d1dd14347d9b32eb2b0f53146e5`, igual ao hash fixado no código BK-019.
- Os conteúdos são idênticos após normalizar CRLF/LF; o arquivo não tem diff Git
  e a working tree inicial já estava limpa. Nenhum código ou dado BK-019 foi editado.

Entre os demais problemas, F07 exige `test_clarus_f07...` para um cenário específico
de pg_dump/restore (o banco desta tarefa é test_clarus_eval_phasec), e subprocessos
Windows encerram antes de alguns `taskkill`, produzindo erro 128 e readiness vazio.
Não se conclui que todos os erros secundários tenham causas independentes; muitos
podem decorrer da falha de integridade inicial. Não se alteram BK-019 ou guardas
existentes para tornar essa rodada verde.

Smoke operacional adicional, fora do pytest e com **SDK explicitamente falso**:
perfil real config.settings.evaluation, conexão real como role não privilegiada
clarus_eval_phasec_smoke (current_user e session_user conferidos), banco descartável
novo clarus_eval_phasec_smoke. `call_command` executou prepare-corpus, reprepare e run:
1 Institution, 2 Assistants, 10 Documents, 22 chunks; segunda preparação com charged=0;
2 casos avaliados. Foram 14 chamadas fake de embeddings e 2 de geração; **zero OpenAI**.
Três UUIDs distintos e JSONs válidos preservados externamente:

- Preparação: `3f033a77-452e-4fdd-97fd-cc01ef415886`.
- Repreparação: `7f6f7b0e-a788-4106-af37-910419e93f14`.
- Run fake: `03b84e05-4960-4bdd-9034-38c6fcf53699`.

`run --dry-run` real também produziu JSON privado: 2 casos dev, 10 documentos,
22 chunks estimados, zero chamadas. Seu teto de estimativa de 86594 tokens com
filtros/configuração usados é uma estimativa offline, sem orçamento pago escolhido.
Todos esses artefatos permanecem em Temp/clarus-bk020-phasec, fora do repo/media.
Não foram promovidos a baseline ou aprovação.

Regressão focada ampliada: **866 passed, 0 failures/errors/skips, 129.64 s**.
Comando: `P -m pytest` com os onze arquivos abaixo, `-q --tb=short --reuse-db
--junitxml=<privado>/final-focused.xml`:

| Arquivo | Passes |
|---|---:|
| test_evaluation_phase_a.py | 239 |
| test_evaluation_phase_b.py | 133 |
| test_evaluation_phase_c.py | 56 |
| test_evaluation_phase_c_postgres.py | 17 |
| test_rag.py | 91 |
| test_indexing.py | 35 |
| test_indexing_unit.py | 13 |
| test_document_processing.py | 61 |
| test_chunking.py | 13 |
| test_generation.py | 176 |
| test_embeddings.py | 32 |

Depois dessa rodada, a auditoria acrescentou a allowlist explícita dos artefatos
aprovados (sem alterar seus digests/dados) e um teste contra manifest com hashes
recalculados. A auditoria também separou o bloqueio após excesso de estimativa do consumo
realmente observado, sem inflar charged. A rodada C final teve **75 passed (58
offline + 17 PostgreSQL), 0 failures/errors/skips, 37.06 s**, com XML em final-c.xml. O código
protegido A/B/RAG não recebeu alterações entre essas rodadas.

Checks finais: Ruff lint e format check aprovados; git diff --check aprovado.
`check` e `makemigrations(check=True, dry_run=True)` passaram também sob o perfil
real config.settings.evaluation, com role não privilegiada e banco smoke dedicado,
SDK real bloqueado. Não houve geração de migration ou efeito pago.

## 24. Files Changed

| Arquivo | Justificativa |
|---|---|
| apps/documents/management/commands/evaluate_rag.py | Novas operações, validate preservado por import lazy |
| apps/documents/evaluation/corpus.py | Corpus, guardas e preparação restrita |
| apps/documents/evaluation/budget.py | Teto e chamadas efetivas do SDK |
| apps/documents/evaluation/adapters.py | IDs/spans/escopo |
| apps/documents/evaluation/runner.py | Orquestração e avaliadores |
| apps/documents/evaluation/reporting.py | JSON privado e resumo |
| config/settings/evaluation.py | Perfil manual dedicado |
| tests/test_evaluation_phase_c.py | Contratos/fakes/adversarial offline |
| tests/test_evaluation_phase_c_postgres.py | Preparação/RAG/pgvector reais com SDK fake |
| evaluation/PHASE_C.md | Manual operacional |
| evaluation/PHASE_C_REPORT.md | Evidência/aceite para revisão |
| evaluation/README.md | Índice e estado atual das fases |

Paths relativos a backend/. Logs, JSONs ad hoc e infraestrutura de teste ficam
fora do repositório. Nenhum artefato de baseline foi versionado.

## 25. Preservation

Pipeline de produção, models/migrations/APIs/serializers, BK-019 e módulos A/B
não foram alterados. Dataset 2.0.0, corpus sintético, identities, splits e digests
permanecem intactos. Não houve alteração de cálculo para resolver diferenças de
interface. Somente management command já existente e README foram modificados;
os demais arquivos são adições da Fase C.

## 26. Operational Limitations

Banco/role/marcador/pin/storage devem ser provisionados por operador técnico;
shell, credenciais e ACLs não são administrados pela CLI. Guardas previnem erros
acidentais, não um administrador hostil capaz de forjar banco e arquivo de pin.
Não há produção real presumida. Storage e DB não formam transação única.

Orçamento sem usage confiável é estimativa conservadora com reservas retidas,
sem garantia absoluta de faturamento. Resultados LLM não são determinísticos.
Checks literais não substituem revisão humana. Mantêm-se todas as limitações
metodológicas A/B, inclusive compartilhamento dev/holdout e ground truth pendente.
Não há prova da lista independente original dos seis; executou-se a suíte real
equivalente identificada e documentada. Não há baseline paga ou revisão humana
independente alegada nesta entrega.

## 27. Future Phases

D/E poderão definir comparação, regressões, juiz, calibração e aprovação de
baseline com evidências reais próprias. Nada disso foi implementado. Operação
paga inicial depende da provisão externa e do teto numérico escolhido pelo operador;
esta implementação não executou tal operação.

## 28. Acceptance Criteria

| Critério | Estado técnico | Evidência |
|---|---|---|
| AC-C01 | ATENDIDO | Management command, sem endpoint |
| AC-C02 | ATENDIDO | validate lazy/offline; 239 testes A |
| AC-C03 | ATENDIDO | Serviços reais, dez arquivos, indexação individual |
| AC-C04 | ATENDIDO | Perfil/role/banco reservados; preparação e smoke |
| AC-C05 | ATENDIDO | C-01/C-02 e pin/marcador real |
| AC-C06 | ATENDIDO | Extra recusado, sem remoção/chamada |
| AC-C07 | ATENDIDO | Repreparação sem duplicação ou custo |
| AC-C08 | ATENDIDO | Retrieval e answer_question reais com SDK fake |
| AC-C09 | ATENDIDO | Rankings separados, contexto por sources |
| AC-C10 | ATENDIDO | Chaves/hash/owner e map_chunks |
| AC-C11 | ATENDIDO | Variante e digests esperados/observados |
| AC-C12 | ATENDIDO | Avaliadores B existentes; spy e integração |
| AC-C13 | ATENDIDO | Incidentes abortam e excluem métricas |
| AC-C14 | ATENDIDO | Catálogo global e teste entre casos |
| AC-C15 | ATENDIDO | Supporting positivo sem mudar denominador required |
| AC-C16 | ATENDIDO | max-tokens obrigatório/positivo, sem default |
| AC-C17 | ATENDIDO | Dry-run offline e CLI real |
| AC-C18 | ATENDIDO | Reserva antes do SDK e recusas registradas |
| AC-C19 | ATENDIDO | Usage confiável separado de estimativa/reserva |
| AC-C20 | ATENDIDO | Denominadores somente evaluated |
| AC-C21 | ATENDIDO | Comparação inteira e seis fronteiras; aborto fatal separado de completude |
| AC-C22 | ATENDIDO | 401 de embedding/geração classificado antes de perder status; sem retry |
| AC-C23 | ATENDIDO | Retries limitadas e orçamentadas, reserva ambígua retida |
| AC-C24 | ATENDIDO | Schema JSON completo e modelo fake observado |
| AC-C25 | ATENDIDO | Atomicidade, JSON inicial e Ctrl-C reais/fakes |
| AC-C26 | ATENDIDO | Ordem case_id e filtros determinísticos |
| AC-C27 | ATENDIDO | dev default; holdout/all explícitos |
| AC-C28 | ATENDIDO COM LIMITAÇÃO DE RASTREABILIDADE | Seis testes equivalentes PASS; lista independente original indisponível |
| AC-C29 | ATENDIDO | Guard OpenAI existente e SDK fake em todos os testes/smoke |
| AC-C30 | ATENDIDO | Sem compare/regressions/judge/calibração |
| AC-C31 | ATENDIDO | Pipeline/dados/módulos A/B sem diff |
| AC-C32 | ATENDIDO | HEAD preservado, staging vazio, sem operação remota |

## 29. Git Final State

HEAD permanece `77b5b05` na branch `feat/bk-020-ai-evaluation`.
Dois arquivos rastreados modificados: management command e evaluation/README.md.
Dez arquivos novos: cinco módulos C, settings dedicado, dois testes e dois documentos.
Staging vazio. Sem commits, staging, push, merge, PR, rebase, amend, reset ou clean.
A auditoria de paths/digests e o inventário final são preservados externamente em
Temp/clarus-bk020-phasec/final-audit.json. Nenhum arquivo protegido tem diff Git.
O container exclusivo de teste foi parado e mantido, sem remover seus dados
sintéticos, para revisão. Nenhum container alheio foi alterado.
Os arquivos Unicode BK-019 permanecem no estado CRLF encontrado, sem correção fora
do escopo ou mascaramento de digest.

## 30. Final Status

`BK-020 PHASE C IMPLEMENTED WITH DOCUMENTED LIMITATIONS — REVIEW REQUIRED`

As limitações de verificação abrangem a suíte completa não aprovada por integridade
Unicode BK-019/EOL e requisitos específicos F07, além da ausência da lista
independente original dos seis testes. Não há lacuna conhecida de isolamento ou
orçamento identificada pelas verificações da Fase C. A revisão independente ainda
precisa ocorrer. Não houve baseline paga nem revisão humana semântica independente.
