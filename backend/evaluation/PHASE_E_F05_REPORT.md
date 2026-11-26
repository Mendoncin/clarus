# BK-020 — E-F05: uniformidade da reprodução do avaliador (H4, A1)

## 1. Executive Summary

**Encerramento técnico após revisão independente: APPROVED WITH DOCUMENTED LIMITATIONS.** A E-F05 foi encerrada em quatro commits locais (`279b4b0`, `24abfcf`, `2ffb2d6`, `0be3f13`), HEAD `0be3f13`, árvore limpa. Os resultados de execução e o estado pré-revisão registrados abaixo são históricos; a atualização do veredito e a correção da atribuição de carga estão no §26. A C01 pontual está registrada separadamente no §27.

Implementada exclusivamente a alternativa A1: predicado puro e controlador local, com resultado em memória. A única conclusão positiva é `uniform_reproduction_established`. Em qualquer estado, `methodological_comparability` permanece `not_assessed`.

O positivo exige que um único scorer identificado e `VERIFIED` tenha reproduzido exatamente todas as avaliações históricas selecionadas de baseline e candidate na mesma operação local. Não aprova qualidade do RAG, regressão, melhoria, baseline, release, produção ou T10.

**A E-F05 não demonstra comparabilidade de mudanças no código do RAG/SUT.** Os três produtores aceitos possuem código relevante do SUT idêntico. Configurações permitidas não demonstram suporte a alterações arbitrárias de implementação.

E-F05 final: **108 testes aprovados, 11/11 mutações detectadas, controles positivos com scorer isolado real e vínculos de fonte comprovados**. E-F04: **131 passed, 1 skipped**, golden dev36 exato. A–D: **1.137 passed**. Permanece uma falha de validação E-F02 por timeout no controle de importação proibida de openai, também reproduzida em cópia da base aprovada sem E-F05 e na repetição isolada final. Nenhum limite ou componente aprovado foi alterado para obter verde. Na entrega original do Codex, essa pendência determinou o estado parcial histórico do §25; o veredito posterior de revisão independente está no §26. Os faileds dessa execução não são convertidos em passes.

## 2. Git Baseline

Inspeção inicial com Git WSL (`/usr/bin/git`): `worktree list --porcelain`, `status --short`, `branch --show-current`, `rev-parse HEAD`, `log -7 --oneline`, `diff --name-status`, `diff --cached --name-status`, `ls-files --others --exclude-standard`. Branch e diretório E-F05 estavam disponíveis. Nenhum `AGENTS.md` aplicável encontrado.

| Worktree | Branch | HEAD inicial | Estado inicial |
|---|---|---|---|
| `Clarus` | `feat/bk-020-ai-evaluation` | `ff07f4b270c0254d44f657cd40268d360167ebd8` | 7 modificados + 7 untracked; staging vazio |
| `clarus-bk020-e-f01` | `feat/bk-020-e-f01-evaluator-boundary` | `b77ce5d86525e84bf30841b7a3eb6ace68bdd048` | limpo; lock protetivo presente |
| `clarus-bk020-e-f04` | `feat/bk-020-e-f04-offline-reevaluation` | `6b86603fc7e6ab1786535ca6a882cfc5503fec2a` | limpo; staging vazio |

Antes da criação foi registrado snapshot privado de status, HEADs, branches, staging, conteúdo do lock, hashes dos 14 arquivos originais e hashes binários dos índices. Não foram copiados payloads privados para este relatório. O índice E-F04 apresentou mudança de hash binário durante a sessão; a auditoria lógica confirmou todas as suas 566 entradas idênticas ao HEAD, sem staging. Não se restaurou nem editou esse índice. Ver §24 para o resultado final e a distinção entre cache administrativo e conteúdo versionado.

## 3. Worktree Creation

Executado após a inspeção de segurança, a partir do worktree E-F04:

```bash
git worktree add -b feat/bk-020-e-f05-evaluator-uniformity ../clarus-bk020-e-f05 6b86603
```

Destino: `clarus-bk020-e-f05`. Base exata: `6b86603fc7e6ab1786535ca6a882cfc5503fec2a`. Na entrega original do Codex, HEAD permanecia nessa base; o encerramento após revisão está no §26. Nenhum lock removido, nenhum repair/configuração Git, staging, commit, push, merge, rebase, amend, reset, clean, gc ou prune de desenvolvimento.

## 4. Approved Decisions

| Decisão | Aplicação |
|---|---|
| EF05-D01 | A1 em memória; predicado + controlador; sem T10 ou conclusão metodológica |
| EF05-D02 | E-F04 executada agora; consumo direto do dict retornado; caminho do relatório privado descartado |
| EF05-D03 | Operação síncrona local, contexto próprio, todos os casos VERIFIED, fingerprint único e nenhuma falha |
| EF05-D04 | `PRODUCERS` intacto; nenhum descendente aceito automaticamente; SUT relevante idêntico |
| EF05-D05 | Sem mudanças em comparador, leitores, run/1, comparison/1 ou novo schema/artefato persistente |

Fontes consultadas: instrução autorizativa desta implementação; `PHASE_E.md`; código/relatórios E-F02/E-F03/E-F04; contratos A–D; reader, cliente, protocolo e identidade reais. Os textos independentes foram recuperados das transcrições locais, sem adicioná-los ao Git:

| Fonte | Sessão, linha do registro | SHA-256 UTF-8 do texto |
|---|---|---|
| Pré-análise E-F05 (20.683 caracteres) | `ba7e5b06-6530-49da-8da6-1c6e3e676fbf`, 292 | `6a03643e8266fee54e70e0f5053ca5cc82c5d554c7c79dce379a902ab0299b82` |
| Revisão independente C01 | `554ebb13-1c9b-48f4-9e95-2be4d610375b`, 550 | `fd6dbf39b69b45cea83686ffc7a70815598929d82b4330d08abcc2635fcd3a89` |
| Revisão final C02 | `17e9218e-5b02-4711-af56-fa8fa83d5eca`, 207 | `26dae3b181c7f4f758ede131ff2198ac3237e983559cb83bddf009e61c14dd3f` |

Também lida a revisão independente inicial E-F04 preservada na área temporária da sessão. C02 encerra C01-R1 e preserva `APPROVED WITH DOCUMENTED LIMITATIONS`. A autorização EF05-D01–05 atual restringe o backlog original de integração descrito em `PHASE_E.md`; esse documento anterior não foi reescrito. D-N04/D-N05 foram ratificadas posteriormente, conforme o relatório E-F03 e a pré-análise; a lista histórica de pendências E-F01 não é promovida a uma nova decisão.

## 5. Architecture

| Componente novo | Responsabilidade |
|---|---|
| `apps/documents/evaluation/uniformity.py` | Tipos internos imutáveis, predicado e projeção sanitizada do resultado |
| `apps/documents/evaluation/evaluator_uniformity.py` | Seleção dos bytes, snapshots, chamadas E-F04 e fechamento da operação |

Fluxo: paths explícitos → leitura limitada → snapshot privado → reader E-F04 → API E-F04 → retorno estruturado → conferência de todas as fontes → remoção dos snapshots → predicado puro → resultado em memória.

Não há nova Django app, endpoint, UI, management command, dependência, migration, writer, cálculo de métricas ou conexão com o comparador. O controlador importa somente E-F04, SHA-256 e o predicado, além da biblioteca padrão. O módulo puro importa apenas `re`, `dataclasses` e `uuid`.

## 6. T01 — Pure Predicate

```python
assess_uniformity(results_baseline, results_candidate, source_bindings, *, operation)
```

Recebe listas/tuplas de dicts E-F04 (ou `None` quando uma chamada falha), `SourceBinding`s imutáveis e `OperationEvidence`. É determinístico, não altera entradas, não lê arquivos/relatórios, não invoca scorer, não calcula métricas, não usa tolerância numérica e não importa comparador. Hashes de avaliações são conferidos como evidência E-F04 de igualdade canônica; não são recalculados aqui.

`OperationEvidence` contém token, PID do controlador, tamanhos dos dois conjuntos, fechamento e cópia imutável das chaves do registro E-F04. `SourceBinding` contém papel/posição, contexto, os digests, run IDs, população selecionada, commit/status/completude históricos, invocação, conferências de fonte/snapshot e falha sanitizada. A origem operacional desses fatos é responsabilidade do controlador; dataclasses, token ou PID isolados não autenticam eventos externos. Um chamador Python pode construir evidência fictícia para o predicado. Seu resultado isolado não constitui prova independente de execução.

| Estado | Semântica |
|---|---|
| `uniform_reproduction_established` | Todas as condições R1–R7 demonstradas pelo caminho controlado |
| `not_established` | Falha operacional, integridade inconsistente ou evidência ausente/divergente numa operação que tentou verificar uniformidade |
| `not_applicable` | Conjunto vazio/inválido ou recusa explícita de elegibilidade E-F04, sem falha operacional concorrente |

Uma falha registrada sem retorno E-F04 bloqueia a operação pelo seu código específico; checks não executados não são apresentados como prova de alteração de fonte. Três controles distinguem input_unavailable, invalid_json e snapshot_failed sem source_run_changed espúrio. Uma recusa de domínio mantém seu motivo e `run_ineligible`. Havendo também falha operacional em outro slot, prevalece `not_established`, conservando ambos os motivos. Nenhum slot inelegível ou falho é eliminado. Todos inelegíveis resulta em `not_applicable`, nunca positivo.

Códigos próprios estáveis:

| Códigos | Significado |
|---|---|
| `invalid_sets`, `empty_sets` | Entrada fora do domínio da API |
| `evidence_missing`, `evidence_invalid` | Ausência/tipo/estrutura incompatível de evidência |
| `operation_incomplete`, `operation_context_mismatch`, `reevaluation_missing` | Operação não fechada, contexto divergente ou chamada ausente |
| `source_sha256_mismatch`, `run_id_mismatch`, `duplicate_run_id` | Vínculo incorreto ou duas entradas com mesma identidade lógica |
| `historical_run_incomplete`, `population_invalid`, `case_not_reevaluated` | Run histórica incompleta, denominador/IDs/digests/ordem incoerentes ou caso não reproduzido |
| `equivalence_divergent`, `evaluation_evidence_invalid` | Equivalência diferente de equal ou hashes canônicos ausentes/diferentes |
| `identity_missing`, `identity_unverified`, `fingerprint_mismatch` | Identidade parcial/malformada, sem VERIFIED integral, ou fingerprints diferentes |
| `literal_missing`, `literal_mismatch` | Literal ausente/inválido ou digest efetivo diferente |
| `eligibility_evidence_invalid`, `run_ineligible` | Evidência de elegibilidade inconsistente ou recusa do contrato E-F04 |
| `snapshot_failed` | Não foi possível criar/encerrar o snapshot com segurança |

Códigos herdados estão preservados em dois conjuntos imutáveis no módulo puro. `OPERATION_ERRORS` mantém as falhas de fonte, JSON/limite/acesso, scorer, identidade, isolamento, persistência privada e acesso às fontes Git/literal; `DOMAIN_ERRORS` mantém recusas do produtor, split, schema/estrutura/estado, seleção, observações e artefatos. A lista integral está no código e no inventário de motivos nesta seção. Texto de exceção fora das listas vira `reevaluation_failed`, sem echo de paths/payloads.

O retorno projeta apenas estado, motivos ordenados, `methodological_comparability`, fingerprint/literal quando positivos e vínculos sanitizados por papel/posição. Nunca inclui respostas, chunks, avaliações, paths, PID, hostname ou inventário completo da identidade. Run IDs retornados malformados e digests malformados são removidos da projeção.

### Inventário integral de motivos herdados

Listas fechadas do código desta implementação (códigos não reconhecidos são sanitizados):

- `OPERATION_ERRORS`: `ambiguous_literal`, `git_source_invalid`, `git_source_unavailable`, `historical_literal_unavailable`, `identity_failed`, `input_unavailable`, `invalid_json`, `isolation_failed`, `payload_too_large`, `private_write_failed`, `reevaluation_failed`, `run_id_mismatch`, `scorer_failed`, `snapshot_failed`, `source_run_changed`, `source_sha256_mismatch`, `unsafe_path`, `unsafe_report_directory`.

- `DOMAIN_ERRORS`: `artifact_content_digest_mismatch`, `artifact_identity_mismatch`, `artifacts_invalid`, `case_digest_mismatch`, `case_unavailable`, `comparable_mismatch`, `contradictory_chunk_id`, `dirty_or_unknown_provenance`, `document_identity_mismatch`, `duplicate_candidate`, `holdout_not_authorized`, `inconsistent_run_state`, `insufficient_observations`, `invalid_artifact_path_or_content`, `invalid_case_digest`, `invalid_chunk_id`, `invalid_commit`, `invalid_consistency`, `invalid_context`, `invalid_historical_evaluation`, `invalid_observed_span`, `invalid_outcome`, `invalid_pipeline`, `invalid_population`, `invalid_ranking`, `invalid_response`, `invalid_retry_state`, `invalid_run`, `invalid_run_id`, `invalid_structure`, `manifest_digest_mismatch`, `missing_historical_evaluation`, `missing_selected_outcome`, `not_eligible`, `observation_scope_mismatch`, `processed_text_mismatch`, `producer_contract_mismatch`, `source_digest_mismatch`, `unapproved_historical_artifacts`, `unexpected_historical_evaluation`, `unknown_outcome`, `unknown_producer`, `unknown_schema`, `unsupported_operation`.

## 7. T02 — Orchestration

```python
verify_uniformity(baseline, candidate, *, artifacts, git_root, timeout=30)
```

Os conjuntos são listas/tuplas de paths locais. Timeout numérico positivo até 300 segundos. Não há parâmetro para reports, callback, host, token de operação, identidade/fingerprint ou resultado em cache. O token é criado internamente; um único controlador síncrono chama o cliente local já aprovado.

Todos os slots são identificados e preparados antes das chamadas. Para cada snapshot estruturalmente válido, o controlador invoca `reevaluation.reevaluate(...)` e captura o primeiro elemento da tupla retornada. Uma falha não permite reutilizar uma avaliação anterior nem concluir parcialmente. As demais runs continuam sendo verificadas e contabilizadas. Uma run recusada antes do scoring permanece como slot de falha; não recebe avaliação fabricada.

A localização retornada pela persistência privada E-F04 é descartada, sem leitura. O predicado só é invocado após a conferência final e saída do contexto temporário, incluindo tratamento de falha na criação/limpeza. Falha intermediária, diretório temporário indisponível ou evidência incompleta bloqueiam o positivo global.

## 8. T03 — Source Integrity

Inspeção efetiva da API aprovada:

- `reevaluate` aceita somente path; não aceita bytes ou stream.
- `read_run` lê bytes limitados, aplica JSON estrito/contrato run/1 e retorna `(run, sha256(data))`.
- E-F04 chama esse reader no início e relê a fonte no final, recusando `source_run_changed`.
- O resultado devolve `source.sha256` dos bytes iniciais e `source.run_id` original.
- O snapshot EXT existente cobre artefatos externos; não existe snapshot reutilizável da própria run nessa API.
- `_write_private` grava o relatório após a conclusão; seu conteúdo não é relido pela E-F05.

Estratégia implementada sem alterar E-F04:

1. Ler a fonte original com o leitor limitado de arquivos regulares da E-F04, preservando suas recusas de symlinks.
2. Calcular SHA-256 desses bytes.
3. Criar diretório temporário privado fora do repositório e arquivo exclusivo com esses mesmos bytes.
4. Executar `read_run(snapshot)`; vincular digest, run_id, IDs/digests/ordem e metadados históricos àqueles bytes.
5. Antes da API, conferir novamente o hash do snapshot.
6. Entregar o path desse snapshot à E-F04; consumir diretamente seu dict.
7. Confrontar SHA original, SHA entregue, SHA retornado, run_id lido e run_id retornado.
8. Após todas as chamadas, reler/conferir cada original e cada snapshot, inclusive os processados cedo.
9. Remover snapshots ao sair da operação; conferir a consistência no predicado.

Permissões solicitadas: diretório `0700`, arquivos exclusivos `0600`; `TemporaryDirectory` e `O_EXCL`. Os testes conferem essas permissões quando POSIX. No Windows, o controlador aplica DACL protegida por APIs nativas, antes de escrever qualquer byte privado: acesso herdável apenas para owner rights, SYSTEM e administradores locais. Falha impede leitura da run e retorna snapshot_failed. A ACL efetiva do diretório e dos arquivos é verificada em test_windows_snapshot_dacl; não se presume que chmod controle ACL. No POSIX, um probe separado executou o helper real extraído por AST e mediu 0700/0600 em diretório/arquivo temporários reais; esse probe não é integração completa com o scorer POSIX.

Uma inspeção exploratória independente do tempfile padrão mostrou ACEs herdadas além dos principais previstos. O controlador foi reforçado exclusivamente na E-F05, por ctypes da stdlib; nenhuma API E-F04/scorer alterada. O probe nativo conferiu diretório e arquivo após a restrição, ambos com três ACEs permitidas e nenhuma ampla. APIs consultadas: [conversão SDDL](https://learn.microsoft.com/en-us/windows/win32/api/sddl/nf-sddl-convertstringsecuritydescriptortosecuritydescriptorw), [SetNamedSecurityInfoW](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-setnamedsecurityinfow), [SID owner rights](https://learn.microsoft.com/en-us/windows/win32/secauthz/sid-strings). A ACL não protege contra owner/administrador hostil; esse limite pertence ao modelo de host controlado.

Cada vínculo devolvido contém papel/posição, digests original/entregue/retornado, run_id original/retornado e estado conservador de verificação. Nomes e paths não são prova. Mesmo run_id em bytes diferentes é recusado, inclusive entre lados; a API não elimina duplicatas silenciosamente.

**Limite TOCTOU:** os checks são amostras de bytes, não prova universal de ausência de alteração intermediária seguida de restauração. Diretórios privados e snapshots reduzem substituições acidentais/concorrentes dentro do host controlado; um adversário capaz de alterar o próprio processo, o scorer ou o host permanece fora dessa garantia. Não há atestação do host, sandbox de SO ou eliminação universal de TOCTOU. Alteração anterior à seleção é parte dos bytes selecionados: não existe selo histórico para distingui-la de uma fonte original. Uma alteração de avaliação detectável pelo scorer é recusada por divergência; whitespace anterior à seleção é vinculado pelo novo digest.

## 9. R1–R7

| Regra | Aplicação | Evidência focal |
|---|---|---|
| R1 | API E-F04 chamada na operação local; nunca reader de reports | positivos reais, A1, M09, binding `invoked` |
| R2 | completed, equal agregado/por caso e hashes completos iguais | N1/N3/N15, A5/A10, M02/M11 |
| R3 | denominador e todos IDs/digests/posições, contagens exatas, zero não reavaliados | N2/N13, A7, população mista real, M04 |
| R4 | VERIFIED no rótulo e integridade; zero issues; identidade estrutural, fingerprint SHA-256 único em todos os casos/runs | N4–N6, última de seis runs, M01/M03/M08 |
| R5 | value_sha256 válido, comprovado pelo resultado E-F04 e único | N7, M05 |
| R6 | originais/snapshots/retorno/run_id vinculados, recusa de duplicidade | fontes/substituições/retorno errado, M06/M07 |
| R7 | reader, produtor/literal/artefatos preservados E-F04, split dev | N8–N12, legado/holdout, registro finito |

O host é o do caminho local efetivamente executado pelo controlador e pelo cliente aprovado. O PID/token relaciona os slots; não substitui a execução local nem autentica o host. A E-F05 não recalcula fingerprints e não promove UNVERIFIED.

## 10. Positive Controls

| ID | Controle | Garantia exercitada |
|---|---|---|
| P1 | `test_P1_two_runs_real` e `test_P1_P2_P3_real_isolated_scorer` | 1+1 e 2+2 runs; scorer isolado real, avaliações do oracle histórico |
| P2 | `real_positive` varia `max_context_chars` sob contratos registrados | Variação explícita de metadados da fixture sintética dentro do contrato, sem mudança no código SUT; não autentica a configuração efetiva da captura |
| P3 | Quatro runs reais, oito casos, e predicado com 2/4/6 runs | Todas as runs/casos exigidos, sem escolher apenas o primeiro |
| P4 | `test_P4_irrelevant_scorer_change_real` altera README/admin de scorer descartável entre os lados | Identidade real VERIFIED/fingerprint preservados apesar de mudança irrelevante |

O controle adicional `test_P4_registered_producer_commit_does_not_define_scorer` usa dois commits históricos registrados com SUT idêntico, preservando o mesmo fingerprint. A regressão E-F03 `test_pid_checkout_and_irrelevant_commit` cobre também commits irrelevantes reais em repositório descartável. Fakes de evidência usados nos testes puros e de fronteira não são creditados como prova dos positivos reais.

## 11. Negative Controls

Todos os helpers negativos exigem estado, motivo específico e `methodological_comparability=not_assessed`. A forma fechada do resultado impede campos afirmativos adicionais; não existe publicação ou writer E-F05.

| ID | Controle | Resultado esperado |
|---|---|---|
| N1 | Um caso divergent entre casos válidos | not_established / equivalence_divergent |
| N2 | Um not_reevaluated; população mista E-F04 real | not_established / case_not_reevaluated |
| N3 | operation_status aborted/incompleto | not_established / operation_incomplete |
| N4 | UNVERIFIED no rótulo ou na integridade | not_established / identity_unverified |
| N5 | Fingerprint diferente no último caso da última run | not_established / fingerprint_mismatch |
| N6 | Identidade ausente, parcial ou fingerprint vazio | not_established / identity_missing |
| N7 | Literal ausente/inválido/diferente | not_established / literal_missing ou literal_mismatch |
| N8 | Commit desconhecido real `6b86603`, apesar de descendência e blobs compatíveis | not_applicable / unknown_producer |
| N9 | Produtor dirty | not_applicable / dirty_or_unknown_provenance |
| N10 | Formato legado, estrutura/proveniência incompatível | not_applicable / código E-F04 + run_ineligible |
| N11 | Holdout | not_applicable / holdout_not_authorized; nenhum caso holdout pontuado |
| N12 | Artefatos divergentes | not_applicable / artifact_identity_mismatch; scorer não chamado |
| N13 | Denominador, contagem, IDs/digests, duplicidade ou omissão incoerentes | not_established / population_invalid |
| N14 | Um dos lados vazio | not_applicable / empty_sets |
| N15 | Falhas scorer/identity/isolamento, inclusive intermediárias | not_established / scorer_failed, identity_failed ou isolation_failed |

Fonte ausente/corrompida é evidência indisponível: `not_established` com `input_unavailable`/`invalid_json`. Não é convertida genericamente em inelegibilidade. Falhas concorrentes conservam os códigos relevantes.

## 12. Adversarial Tests

| ID | Prova focal |
|---|---|
| A1 | Report antigo aparentemente positivo presente; avaliação histórica atual adulterada produz divergent real; API atual chamada para ambos os lados. M09 tenta trocar chamadas por reader persistido e é detectado pelo spy de chamadas |
| A2 | Campos de identidade E+E.1 adicionados à run; reader recusa invalid_structure antes de pontuar essa run |
| A3 | Original alterado durante primeira/última chamada, substituído por os.replace ou removido; snapshot trocado entre reader e API e após API; todos sem positivo |
| A4 | SHA de outra run, run_id de outra run ou relatório inteiro de outra fonte; motivos focais de vínculo |
| A5 | Alteração mínima de um valor histórico canônico na execução A1; sem positivo; regressões E-F04 preservam answerability-only e 1 ULP |
| A6 | Seis runs no predicado, primeiras fingerprints iguais e último caso diferente |
| A7 | not_reevaluated entre válidos no predicado e população mista real E-F04; denominador preservado |
| A8 | VERIFIED no rótulo com UNVERIFIED na integridade e vice-versa; nenhuma promoção |
| A9 | Runs válidas misturadas com produtor desconhecido, dirty, legado, fonte ausente ou holdout; nenhum positivo global |
| A10 | Primeira reavaliação concluída, segunda falha, demais slots ainda visitados; M11 detecta promoção indevida |

Os probes de fronteira usam fakes explicitamente rotulados para isolar o vínculo; as provas que dependem de identidade/isolamento/reprodução real usam a E-F04/scorer reais. Os testes puros primeiro confirmam que a mesma evidência íntegra produz positivo e depois alteram exclusivamente a condição focal. Não recebem crédito por uma falha anterior não relacionada.

## 13. Mutation Tests

Módulos temporários compilados em memória; um mutante por teste. O harness exige alvo único, mudança efetiva, probe verde no legítimo, `AssertionError` com mensagem focal no mutante, probe verde após descarte e bytes do arquivo legítimo preservados. Nenhuma alteração de arquivo de produção ou mutante persistido.

| Mutante | Alteração focal | Probe/motivo que deve falhar |
|---|---|---|
| M01 | Ignorar integridade/rótulo UNVERIFIED | test_M01_M08_killed / identity_unverified |
| M02 | Ignorar divergent de um caso | test_M01_M08_killed / equivalence_divergent |
| M03 | Ignorar fingerprints distintos | test_M01_M08_killed / fingerprint_mismatch |
| M04 | Ignorar status not_reevaluated | test_M01_M08_killed / case_not_reevaluated |
| M05 | Ignorar literal diferente | test_M01_M08_killed / literal_mismatch |
| M06 | Ignorar SHA retornado divergente | test_M01_M08_killed / source_sha256_mismatch |
| M07 | Ignorar run_id divergente | test_M01_M08_killed / run_id_mismatch |
| M08 | Verificar somente primeira run | test_M01_M08_killed / fingerprint_mismatch na última de seis |
| M09 | Ler report persistido em vez de reavaliar | test_M09_persisted_report_killed / persisted report replaced contemporaneous calls |
| M10 | Mapear comparabilidade para verified_same_clean_commit | test_M10_comparability_promotion_killed / comparability promoted |
| M11 | Retornar positivo após falha parcial | test_M11_partial_success_killed / expected not_established: scorer_failed |

M09 usa uma falsificação ainda mais forte: hashes/run_ids coerentes com os bytes atuais, mas nenhuma execução contemporânea. O spy comprova exatamente o evento suprimido; a consistência pura dos dados, sozinha, não autentica a origem. M01–M08 mantêm todos os demais requisitos satisfeitos e precisam chegar ao positivo indevido para serem detectados pelo motivo focal.

Resultado consolidado: **V3: 11 executadas, 11 detectadas, 0 sobreviventes; todos os probes finais aprovados**. A rodada exploratória separada executou 11/11 probes, todos detectados; não é somada à contagem final.

## 14. E-F04 Preservation

Nenhuma mudança em `reevaluation.py`, reader, `PRODUCERS`, adapter, literal AST, congelamento/validação EXT, orchestration de scoring, política D-N07, estados ou writer privado. Equivalência continua exata por `canonical_bytes` da avaliação completa.

Produtores, sem ampliação:

| Commit | Contrato |
|---|---|
| `44881d0cd1deae8f382f0dd19012086bdc2fc113` | phase-c-hardened |
| `ff07f4b270c0254d44f657cd40268d360167ebd8` | phase-c-hardened |
| `b77ce5d86525e84bf30841b7a3eb6ace68bdd048` | phase-c-hardened |

E-F04 ainda grava seu próprio report em diretório privado do sistema, após sucesso. A E-F05 não suprime esse efeito, não relê o arquivo e não cria segundo writer. Retenção PD-10 definitivo permanece pendente; não há limpeza automática dos reports E-F04. Os snapshots da E-F05 são temporários e removidos.

Golden histórico dev36: **36/36 dev confirmados nesta execução consolidada; avaliação completa por igualdade canônica exata, teste dev36 aprovado**. A população golden e o oracle não foram alterados. A limitação A4 permanece: abaixo de top_k com flag true e prefixo inconsistente há comparable_mismatch; flag false com truncamento coerente pode passar; cauda além de top_k não tem garantia de detecção estrutural. Igualdade posterior não prova completude da captura.

## 15. E-F02/E-F03 Preservation

Nenhuma mudança em núcleo, processo, cliente, protocolo, manifest/fingerprint, inventário dinâmico, corroboração Git, ambiente D-N04, limites de observabilidade, falhas ou no-fallback. VERIFIED pertence ao scorer que reavalia agora, não ao runner histórico.

A E-F05 não recalcula, substitui ou promove fingerprints. Confere o valor efetivamente retornado em cada caso, integridade VERIFIED sem issues e presença estrutural dos componentes exigidos; o protocolo completo e a corroboração continuam na API aprovada. Nem fingerprint nem token de operação autenticam o host.

Regressões desta execução: E-F02 funcional **86 passed, 1 failed**; E-F03 funcional **90 passed**; mutações E-F02 **12 passed** e E-F03 **15 passed**. O único failed é o timeout do controle openai (reproduzido na base), descrito no §17. Os 32/32 goldens E-F02 passaram. Preservação dos arquivos aprovados e das guardas demonstrada; a validação integral permanece com a pendência AC-20.

## 16. A–D Preservation

Dataset, corpus, ground truth, métricas, runner, formatos run/1/comparison/1, comparador/leitores, T09/T10 e D-17/18/19 estão fora do delta. Nenhum novo campo/enum público, comparison/2, baseline registry ou mecanismo de publicação. As suítes D/D.1/D.2 exercitam os leitores e a comparação/1 estrita, inclusive suas decisões de comparabilidade anteriores.

Regressões offline A–D: **1.137 passed, 0 failed, 0 skipped** nesta execução. Por arquivo: A 239, B 133, C 58, C.2 11, C hardening 28, D 91, D.1 91 e D.2 486. Os testes PostgreSQL específicos são registrados separadamente em §17.

## 17. Tests

Ambiente exercitado: CPython Windows 3.13.15, pytest 9.1.1 e Django 6.1.2 existentes em `../Clarus/venv`, invocados pelo WSL no worktree E-F05. Nenhuma dependência instalada. Sem OpenAI, avaliação paga, baseline real ou scoring holdout.

Comando consolidado efetivamente executado, a partir da raiz E-F05:

```bash
../Clarus/venv/Scripts/python.exe -u -c "import sys; exec(sys.stdin.read())" \
  backend/tests/test_evaluation_phase_ef05.py \
  backend/tests/test_evaluation_phase_ef05_operation.py \
  backend/tests/test_evaluation_phase_ef05_mutations.py \
  backend/tests/test_evaluation_phase_ef04.py \
  backend/tests/test_evaluation_phase_ef04_mutations.py \
  backend/tests/test_evaluation_phase_ef02.py \
  backend/tests/test_evaluation_phase_ef03.py \
  backend/tests/test_evaluation_phase_ef02_mutations.py \
  backend/tests/test_evaluation_phase_ef03_mutations.py \
  backend/tests/test_evaluation_phase_a.py \
  backend/tests/test_evaluation_phase_b.py \
  backend/tests/test_evaluation_phase_c.py \
  backend/tests/test_evaluation_phase_c2.py \
  backend/tests/test_evaluation_phase_c_hardening.py \
  backend/tests/test_evaluation_phase_d.py \
  backend/tests/test_evaluation_phase_d1.py \
  backend/tests/test_evaluation_phase_d2.py \
  -v --tb=short < /tmp/ef05-run.py > /tmp/ef05-final.log 2>&1
```

O script temporário de entrada, reproduzível, contém:

```python
import os, sys, socket

os.environ.update(
    DJANGO_SETTINGS_MODULE="config.settings.test",
    DB_NAME="clarus_ef05_offline",
    DB_USER="synthetic",
    DB_PASSWORD="synthetic",
    DB_HOST="127.0.0.1",
    DB_PORT="1",
)


def forbidden(*a, **kw):
    raise RuntimeError("EF05 offline network guard")


socket.socket.connect = forbidden
import openai

openai.OpenAI.__init__ = forbidden
openai.AsyncOpenAI.__init__ = forbidden
from django.db.backends.base.base import BaseDatabaseWrapper
from django.db import OperationalError


def no_db(*a, **kw):
    raise OperationalError("EF05 offline database guard")


BaseDatabaseWrapper.ensure_connection = no_db
import pytest

raise SystemExit(pytest.main(sys.argv[1:]))
```

Os processos isolados e o oracle mantêm seus próprios guardas aprovados. O bloqueio de banco não transforma nenhum teste PostgreSQL em passe. A primeira coleta consolidada selecionou **1.576 testes**; E-F05 será reexecutada separadamente após o reforço de ACL, sem duplicar crédito; resultados finais abaixo são desta execução.

| Grupo | Passed | Failed | Skipped | Estado |
|---|---|---|---|---|
| E-F05 puro/controlador/mutações (V3 final) | 108 | 0 | 0 | aprovado, 761,37 s, exit 0 |
| E-F04 + mutações + golden | 131 | 0 | 1 | etapa concluída na execução consolidada |
| E-F02/E-F03 funcionais + mutações | 203 | 1 | 0 | timeout E-F02 openai; reproduzido na base |
| A–D offline/comparison/1 | 1.137 | 0 | 0 | aprovado |


Execução consolidada principal encerrada: **1.574 passed, 1 failed, 1 skipped; 5.253,33 s (1:27:33), exit 1**. Inclui 103 testes E-F05 de uma versão intermediária, que são excluídos do crédito final. Substituindo-os pelos 108 testes V3 da fonte final: **1.579 testes distintos aprovados, 1 failed e 1 skipped**, total **1.581 nodos distintos**. Repetições e diagnósticos não são somados como testes novos. O skip é `test_H1_symlink_escape`, por privilégio de criação de symlink no Windows; não é contado como passe.

Detalhamento da regressão, extraído das linhas desta execução:

| Arquivo/grupo | Passed | Failed | Skipped |
|---|---|---|---|
| E-F05 puro V3 | 60 | 0 | 0 |
| E-F05 operação V3 | 37 | 0 | 0 |
| E-F05 mutações V3 | 11 | 0 | 0 |
| E-F04 funcional | 113 | 0 | 1 |
| E-F04 mutações | 18 | 0 | 0 |
| E-F02 funcional | 86 | 1 | 0 |
| E-F03 funcional | 90 | 0 | 0 |
| E-F02 mutações | 12 | 0 | 0 |
| E-F03 mutações | 15 | 0 | 0 |
| A/B/C/C.2/C hardening/D/D.1/D.2 | 1.137 | 0 | 0 |

Exploratórias, sem somar novamente: predicado inicial **53 passed**; predicado/controlador inicial **79 passed, 1 failed**, 252,82 s; mutações iniciais **11 passed**, 66,74 s. A falha exploratória era `KeyError: recall_at_5` no harness A1: o campo real é `retrieval.metrics.mrr_at_20`. Corrigido o teste, sem alteração de métrica, E-F04 ou contrato. A rodada final inclui o A1 corrigido e os controles adicionais de fronteira/malformados; somente esses resultados fecham o aceite.

Após a inspeção da ACL padrão, o controlador foi reforçado e os três arquivos E-F05 foram reexecutados integralmente na versão final (V2): **105 passed, 0 failed, 0 skipped, 658,50 s, exit 0**. Por arquivo: predicado **57**, operação **37**, mutações **11**. O teste Windows de DACL foi executado, sem skip. A versão anterior dos 103 testes E-F05 no comando consolidado não recebe crédito duplicado. As regressões aprovadas antigas continuam no mesmo comando consolidado e seus bytes não foram alterados pelo reforço do controlador novo.

Comando V2 efetivamente executado:

```bash
../Clarus/venv/Scripts/python.exe -u -c "import sys; exec(sys.stdin.read())" \
  backend/tests/test_evaluation_phase_ef05.py \
  backend/tests/test_evaluation_phase_ef05_operation.py \
  backend/tests/test_evaluation_phase_ef05_mutations.py \
  -v --tb=short < /tmp/ef05-run.py > /tmp/ef05-final-v2.log 2>&1
```

Os cinco hashes Python V2 foram congelados antes da execução e conferidos após seus 105 testes. Depois, uma revisão da taxonomia eliminou source_run_changed espúrio em falhas anteriores à leitura/conferência: um slot com erro e sem retorno já bloqueia a operação pelo motivo específico. Nenhuma condição positiva foi removida. Acrescentados três controles e iniciada V3 integral E-F05 na versão final, com 108 testes coletados. Comando idêntico à V2, alterando somente o log para /tmp/ef05-final-v3.log. A prontidão usa exclusivamente V3 para E-F05; V2 é evidência intermediária e não é somada. Hashes finais do §23 congelados antes da V3: **108 passed, 0 failed, 0 skipped; 761,37 s; exit 0. Por arquivo: predicado 60, operação 37 e mutações 11. Todos os cinco hashes finais conferidos após os testes**.

Probe suplementar executado com `python3 /tmp/ef05-posix-smoke.py` (CPython 3.12 WSL, exit 0): o módulo puro foi importado sem Django/OpenAI; evidência sintética foi preparada antes dos bloqueios; duas decisões positivas determinísticas e uma negativa de fingerprint passaram com sentinelas em open, Path.read_bytes/read_text, socket.connect e subprocess.run/Popen. O mesmo probe executou o helper de restrição extraído por AST dos bytes finais e mediu diretório 0700 e snapshot exclusivo 0600 em /tmp, com remoção ao sair. Saídas apenas PASS, sem dados privados. Não é somado à contagem pytest nem apresentado como integração scorer/host POSIX.

**Não executados:** suíte backend completa, testes específicos C/C.2/hardening com PostgreSQL/pgvector, PostgreSQL real, holdout, runs reais/pagas, OpenAI. `psql`/Podman não disponíveis; o comando Docker detectado retorna que não há integração Docker nesta distribuição WSL. Não foram alteradas configurações do host nem iniciados serviços. Esses limites não são skips/passes disfarçados.


### Diagnóstico histórico da regressão E-F02 — execuções Codex sob carga

O controle original `test_prohibited_module_is_detected[openai]` falhou na execução consolidada: esperava `operational_boundary_violated`, mas recebeu `timeout` no limite original de 30 segundos. Não se conta esse timeout como prova de que o import proibido foi completamente exercitado. A falha não produziu avaliação nem sucesso, e nenhuma chamada à API OpenAI foi realizada.

Repetição isolada, sem alteração de código/expectativa/limite: **1 failed, 48,23 s**, com o mesmo timeout. Comando: invocação comum do §17 com somente `'backend/tests/test_evaluation_phase_ef02.py::test_prohibited_module_is_detected[openai]' -v --tb=long`; log local sanitizado para excluir argumentos da fixture, sem payload incorporado neste relatório.

Controle da base: `git archive` de `6b86603fc7e6ab1786535ca6a882cfc5503fec2a` extraído em diretório temporário fora dos worktrees; ausência de uniformity.py/evaluator_uniformity.py conferida; mesmo venv, teste original, guardas offline e timeout de 30 segundos. O harness usa `CLARUS_EF02_TEST_GIT_DIR`, já suportado pelos testes aprovados, para ler os objetos históricos sem fabricar `.git` ou alterar metadados. Resultado: **1 failed, 47,30 s**, mesmo `timeout` em lugar de `operational_boundary_violated`, exit pytest 1. A primeira tentativa desse probe teve erro de setup pela ausência de `.git` no archive e não constitui evidência da propriedade; foi corrigida somente no harness temporário. A base não recebeu arquivo E-F05 ou alteração de código.

Comandos de diagnóstico: `../Clarus/venv/Scripts/python.exe -u -c "import sys; exec(sys.stdin.read())" < /tmp/ef05-baseline-probe-v2.py > /tmp/ef05-baseline-openai-v2.log 2>&1`; a repetição executa o teste dentro do archive e registra explicitamente seu exit 1. O wrapper externo somente garante remoção do diretório temporário; não converte a falha pytest em passe.

Esses diagnósticos registram falhas na base aprovada sob carga do host, conforme a atribuição corrigida pela revisão independente (§26). Não demonstram falha determinística em host ocioso. Não demonstram uma nova falha funcional E-F05, nem substituem o controle oficial por uma expectativa mais fraca. Nenhum timeout foi ampliado, teste/scorer/identidade foi alterado ou dependência instalada. O restante da execução consolidada foi concluído e não apresentou outra falha. Uma última repetição do mesmo teste no worktree E-F05 começou cerca de 30 segundos após a regressão consolidada e se sobrepôs ao check Django final, conforme a revisão; portanto, não foi uma execução comprovadamente idle. Manteve os 30 segundos e também falhou: **1 failed, 78,33 s, exit 1**. Comando comum com somente `'backend/tests/test_evaluation_phase_ef02.py::test_prohibited_module_is_detected[openai]' -v --tb=short`, log `/tmp/ef05-ef02-openai-idle.log` (nome histórico do arquivo, não evidência de host ocioso). Nenhum desses faileds é convertido em skipped ou passe por equivalência de códigos. A investigação/correção desse limite ambiental deve ocorrer sem enfraquecer o controle e, se exigir alteração de componente aprovado, fora desta E-F05. Naquela entrega do Codex, a pendência manteve AC-20 parcial e o status parcial histórico. O encerramento independente posterior está no §26.

## 18. Static Checks

| Check | Resultado desta execução |
|---|---|
| `../Clarus/venv/Scripts/ruff.exe check .` | All checks passed |
| `../Clarus/venv/Scripts/ruff.exe format --check .` | 449 files already formatted |
| Django `call_command('check')` | System check identified no issues (0 silenced) |
| Django `call_command('makemigrations', check=True, dry_run=True)` | No changes detected; histórico DB não consultado pelo guarda offline |
| `git --no-optional-locks diff --check` | exit 0, sem erros |
| Conteúdo dos arquivos untracked | leitura integral, Ruff/AST e scan dos seis arquivos: newline final e ausência de whitespace final; aprovado |

Checks Django equivalentes a `python manage.py check` e `python manage.py makemigrations --check --dry-run`, com `config.settings.test`, os mesmos guardas e variáveis sintéticas acima, `backend` no sys.path e `django.setup()` antes de call_command. Comando: `../Clarus/venv/Scripts/python.exe -u -c "import sys; exec(sys.stdin.read())" < /tmp/ef05-check.py`, repetido no encerramento com log `/tmp/ef05-check-final.log`, exit 0. O warning de histórico de migrations indisponível é explícito; não certifica o histórico PostgreSQL.

## 19. Privacy

Nenhum payload de run, resposta, contexto, chunk, caminho privado, credencial, hostname ou inventário de identidade é incluído no resultado E-F05 ou neste relatório. Testes exercitam canárias em campos extras e mensagens de erro; a projeção explícita e os códigos finitos removem esses dados, inclusive SHA/run_id retornados malformados.

Não há publicação automática, export, endpoint ou consumo pelo comparador. O único Markdown persistido é este relatório técnico autorizado, sem um artefato operacional E-F05. Relatórios privados E-F04 herdados continuam privados; sua existência não é prova. Logs/snapshots de desenvolvimento temporários não integram o inventário Git.

## 20. Limitations

**A E-F05 não demonstra comparabilidade de mudanças no código do RAG/SUT.** O registro E-F04 cobre um conjunto finito de contratos históricos, com código relevante do SUT idêntico. Alterações desse código exigem contrato e decisão posteriores.

Permanecem: proveniência histórica autodeclarada; commits/blobs não autenticam quem executou; ausência de selo de run; observações coerentemente falsificadas podem ser indistinguíveis; ND-03 é derivada; extração e inventário cobrem o caminho observado; limitações do observador Python, código nativo e janela final E-F03; host controlado, sem atestação/sandbox universal; TOCTOU conforme §8; plataforma Windows exercitada, sem garantia irrestrita cross-host; dependência dos artefatos externos para reavaliação futura; ranking histórico parcialmente verificável; dados sintéticos e ausência de adjudicação semântica humana.

Igualdade canônica não comprova correção, captura autêntica, causalidade, ausência de regressão ou generalização. Nenhum holdout foi validado. Uniformidade não aprova baseline ou acesso ao T10. Resultados persistidos falsificados ou código hostil no mesmo processo não são autenticados pelo predicado puro.

## 21. Pending Decisions

D-N06 e E-F06 (contratos/leitores/versionamento), D-N09 (aceitação de riscos), D-N10 (pacote obrigatório antes de baseline), PD-09 (aprovação de baselines), PD-10 definitivo (retenção/compartilhamento), LIMITED, avaliação empírica e revisão humana permanecem pendentes. Nenhuma decisão de baseline, publicação ou produção tomada. Extensão de produtores para código SUT alterado e política cross-host exigem decisão/feature próprias. Não foi iniciada E-F06.

## 22. Acceptance Criteria

| AC | Estado | Evidência |
|---|---|---|
| AC-01 | PASS | A1, §§4–7; sem integração |
| AC-02 | PASS | predicado stdlib, determinismo e AST, §§6/17 |
| AC-03 | PASS | chamadas contemporâneas de todos os slots elegíveis, §§7/10 |
| AC-04 | PASS | ausência de reader de reports; A1/M09 |
| AC-05 | PASS | guardas R1–R7, §9 |
| AC-06 | PASS | VERIFIED e unicidade em todos os casos, positivos reais |
| AC-07 | PASS | misturas inválidas e falha parcial, §§11–12 |
| AC-08 | PASS | população mista real e M04 |
| AC-09 | PASS | snapshot/SHA/run_id, M06/M07 |
| AC-10 | PASS | literal diferente, M05 |
| AC-11 | PASS | evidência/caso/população ausentes |
| AC-12 | PASS | semântica e precedência explícitas, §6 |
| AC-13 | PASS | valor constante, teste de forma e M10 |
| AC-14 | PASS | nenhum writer/artefato operacional E-F05 |
| AC-15 | PASS | nenhum arquivo/schema público alterado |
| AC-16 | PASS | nenhum consumidor T10 |
| AC-17 | PASS | PRODUCERS intacto, §14 |
| AC-18 | PASS — código preservado | zero delta E-F02/03/04, goldens e controles de identidade; limitação de validação em AC-20 |
| AC-19 | PASS | onze mutantes focais, §13 |
| AC-20 | PARTIAL na execução Codex; revisão no §26 | 1.137 A–D aprovados, E-F04 e E-F03 aprovadas; E-F02 tem timeout openai reproduzido na base, §17 |
| AC-21 | PASS | reader dev-only; holdout recusado antes do scorer |
| AC-22 | PASS | guardas OpenAI/rede; somente sintéticos offline |
| AC-23 | PASS | pendências explícitas, §21 |
| AC-24 | PASS — conteúdo e estado Git lógico | três worktrees preservados; variação binária de cache do índice E-F04 explicitada no §24 |
| AC-25 | PASS | HEAD/staging mantidos; sem staging/commit/push nos quatro worktrees |
| AC-26 | PASS | este relatório de 25 seções, incluindo auditoria abaixo |

Auditoria de confiança, respondida no contexto da API controlada:

| # | Pergunta | Resposta |
|---|---|---|
| 1 | Positivo usando relatórios antigos? | Não pela API; não há reader/caminho de entrada para reports. A1/M09 |
| 2 | Positivo sem executar E-F04? | Não pelo controlador; simulação de evidência pura não autentica eventos, conforme §6. M09 testa a supressão |
| 3 | Run inválida ignorada? | Não; cada slot permanece contabilizado |
| 4 | not_reevaluated pode desaparecer? | Não sem falhar IDs/denominador/contagens e estado por caso |
| 5 | Só primeiro fingerprint? | Não; todos os casos/runs, M08 |
| 6 | UNVERIFIED promovido? | Não; rótulo e integridade exigidos, M01 |
| 7 | Dois fingerprints passam? | Não; M03 e última run divergente |
| 8 | Dois literais passam? | Não; M05 |
| 9 | Trocar fonte após validação? | Troca persistente exercitada é detectada; bytes entregues estão em snapshot. Intervenção/restauração entre amostras não é universalmente excluída, §8 |
| 10 | SHA E-F04 confrontado com bytes? | Sim; original, snapshot e retorno exigidos, M06 |
| 11 | run_id vinculado à fonte? | Sim; extraído do snapshot estrito, retorno confrontado e duplicatas recusadas, M07 |
| 12 | Falha intermediária gera parcial positivo? | Não; todos os slots avaliados e M11 |
| 13 | Holdout pode passar? | Não; recusa dev-only antes de scoring |
| 14 | Produtor desconhecido pode passar? | Não; registro E-F04 sem ampliação |
| 15 | Predicado I/O/métricas? | Não; stdlib pura e hashes já produzidos |
| 16 | Código novo importa comparador? | Não |
| 17 | Artefato persistente E-F05? | Não; apenas relatório técnico solicitado; persistência operacional só a herdada E-F04 |
| 18 | Comparabilidade afirmada? | Não; not_assessed em todos os estados |
| 19 | E-F02/03/04 alteradas? | Não; nenhum arquivo aprovado no delta |
| 20 | Contrato público modificado? | Não |

## 23. Files Changed

Todos novos e untracked; nenhum arquivo preexistente alterado:

| Arquivo | Justificativa |
|---|---|
| `backend/apps/documents/evaluation/uniformity.py` | Predicado puro, evidências internas e códigos/projeção |
| `backend/apps/documents/evaluation/evaluator_uniformity.py` | Controlador local e snapshots |
| `backend/tests/test_evaluation_phase_ef05.py` | Positivos/negativos puros, denominador, vínculos e determinismo |
| `backend/tests/test_evaluation_phase_ef05_operation.py` | Integração real, fonte, falhas, privacidade e adversariais |
| `backend/tests/test_evaluation_phase_ef05_mutations.py` | Onze mutantes isolados em memória |
| `backend/evaluation/PHASE_E_F05_REPORT.md` | Relatório técnico autorizado |

Hashes dos cinco arquivos Python congelados para a execução consolidada:

| Arquivo Python | SHA-256 |
|---|---|
| `uniformity.py` | `323e4130b0f71cb4d76e366c50c008e0ed35ba522e17b1473892551cc0d64b3c` |
| `evaluator_uniformity.py` | `23239c98f87dd70d9397f5ff379fe4fc1e74f46f75a41a08177699c18f73345f` |
| `test_evaluation_phase_ef05.py` | `2735359886da9099e465220b52763fa66bdd4cf87ebdb563490a5299dec9def8` |
| `test_evaluation_phase_ef05_operation.py` | `e86740568789e58b93ce283a3d1e6ecdbeb263c410bd6f48da6ea0883ccd8404` |
| `test_evaluation_phase_ef05_mutations.py` | `2dd5aa1ab0bd7eec300a01ac789dd47db8e2186345bc330dab7ee5122b41af41` |


## 24. Git Final State — histórico da entrega Codex anterior à revisão

Auditoria final executada após todas as regressões e diagnósticos: HEAD/branch/status/cached/lock e hashes dos 14 arquivos originais conferem com o snapshot inicial. Os cinco arquivos Python finais conferem com os hashes congelados antes da V3. Nenhum arquivo preexistente do worktree E-F05 foi alterado.

| Worktree | HEAD final | Estado final |
|---|---|---|
| Clarus | ff07f4b270c0254d44f657cd40268d360167ebd8 | mesmos 7 M + 7 untracked; 14/14 hashes idênticos; staging vazio |
| clarus-bk020-e-f01 | b77ce5d86525e84bf30841b7a3eb6ace68bdd048 | limpo; lock administrativo intacto; staging vazio |
| clarus-bk020-e-f04 | 6b86603fc7e6ab1786535ca6a882cfc5503fec2a | limpo; staging vazio; bytes dos três Python aprovados também iguais aos hashes C01/C02 |
| clarus-bk020-e-f05 | 6b86603fc7e6ab1786535ca6a882cfc5503fec2a | branch feat/bk-020-e-f05-evaluator-uniformity; somente os seis untracked do §23; staging vazio |

Hashes binários medidos nesta sessão: índice original `47a24eed2f08eafc8c1692a2405f2ab8f06788c9aa676b17beadcaaae6d77bfd` e E-F01 `0d547efa4ddd617bded1ea317063d4920775e3ff7c121ecb0bbf3ae007eef3f8`, ambos idênticos ao snapshot inicial. E-F04 passou de `f7954aaea192472f48567e56d73d212173f0f925739041681737bba4fa1ff9f3` para `b6a52cd23bae91541c31f29ad740c93d90bf86c55af955c72566a0608e6b669b`, sem qualquer mudança em mode/blob/path das 566 entradas ou no staging. Essa variação administrativa não é omitida nem foi revertida manualmente.

A comparação dos três worktrees anteriores considera HEAD/branch, status, staging lógico, hashes dos 14 arquivos originais e lock. Auditoria lógica dos índices: original 544 entradas, E-F01 561 e E-F04 566; todas em estágio zero, mode/blob/path idênticos ao HEAD. A mudança binária de índice E-F04 é registrada, sem confundi-la com staging nem prometer preservação binária desse cache. Original/E-F01 mantêm os hashes binários iniciais.

Os testes E-F03 existentes e o controle P4 usam repositórios sintéticos independentes descartáveis, onde helpers de teste criam histórias Git locais; isso não cria staging/commits em nenhum dos quatro worktrees nem muda o histórico compartilhado. Não houve commits/staging/push de desenvolvimento. Nenhum lock foi removido ou alterado e não houve reparo automático de metadados.

## 25. Final Status — histórico da entrega Codex anterior à revisão

**PARTIAL — REMAINING ISSUES (histórico; superado pelo encerramento independente do §26)**

A implementação A1 está concluída: predicado puro, controlador contemporâneo, snapshots/vínculos, R1–R7, motivos conservadores, 108 testes finais e 11 mutações críticas detectadas. Fonte final congelada e preservação dos quatro worktrees conferidas; nenhum staging/commit/push de desenvolvimento.

A pendência é exclusivamente a validação AC-20: o controle legado E-F02 `test_prohibited_module_is_detected[openai]` não conclui o import instrumentado antes do timeout original de 30 segundos, também na base aprovada sem E-F05 e na repetição isolada final. Não houve falso positivo de uniformidade ou chamada à API OpenAI. Essa falha não é escondida por aumento de timeout, alteração de expectativa, skip ou mudança do scorer/identidade. Na entrega original, o Codex não declarou READY FOR INDEPENDENT REVIEW com essa pendência aberta. O veredito independente posterior aceitou a limitação documentada (§26), sem alterar os resultados históricos.

Naquela entrega, todo o trabalho independente e seguro autorizado na E-F05 havia sido concluído, e a E-F06 ainda não havia sido iniciada. A correção ambiental ou eventual manutenção de componente aprovado exige tratamento posterior no escopo correspondente. A conclusão técnica continua limitada a uniform_reproduction_established com methodological_comparability=not_assessed; não há autenticidade histórica, comparabilidade metodológica, baseline ou autorização T10.


## 26. Atualização pós-revisão — encerramento da E-F05 e F-01

**APPROVED WITH DOCUMENTED LIMITATIONS. TECHNICALLY CLOSED WITH DOCUMENTED LIMITATIONS.** Este é o veredito de encerramento da E-F05 após revisão independente; o estado parcial e os HEADs dos §§24–25 descrevem a entrega anterior do Codex.

Fonte: revisão independente Claude, sessão `1f7dd7a6-7e42-4a9c-8249-362280e60f46`, linha 748 da transcrição local; SHA-256 do texto UTF-8 `6729045ff4d5858febf61e17ec161b1e60982c35cc10c8ff77a48a3ef4b58dac`. A revisão foi consultada por leitura nesta C01; suas execuções não são apresentadas como execuções novas do Codex.

### Correção F-01: timeout legado e condições do host

O teste E-F02 `test_prohibited_module_is_detected[openai]` é sensível à carga do host. A revisão observou passes sem carga elevada tanto na candidata quanto na base anterior `6b86603`, e timeout sob sobrecarga forte nos dois estados. As repetições Codex e o probe da base ocorreram sob carga; a repetição cujo log foi chamado `idle` também se sobrepôs ao check Django final. Encerrar a suíte consolidada não demonstrava que o host estivesse ocioso.

Num diagnóstico descartável da revisão, com orçamento maior de 300 s, o filho terminou em cerca de 66 s e reportou corretamente `operational_boundary_violated`, incluindo `openai` nos módulos proibidos. Esse diagnóstico explica a margem do controle; não altera nem substitui o teste oficial de 30 s. O timeout continua sem produzir avaliação positiva.

Permanecem como **failed** as execuções Codex registradas no §17: repetição de 48,23 s, probe da base de 47,30 s e repetição final de 78,33 s, além da falha consolidada. A revisão independente classificou a fragilidade como preexistente e dependente de carga, sem regressão funcional introduzida pela E-F05. Não houve alteração de timeout, expectativa ou código do teste legado nesta C01.

### Encerramento Git após revisão

| Commit local | Conteúdo |
|---|---|
| `279b4b0` | Predicado puro de uniformidade |
| `24abfcf` | Controlador de reavaliação contemporânea |
| `2ffb2d6` | Testes mutacionais |
| `0be3f13` | Relatório e limitações |

A revisão encerrou a branch `feat/bk-020-e-f05-evaluator-uniformity` em `0be3f13`, limpa, staging vazio e sem push. Isso atualiza a situação documental da E-F05 sem apagar o estado pré-revisão nem atribuir os commits à execução original do Codex.

Os findings LOW remanescentes foram separados: F-01 documental, corrigido nesta atualização; F-02 de taxonomia de cleanup, tratado na C01 (§27). A aprovação original permanece limitada a A1: uniformidade não é comparabilidade metodológica, identidade do SUT, baseline ou integração T10. Conforme autorização desta C01, a E-F06/S3 já foi encerrada separadamente como APPROVED WITH DOCUMENTED LIMITATIONS em `481ff7a`; não se reabre seu escopo.

## 27. E-F05-C01 — correção pontual pós-revisão

### Escopo, causa e solução

Somente F-01 e F-02. A C01 parte da E-F06 aprovada, commit completo `481ff7a90921d6910ee4b51cb317eaefe56dbbd2`, em worktree exclusivo `clarus-bk020-e-f05-c01`, branch `fix/bk-020-e-f05-c01`, criado com Git WSL:

```bash
git worktree add -b fix/bk-020-e-f05-c01 ../clarus-bk020-e-f05-c01 481ff7a
```

F-02: o handler externo de falha de criação/saída do contexto temporário substituía `error` por `snapshot_failed`, mas preservava `ineligible=True` em bindings já recusados. O predicado existente prioriza a marca de domínio ao interpretar esse binding; com todos inelegíveis, retornava `not_applicable` e perdia o motivo operacional.

Correção mínima: nesse handler, `replace(b, error="snapshot_failed", ineligible=False)`. O evento final é uma falha operacional e todos os slots continuam representados. Não se altera o predicado nem sua precedência aprovada; inelegibilidade com cleanup bem-sucedido continua `not_applicable`. Quando cleanup falha, prevalece `not_established` com `snapshot_failed`, inclusive para conjuntos integralmente inelegíveis.

O handler já substituía os erros anteriores por `snapshot_failed`; esta C01 não adiciona acumulação de motivos nem modifica essa precedência. O caso misto sem falha de cleanup conserva o motivo de inelegibilidade junto ao erro operacional. Não há novos campos, estados públicos, persistência E-F05 ou consumo pelo comparador.

### Evidência de regressão e validação

Os testes novos estão em `test_evaluation_phase_ef05_c01.py` (15 casos). A regressão decisiva usa leitura E-F04 real sobre dois arquivos JSON fora do contrato (`{}`), portanto ambos recusados como `invalid_structure`, sem chamada à API de reavaliação. Uma subclasse de `TemporaryDirectory` executa cleanup real e injeta uma exceção no método `cleanup`, alcançando a saída real do contexto. Os snapshots sintéticos são removidos pelo teste; a falha do sistema operacional não é medida, apenas o sinal operacional observado pelo controlador.

São exercitados os três tipos já tratados pelo handler (OSError, ValueError, TypeError), cleanup bem-sucedido, conjuntos integralmente inelegíveis na API, conjunto misto inelegível/elegível, inelegível/falha operacional, duas falhas operacionais e controle positivo sintético. Os últimos usam fakes explícitos na fronteira E-F04 e o predicado verdadeiro; não são apresentados como reprodução real do scorer. O controle histórico puro de precedência também foi reexecutado.

O teste mutacional restaura somente a omissão de `ineligible=False` em um módulo compilado em memória. O mesmo probe passa no código corrigido, falha no mutante especificamente por `cleanup operational failure misclassified`, e passa novamente no código corrigido. Nenhum mutante é escrito sobre a produção.

| Etapa executada nesta C01 | Resultado real | Duração / log |
|---|---|---|
| Regressão OSError antes da correção | **1 failed**, por `not_applicable` em vez de `not_established`; exit 1 esperado no diagnóstico | 3,09 s pytest / 6,79 s harness; `/tmp/ef05-c01-red.log` |
| Novos testes + precedência histórica focal | **16 passed**, 0 failed/skipped; inclui mutação de restauração | 3,31 s pytest / 4,51 s harness; `/tmp/ef05-c01-focal.log` |
| E-F05 completa + C01 | **123 passed**, 0 failed/skipped; exit 0 | 933,50 s pytest (15min33s), 936,48 s harness; `/tmp/ef05-c01-full.log` |
| E-F06 — três arquivos de guardas | **101 passed**, 0 failed/skipped; exit 0 | 58,36 s pytest / 61,97 s harness; `/tmp/ef05-c01-ef06.log` |
| Ruff check/format | `check .`: All checks passed; `format --check .`: 455 files already formatted, ambos exit 0 | 0,86 s / 0,43 s; `/tmp/ef05-c01-ruff-check.log`, `/tmp/ef05-c01-ruff-format.log` |
| Git diff/whitespace e preservação | Sem erros; cinco worktrees anteriores preservados | Auditoria final descrita abaixo; `/tmp/ef05-c01-preservation-final.log` |

Comando da execução E-F05 completa, usando o venv existente, sem instalação de dependências:

```bash
../Clarus/venv/Scripts/python.exe -u -c "import sys; exec(sys.stdin.read())" \
  backend/tests/test_evaluation_phase_ef05.py \
  backend/tests/test_evaluation_phase_ef05_operation.py \
  backend/tests/test_evaluation_phase_ef05_mutations.py \
  backend/tests/test_evaluation_phase_ef05_c01.py -q --tb=short \
  < /tmp/ef05-c01-run.py
```

O harness privado mantém `config.settings.test`, DB sintético em `127.0.0.1:1`, chave OpenAI vazia e guardas de socket, clientes OpenAI e conexão Django. A reavaliação real da suíte usa as fixtures offline aprovadas e o scorer isolado, sem provider real. Windows CPython 3.13.15 e pytest 9.1.1, via WSL; objetos Git lidos sem alterar metadados dos worktrees anteriores. Suítes executadas sequencialmente, sem carga artificial introduzida; não se afirma que a carga global do host tenha sido medida como idle.

**Não executados nesta C01:** regressões A–D e suítes E-F02/E-F03/E-F04 completas, inclusive o teste legado openai. Seus resultados do §17 e os diagnósticos da revisão no §26 são evidência histórica, não novos passes. Usar E-F04/scorer nos testes E-F05 não equivale a executar sua suíte completa. Nenhum holdout, baseline, avaliação paga, API OpenAI, migration ou publicação. Nenhum timeout/asserção E-F02 foi alterado.

### Preservação e limitações

A C01 conserva A1, R1–R7, a forma do resultado em memória e `methodological_comparability=not_assessed`. Não modifica scorer, identidade E-F03, E-F04, predicado `uniformity.py`, registro de produtores, comparador, `comparison/1`, CLI, teste legado E-F02 ou componentes E-F06. Sem integração T10, contrato novo, baseline ou autorização metodológica.

Persistem os limites de host controlado, verificações amostrais/TOCTOU, proveniência histórica autodeclarada e ausência de atestação universal do SUT/provider. Os controles sintéticos novos não provam uma reprodução real; os positivos com scorer real vêm da suíte E-F05 existente, efetivamente reexecutada nesta C01. Não houve avaliação paga nem holdout.

A suíte E-F05 herdou a escrita privada E-F04 nos controles reais. Após os testes, **18 diretórios de relatórios E-F04 desta execução foram removidos**, identificados por run_id + SHA-256 dos bytes das fixtures deste pytest e por criação posterior ao diretório de teste. A remoção limitou-se ao arquivo `reevaluation.json` e ao seu diretório vazio; dados anteriores/sem vínculo não foram alterados. Log sem payload: `/tmp/ef05-c01-report-cleanup.log`. Não se alterou o writer E-F04 para isso. Demais JSONs são fixtures temporárias pytest, não novos artefatos operacionais de produto.

Os helpers aprovados de teste podem criar uma história Git sintética em repositório temporário independente (controle P4); isso não cria staging/commits em nenhum worktree do projeto nem altera o histórico compartilhado. Nenhuma operação Git de desenvolvimento de staging, commit, push, merge, rebase, reset ou limpeza foi realizada.

A auditoria com Git WSL (`--no-optional-locks`) comparou `/tmp/ef05-c01-preservation-before.json` e `/tmp/ef05-c01-preservation-after.json`: igualdade integral de HEADs, branches, status, staging, hashes dos 14 arquivos originais, hashes binários dos cinco índices e conteúdo dos locks. Não houve divergência nem restauração de metadados.

| Worktree anterior | HEAD preservado | Estado preservado |
|---|---|---|
| `Clarus` | `ff07f4b` | mesmos 7 modificados + 7 untracked; 14/14 arquivos byte-idênticos, staging vazio |
| `clarus-bk020-e-f01` | `b77ce5d` | limpo, staging vazio e lock protetivo intacto |
| `clarus-bk020-e-f04` | `6b86603` | limpo, staging vazio |
| `clarus-bk020-e-f05` | `0be3f13` | limpo, staging vazio |
| `clarus-bk020-e-f06` | `481ff7a` | limpo, staging vazio |

### Arquivos alterados e estado final

Somente três arquivos no delta da C01:

| Arquivo | Alteração |
|---|---|
| `backend/apps/documents/evaluation/evaluator_uniformity.py` | Um ajuste semântico no handler operacional: limpar `ineligible` ao registrar `snapshot_failed` (com quebra de linha Ruff). |
| `backend/tests/test_evaluation_phase_ef05_c01.py` | Novo arquivo com regressão real de leitura/cleanup, controles de precedência e mutação de restauração do defeito. |
| `backend/evaluation/PHASE_E_F05_REPORT.md` | Correção F-01, encerramento pós-revisão distinguido do histórico e relatório C01. |

Fonte funcional congelada e reconferida após os testes: controlador SHA-256 `d141eb05e6f5a1a5f17addc9c9d9e53f7d3efe4c506ff9fa530b9be2098a842e`; novo teste SHA-256 `9babf285fb9f549699bde3d662ecf3fea184c90d6aebe0dec4d97625ce0df149`. A documentação histórica de hashes anterior permanece identificada como histórica.

**224 testes distintos aprovados** nesta C01: 123 E-F05/C01 + 101 E-F06. Os 16 controles focais são subconjunto desses testes e não são somados novamente. A execução vermelha pré-correção permanece registrada como falha diagnóstica, não passe. As execuções pytest emitiram um warning de reescrita de `anyio` previamente importado pelo harness; nenhum failed/skip nas execuções verdes.

F-01 corrigido documentalmente; F-02 corrigido funcionalmente e detectável por regressão/mutação. Inelegibilidade legítima conserva `not_applicable`; falha de cleanup retorna `not_established` com `snapshot_failed`; ausência de positivo indevido verificada. Contratos públicos, comparação, produtores, H4 anterior fora do controlador e worktrees preservados. E-F06 sem regressão nos testes executados. A–D e E-F02/E-F03/E-F04 completas não reexecutadas; nenhuma aprovação nova atribuída à evidência histórica.

Git final C01: branch `fix/bk-020-e-f05-c01`, HEAD/base `481ff7a90921d6910ee4b51cb317eaefe56dbbd2`; dois arquivos modificados e somente o novo teste untracked. `diff --cached` vazio, nenhum staging/commit/push de desenvolvimento. Inspeção de untracked por conteúdo/whitespace além de `git diff --check`; nenhum arquivo adicional de entrega.

**Status da E-F05-C01: READY FOR INDEPENDENT REVIEW.** A aprovação técnica da C01 e eventuais commits locais continuam sob responsabilidade da revisão independente posterior; este status não é aprovação da correção.
