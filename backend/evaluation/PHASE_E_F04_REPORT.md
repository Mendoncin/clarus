# BK-020 E-F04 — Reavaliação offline de observações congeladas

> Atualização C01: a revisão independente aprovou a E-F04 como **APPROVED WITH DOCUMENTED LIMITATIONS** e autorizou quatro findings LOW. Os §§1–30 preservam o registro histórico, com a correção de A4 nos §§17/22/27. A execução e o estado da C01 estão no §31; a C01 exige revisão própria.

> Atualização C02 — C01-R1: a revisão independente da C01 concluiu **CHANGES REQUIRED** exclusivamente pela descrição de A4; F-1, F-2 e F-4 foram aprovados independentemente. A C02 corrige somente essa documentação, explicitando a condição de `comparable_prefix_observed` abaixo de `top_k`. A C02 permanece sujeita à revisão independente.

## 1. Executive Summary

T01–T06 implementadas e verificadas: **READY FOR INDEPENDENT REVIEW**. A rodada final E-F04 teve 116 passed/1 skipped; regressão A–D/E-F02/E-F03, 1.341 testes únicos aprovados após repetir o setup E-F02 sem alterar seus limites. Implementação exclusiva pela alternativa B, adapter validado. API interna `reevaluation.reevaluate(run_path, artifacts=..., git_root=..., timeout=30)`. O retorno é `(relatório sanitizado, novo caminho privado)`. Não há CLI, endpoint, migration, consumidor ou baseline novo. A pontuação ocorre exclusivamente pelo cliente E-F02/E-F03 e suas guardas aprovadas.

Os comandos e totais finais estão nos §§23–24/30. A aprovação da E-F04 depende de revisão independente; igualdade sintética não autentica captura histórica, não aprova comparabilidade e não aceita D-N09.

## 2. Git Baseline

Base: `b77ce5d86525e84bf30841b7a3eb6ace68bdd048`, branch H4 `feat/bk-020-e-f01-evaluator-boundary`, limpa. Original `Clarus`: `ff07f4b270c0254d44f657cd40268d360167ebd8`, branch `feat/bk-020-ai-evaluation`, 7 modificados + 7 untracked, staging vazio. Ambiente confirmado por `uname -a`: WSL2, Git Linux.

Foram consultados worktrees, status, branch, HEAD, log, diffs e untracked. A primeira coleta de hashes usou `python`, indisponível neste WSL, e não executou. A criação subsequente foi protegida pelo próprio `git worktree add -b`, que recusa branch/destino existentes; o diretório pai inspecionado não continha o destino. HEAD e commit-base já estavam comprovados. A coleta foi repetida com `python3` imediatamente após criar o worktree. Essa sequência não equivale a afirmar que houve snapshot de hashes antes da criação. Os 14 hashes obtidos coincidem com a preservação documentada da E-F01; seu inventário e conteúdo foram novamente confrontados ao final. As consultas iniciais sem `--no-optional-locks` podem atualizar stat-cache do index; não alteram staging. Consultas seguintes usam essa opção.

## 3. Worktree Creation

Comando executado a partir do H4: `git worktree add -b feat/bk-020-e-f04-offline-reevaluation ../clarus-bk020-e-f04 b77ce5d`.

Novo worktree irmão `clarus-bk020-e-f04`, branch `feat/bk-020-e-f04-offline-reevaluation`, HEAD diretamente na base aprovada. O lock administrativo H4 permanece `BK-020 E-F02 managed with WSL Git; preserve cross-environment worktree metadata`. Nenhum lock removido/reparado. O delta E+E.1 não foi copiado. Não houve staging, commit, push, PR, merge, rebase, reset, clean, GC ou prune nos worktrees de desenvolvimento.

## 4. Approved Decisions

Autoridade normativa: autorização do proprietário nesta sessão. D-N07 e ND-01–ND-06 estão formalmente aprovadas e prevalecem sobre recomendações anteriores. D-N07: falha integral de novas insuficiências/falhas; somente ausência histórica de avaliação permanece por caso. ND-01: literal do blob Git do commit limpo declarado. ND-02: EXT externo vinculado por digests. ND-03: geração derivada exclusivamente de `status == answered`, rotulada. ND-04: artefato interno privado separado. ND-05: igualdade canônica completa, sem tolerância. ND-06: produtores somente com evidência, sem regra por ancestralidade.

Consultados: `PHASE_E.md`, fontes E-F02/E-F03 e seus relatórios, implementação A–D, histórico Git e pré-análise E-F04 completa (§§4–16, 19–24). A pré-análise foi recuperada em leitura da sessão local `a65efcf1-c71c-4fab-b8ad-613cffb7f2d8`, linha 402, bloco 0, 46.302 caracteres; SHA-256 UTF-8 `1f388d78a9003877b5204611d175043d7538f54345a64651de6d80399fb57ffb`. Não foi copiada ao Git. Não foram encontrados anexos A–K independentes; as evidências técnicas foram reobtidas dos objetos e contratos reais. Nenhum AGENTS.md aplicável foi encontrado.

## 5. Architecture

`run/1 privado -> JSON/reader estrito -> produtor/Git/literal -> snapshot EXT validado -> adapter no pai -> scoring_client.run_scoring -> filho isolado aprovado -> comparação canônica -> relatório privado`.

O reader também recusa candidatos duplicados em casos declarados evaluated, pois o adapter histórico impede essa combinação. Nenhuma deduplicação é aplicada.

Reader, proveniência, snapshot, adapter e writer ficam em um único módulo Django-free, fora do fecho identificado. O filho não importa esse módulo. Validação/preparação aprovada também permanece no filho. Não há fallback nem chamada a `scoring.score` no pai. O módulo não importa runner, reporting, corpus operacional, RAG, ORM ou comparador.

## 6. T01 — Reader

Aceita exclusivamente `clarus.ai-evaluation.run/1` no formato endurecido comprovado. Envelope, casos, seleção, pipeline, resposta, consistência e linhas observadas usam campos fechados relevantes à semântica; metadados não consumidos não se tornam evidência. JSON usa decoder estrito aprovado: duplicatas, NaN, Infinity, overflow e surrogates inválidos são recusados. Limite da run: 32 MiB; protocolo por caso continua 4 MiB. Tipos errados/recursão resultam em erro fixo sanitizado.

Casos elegíveis precisam das seis observações obrigatórias, `case_digest`, avaliação histórica completa e snapshot final de tentativa bem-sucedida coerente. Não se pontuam snapshots de attempts. `null`, ausência e listas vazias são distinguidos: ausência/null de observação obrigatória bloqueia; lista observada vazia permanece vazia; `response.usage=null` é legítimo. Status técnico não é observação elegível desses produtores e é recusado. Nenhuma ausência é convertida em zero.

População vem somente de `selection.selected_case_ids`, preservando ordem e denominador; exige registro para todos. Apenas dev é autorizado. Configuração de seleção, status e completeness precisam ser coerentes com o produtor. Checkpoints sem prova suficiente são recusados; não se inventa outcome.

## 7. T02 — Provenance

Exige `dirty is False`, SHA completo em registro finito, objeto commit disponível e igualdade dos blobs produtores com o oráculo aprovado. Usa leitura Git não destrutiva por `cat-file --batch`, reutilizando o leitor E-F03; nenhuma execução/checkout de código histórico. Commit declarado permanece autodeclaração.

EXT é lido em bytes limitados e copiado para diretório privado temporário antes da pontuação. O filho lê esse snapshot, evitando troca acidental de edições entre casos. JSON de manifest/dataset/identities passa pelo decoder estrito. São confrontados referências da run e da chamada, aprovação efetiva do produtor histórico, digest do manifest, documentos, SHA-256 de bytes, digests de conteúdo conferidos antes da extração, texto processado, validação A completa, identities como projeção exata, `case_digest`, split/status e catálogo adversarial global. Spans, texto, escopo e coerência de chunk_id são conferidos também para o retrieval interno não pontuado.

## 8. T03 — Adapter

| Entrada do scorer | Origem comprovada |
|---|---|
| artifacts | snapshot EXT validado e referências iguais às persistidas |
| case_id | população histórica e caso do dataset validado |
| ranking_rows | diagnostic_ranking integral, na ordem original, com score/model |
| context_rows | effective_context integral; não deriva do ranking |
| source_rows | sources persistidas; escopos não recalculados |
| response.status/text | response.status e answer, renomeado sem trim |
| response.generation_performed | regra histórica `status == answered`; origem rotulada |
| insufficiency_answer | atribuição literal AST no blob histórico de rag.py |
| comparable | comparable_prefix_observed, conferido contra prefixo exato e top_k |

`internal_selection_diagnostics` não vira selection_trace. Não há ordenação, deduplicação, truncamento, preenchimento de observações nem execução nova do SUT. Falhas de startup, timeout, preparação, protocolo, pontuação ou identidade interrompem a operação sem arquivo de sucesso parcial. `UNVERIFIED` não é erro explícito de construção e permanece exatamente como retornado.

## 9. T04 — Private Report

Schema interno `clarus.internal.offline-reevaluation/1`, sem compromisso de API pública. Reporta origem/hash dos bytes, produtor, commit/dirty, EXT/digests, prova do literal, população completa, outcome original/posição, estado por caso, identity integral retornada, hashes canônicos completos e igualdade/divergência.

A avaliação completa é comparada em memória. O arquivo contém seus digests, preservando a identidade do resultado sem copiar canárias/literais e trechos que existem dentro de evaluation. A minimização do relatório não modifica o objeto comparado. Não contém respostas, perguntas, chunks/contexto, caminhos privados, IDs transitórios, usage/provider logs ou tracebacks. Razões históricas só são copiadas se pertencem ao vocabulário seguro conhecido; outras recebem `historical_reason_redacted`.

Seis estados independentes: suficiência, validade da pontuação, identidade por caso, integridade EXT, proveniência histórica autodeclarada/corroborada e comparabilidade `not_assessed`. Equivalência é independente de conclusão computacional. Zero casos elegíveis resulta em `not_checked`, nunca em igualdade fabricada.

Writer cria diretório temporário exclusivo privado, arquivo 0600, fsync, replace atômico e fsync de diretório em POSIX. Não recebe nome de saída do usuário, não pode sobrescrever input e rejeita temp root dentro do repositório. Em Windows, modos POSIX não comprovam ACL; aplica-se a privacidade herdada da pasta temporária do usuário. Não há publicação nem versionamento de reports gerados.

## 10. T05 — Historical Golden

`ef04_oracle.py` executa código extraído do objeto `ff07f4b` por `ef02_support.archive_reference`. Runner, adapters, métricas e ReportWriter são históricos. Fixtures fake aprovadas constroem objetos sintéticos em memória; nenhum PostgreSQL/provider externo é usado. O ReportWriter real persiste os arquivos; a E-F04 lê os bytes e usa `cases[].evaluation` efetivamente persistida como esperado.

O arquivo não é substituído por dict em memória. A proveniência Git no archive sem `.git` é explicitamente fake do teste, rotulada pelo propósito sintético; não prova autenticidade. O driver proíbe conexão de banco, construção OpenAI e socket.connect, e verifica origens e ausência de scorer/E-F04.

Cenários: 36/36 dev; answered; insufficient_context; prefixo divergente; contexto adversarial; retry transitório/sucesso; run incomplete mista; aborted; dry-run; dirty; duplicatas de candidatos, recusadas pelo adapter histórico antes da avaliação. AND/OR e contexto diferente do ranking são as estruturas reais do dataset aprovado. Fonte sem IDs usa controle derivado de observação, com divergência esperada: o produtor comprovado normalmente preenche esses IDs. Não se afirma golden de captura impossível. E+E.1 é controle sintético de formato proibido. c69298b é produzido em archive independente e recusado. Nenhum caso holdout é pontuado.

## 11. T06 — Regression

Suítes A, B, C, C.2, hardening offline C, D, D.1, D.2, E-F02 e E-F03, incluindo seus mutantes aprovados, executadas sem reescrever os testes existentes. Quantidades e limitações ambientais estão no §23. Nenhuma regressão PostgreSQL real foi requerida; suites PostgreSQL não são contadas como aprovadas sem execução.

## 12. Producer Compatibility

Registro finito:

| Commit completo | Variante | Prova |
|---|---|---|
| 44881d0cd1deae8f382f0dd19012086bdc2fc113 | phase-c-hardened | mesmos seis blobs produtores do oráculo |
| ff07f4b270c0254d44f657cd40268d360167ebd8 | phase-c-hardened | oráculo independente persistido |
| b77ce5d86525e84bf30841b7a3eb6ace68bdd048 | phase-c-hardened | mesmos seis blobs; E-F02/E-F03 não alteraram produtor |

Os seis blobs são runner.py, reporting.py, adapters.py, corpus.py, budget.py e rag.py. Sua identidade abrange gravação, limpeza/snapshot de retries, observação, tradução histórica e constantes de aprovação/literal. Código B relevante também foi inspecionado como inalterado. Não se admite genericamente qualquer descendente de 44881d0; outros commits, mesmo plausíveis, permanecem recusados até evidência e inclusão explícita. c69298b tem runner diferente, retries sem snapshots/limpeza comprovados e é recusado. E+E.1 dirty e campos adicionais evaluator/system_under_test são recusados. Fingerprint legado não é prova.

## 13. D-N07 Behavior

Cada outcome originalmente diferente de evaluated recebe not_reevaluated, motivo sanitizado, case_digest, posição e outcome original; sem identity executada, métrica ou zero. A população não diminui. Caso elegível insuficiente, artefato inválido ou erro novo do scorer bloqueia toda operação e não chama o writer. Falha tardia após sucesso anterior também bloqueia. Divergência canônica é conclusão computacional com equivalência divergent, não aprovação histórica. Métricas N/A/inconclusive legítimas não são tratadas como falta de observação.

## 14. Literal Provenance

Origem exclusiva: `backend/apps/documents/rag.py@code.commit`, constante INSUFFICIENT_CONTEXT_ANSWER. AST identifica uma única atribuição literal incondicional; `ast.literal_eval` não executa código. Chamadas, aliases, múltiplas atribuições ou constante ausente são recusados. O valor textual não é copiado para o relatório; constam commit, referência lógica, hash do blob, hash UTF-8 do valor, método e estado. Teste com checkout descartável de literal diferente demonstra uso do Git histórico. O commit não autentica a execução declarada. Para os três commits aceitos, SHA-256 do blob = `00999edf540ab606523d464babf49d624686c4cded451aaabdf84c19dd30107e`; SHA-256 UTF-8 do valor = `94cacf79b1ac2e98ea6647183230e31539bb8f9b76a8ef538647f09ed4921113`.

## 15. External Artifacts

Somente dataset 2.0.0 e corpus 1.0.0 efetivamente aprovados pelo corpus.py histórico são aceitos, por tuplas completas e digests, não por nome/versão/constante atual. Dataset re-selado é recusado mesmo coerente internamente. Manifest precisa do digest canônico da run e mesmos documentos. Cada arquivo é verificado por bytes e extração, e a validação A verifica relações/evidências/identities. Limits: JSON individual 4 MiB, fonte 16 MiB, soma 64 MiB. Traversal, caminhos não portáveis e symlink components são recusados. O filho revalida segundo E-F02 sem relaxamento.

## 16. Canonical Equivalence

Usa `canonical_bytes` sobre evaluation inteira antes de qualquer minimização. Status, floats, arrays/ordem, nulos, diagnósticos e denominadores permanecem intactos. Cada lado recebe SHA-256 próprio. Adulteração de uma única métrica histórica gera divergent; o resultado novo permanece calculado e o segundo caso permanece equal. Não há tolerância, normalização, correção retroativa ou equivalência causal.

## 17. Adversarial Matrix

A rodada final executou os cenários abaixo (§23). PASS identifica execução efetiva; o componente integrado Windows de H1 continua explicitamente SKIP, sem promoção indevida a aprovado.

| ID | Evidência executável | Resultado |
|---|---|---|
| A1 | historical_persisted_golden: arquivos completos e equality | PASS |
| A2 | required_observations: effective_context ausente/null | PASS |
| A3 | usage_null_and_exact_response | PASS |
| A4 | strict_contract: rank e consistency; abaixo de `top_k` com `comparable_prefix_observed=true`, inconsistência com `rag_retrieval` retorna `comparable_mismatch`; com `comparable_prefix_observed=false`, truncamento coerente pode ser aceito; cauda além de `top_k` sem detecção estrutural garantida, com possível divergência posterior da avaliação | PARCIAL — auditoria independente, §5/F-3; condição esclarecida pela C02/C01-R1 |
| A5 | DN07: falho/skipped sem pontuação | PASS |
| A6 | required_observations: evaluation não substitui observações | PASS |
| B1 | artifacts[dataset_resealed] | PASS |
| B2 | artifacts[version] | PASS |
| B3 | artifacts[corpus_byte] | PASS |
| B4 | artifacts[case_digest], case_digest_before_scorer | PASS |
| B5 | dirty/unknown/missing_commit, literal_unavailable_git | PASS |
| B6 | artifacts[identities] | PASS |
| C1 | adapter_preserves_observations, M01/M02 | PASS |
| C2 | required_observations e M03 | PASS |
| C3 | M04 e abstention_contract_difference | PASS |
| C4 | proven_producer_blobs, literal_never_executes, M05 | PASS |
| C5 | strict_contract[comparable], M06 | PASS |
| C6 | adapter_preserves_observations, M07 | PASS |
| C7 | contradictory_chunk_id | PASS |
| D1 | historical_persisted_golden: 36 dev + variantes | PASS |
| D2 | exact_divergence | PASS |
| D3 | no_partial_or_fallback e partial_late_failure | PASS |
| E1 | identity_isolation: estado VERIFIED real, sem alteração | PASS |
| E2 | real_UNVERIFIED_preserved: scorer de clone dirty descartável | PASS |
| E3 | E+E.1 com evaluator/system_under_test recusado | PASS |
| E4 | identity_isolation e parent_import_is_Django_free | PASS |
| F1 | DN07 e M08 | PASS |
| F2 | DN07[failed]: população mista incomplete | PASS |
| G1 | c69298b_persisted_legacy_producer_refused | PASS |
| G2 | unknown_schema | PASS |
| G3 | comparator_rejects_derived | PASS |
| H1 | traversal e symlink_escape (limitação host se skip) | traversal PASS; symlink integrado Windows SKIP; guarda POSIX PASS |
| H2 | strict_json e size; E-F02 preserva limites por caso | PASS |
| H3 | private_sanitized, report_redacts_untrusted_reason e M14 | PASS |
| H4 | invalid_chunks_sources: instituição diferente | PASS |
| I1 | oracle e offline_immutable_repeat: guardas OpenAI/DB/rede | PASS |
| I2 | bytes antes/depois e M13 | PASS |
| I3 | offline_immutable_repeat: mesmos hashes completos | PASS |
| I4 | actual_client_failure: timeout real e reply malformada; sem fallback | PASS |

## 18. Mutation Results

M01 ordenar ranking; M02 omitir linha; M03 null para vazio; M04 generation sempre True; M05 literal do checkout; M06 comparable sempre True; M07 selection_trace indevida; M08 pontuar falhos; M09 ignorar case_digest; M10 ignorar manifest_digest externo; M11 promover UNVERIFIED; M12 sucesso parcial; M13 alterar input; M14 vazar resposta.

Cada transformação é executada em módulo independente em memória. O mesmo probe passa primeiro no código real e falha no mutante pela propriedade específica. M04 também executa o scorer real. O mutante é recusado como invalid_response pela validação aprovada, antes de alterar system_abstention_contract, conforme alternativa permitida. A expectativa inicial desse teste adicional aceitava somente divergência; foi corrigida para reconhecer a recusa. Nenhum guarda do scorer foi alterado. Não há alteração de scorer ou mutante permanente. Resultado final E-F04: **14 executados, 14 mortos, 0 sobreviventes, 0 equivalentes, 0 não executados**. São 15 testes de mutação porque M04 também tem um controle adicional com o scorer real. Não se usa contagem estática como execução.

| Mutante | Resultado e propriedade observada |
|---|---|
| M01 | morto: ordem mudou |
| M02 | morto: linha omitida |
| M03 | morto: null virou vazio |
| M04 | morto: regra de geração e recusa invalid_response no filho |
| M05 | morto: literal veio do checkout descartável |
| M06 | morto: comparable promovido |
| M07 | morto: selection_trace indevida |
| M08 | morto: tentativa de pontuar caso originalmente não avaliado |
| M09 | morto: case_digest adulterado aceito pelo mutante |
| M10 | morto: manifest_digest externo ignorado pelo mutante |
| M11 | morto: UNVERIFIED promovido |
| M12 | morto: sucesso parcial publicado pelo mutante |
| M13 | morto: bytes do input alterados pelo mutante |
| M14 | morto: resposta privada copiada pelo mutante |

## 19. Scorer Identity

Objeto identity retornado é copiado integralmente, com fingerprint, evidence_digest e motivos intactos; identity_status espelha integrity.status. validate_reply é aplicado no limite da orquestração. identity_failed ou envelope incompleto bloqueia. UNVERIFIED legítima permanece UNVERIFIED, testada com cópia independente dirty do scorer. VERIFIED identifica somente esta nova pontuação, não o produtor histórico nem observações. Limites de plataforma, código nativo e observadores E-F03 permanecem.

## 20. Offline Isolation

Nenhuma execução operacional de search_chunks/answer_question/runner ocorre na E-F04. Somente o oracle descartável executa o produtor histórico com dependências fake, conforme T05. Isso não executa SUT externo. Sem OpenAI real, rede ou banco. O filho mantém as guardas E-F02/E-F03, ambiente mínimo e ausência de import Django/E-F04. O pai também é testado em importação isolada sem Django/settings/providers.

## 21. Privacy

Somente IDs estáveis comprovados, digests, estados e identidade sanitizada do scorer são persistidos. Respostas, perguntas, chunks, contexto e literal ficam no IPC/memória privada necessários à pontuação; não entram no derivado. Evaluation bruta contém canárias/textos e portanto recebe somente hash no derivado. Paths externos são parâmetros internos; nenhum absolute manifest_path é copiado. Motivos desconhecidos são redigidos. Relatórios sintéticos e reais permanecem privados; PD-10 definitivo não é decidido aqui.

## 22. Acceptance Criteria

| AC | Estado | Evidência |
|---|---|---|
| AC-01 | PASS | inventário e reader §§6–8 |
| AC-02 | PASS | tabela de origem §8; controles C1–C7 |
| AC-03 | PASS | Git/literal/EXT obrigatórios §§7/14/15 |
| AC-04 | PASS | M01–M07 e contrato de abstenção |
| AC-05 | PASS | identity integral e testes VERIFIED/UNVERIFIED |
| AC-06 | PASS | inventário filho/importação pai |
| AC-07 | PASS | ff07f4b persistido e 36 dev |
| AC-08 | PASS | D2: adulteração de métrica sem tolerância |
| AC-09 | PASS | população/outcomes/falha tardia §13 |
| AC-10 | PASS | nenhum contrato anterior alterado |
| AC-11 | PASS | origem/EXT/literal/identity/fingerprint §§9/19 |
| AC-12 | PASS | hash/bytes imutáveis |
| AC-13 | PASS | guardas offline e regressões |
| AC-14 | PASS | ausência não gera métricas/zeros |
| AC-15 | PASS | totais reais §23 |
| AC-16 | PASS | minimização e controles H3/M14 |
| AC-17 | PASS | somente E-F04, nenhum consumidor |
| AC-18 | PASS | D-N09/PD-10 e riscos §27 |

AC-01–AC-18 atendidos no escopo da implementação e da plataforma exercitada. A4 tem cobertura parcial, esclarecida pela C02/C01-R1: abaixo de `top_k`, a inconsistência com `rag_retrieval` quando `comparable_prefix_observed=true` produz `comparable_mismatch`; quando `comparable_prefix_observed=false`, um truncamento coerente pode ser aceito. Além de `top_k`, não há detecção estrutural garantida; uma diferença pode aparecer posteriormente como divergência da avaliação. H1 conserva a ressalva de integração Windows e os probes POSIX documentados. Isso não substitui revisão independente nem aceita riscos residuais D-N09.

## 23. Tests

Plataforma: CPython 3.13.15 Windows AMD64, executável existente `../Clarus/venv/Scripts/python.exe`, chamado pelo WSL. Nenhuma dependência instalada/alterada. Todos os comandos pytest usam DB sintético em 127.0.0.1:1 e os fakes/guardas aprovados; nenhum PostgreSQL real foi executado.

Comandos completos das validações principais, a partir do worktree E-F04:

```bash
../Clarus/venv/Scripts/python.exe -u -c "import os,pytest; os.environ.update(DB_NAME='clarus_ef04_offline',DB_USER='synthetic',DB_PASSWORD='synthetic',DB_HOST='127.0.0.1',DB_PORT='1'); raise SystemExit(pytest.main(['backend/tests/test_evaluation_phase_ef02.py','backend/tests/test_evaluation_phase_ef02_mutations.py','backend/tests/test_evaluation_phase_ef03.py','backend/tests/test_evaluation_phase_ef03_mutations.py',*[f'backend/tests/test_evaluation_phase_{x}.py' for x in ('a','b','c','c2','c_hardening','d','d1','d2')],'-q']))"
../Clarus/venv/Scripts/python.exe -u -c "import os,pytest; os.environ.update(DB_NAME='clarus_ef04_offline',DB_USER='synthetic',DB_PASSWORD='synthetic',DB_HOST='127.0.0.1',DB_PORT='1'); raise SystemExit(pytest.main(['backend/tests/test_evaluation_phase_ef03.py','-xq','--tb=short']))"
../Clarus/venv/Scripts/python.exe -u -c "import os,pytest; os.environ.update(DB_NAME='clarus_ef04_offline',DB_USER='synthetic',DB_PASSWORD='synthetic',DB_HOST='127.0.0.1',DB_PORT='1'); raise SystemExit(pytest.main(['backend/tests/test_evaluation_phase_ef02_mutations.py','-q','--tb=short']))"
../Clarus/venv/Scripts/python.exe -u -c "import os,pytest; os.environ.update(DB_NAME='clarus_ef04_offline',DB_USER='synthetic',DB_PASSWORD='synthetic',DB_HOST='127.0.0.1',DB_PORT='1'); raise SystemExit(pytest.main(['backend/tests/test_evaluation_phase_ef04.py','backend/tests/test_evaluation_phase_ef04_mutations.py','-q','--tb=short']))"
```

| Rodada | Resultado efetivamente observado |
|---|---|
| Regressão ampla A–D/E-F02/E-F03 | 1.329 passed, 12 errors, 2.512,84 s; erros somente no fixture controls_pass E-F02, subprocess TimeoutExpired aos 180 s |
| E-F03 separada | 90 passed, 1.096,64 s, sem falhas/skips |
| E-F02 mutations separada | 12 passed, 447,06 s, sem falhas/skips; controles e 12 mutantes efetivamente executados |
| E-F04 final, código congelado | 116 passed, 1 skipped, 851,07 s; exit 0, nenhuma falha |
| Probes POSIX das funções finais | 3 controles locais aprovados; não são uma suite completa Linux |

A regressão ampla executou 1.137 A–D, 87 E-F02 funcionais e 105 E-F03 (90 funcionais + 15 mutantes), todos aprovados. Os 12 mutantes E-F02 não chegaram a executar na primeira rodada: um mesmo controle de setup excedeu 180 s. A repetição separada aprovou os controles e os 12 mutantes. Usa os testes/limites originais, sem ampliar timeout ou alterar o scorer. Os 90 testes E-F03 da rodada separada são duplicatas de cobertura e não são somados novamente ao total único.

Ressalvas das rodadas exploratórias: primeira E-F04 terminou com 82 passed em 924,18 s; M01–M14 iniciais, 14 passed em 123,23 s. Após ampliar fixtures, uma rodada terminou com 3 failed, 102 passed e 1 skipped em 1.263,73 s: expectativa indevida de duplicata avaliada, helper de clone Windows/WSL e M08 assumindo população totalmente falha depois de ela se tornar mista. Foram corrigidos no harness/reader conservador, sem modificar scorer. Outra rodada focada teve 75 passed/1 failed/1 skipped/15 deselected; uma prova adicional M04 teve 9 passed/1 failed/103 deselected por esperar somente diferença de métrica, apesar da recusa invalid_response aprovada. A recusa agora é explicitamente aceita como detecção. Sete correções focadas passaram em 137,15 s (108 deselected). Três rodadas obsoletas foram interrompidas e não recebem crédito de aprovação. A conclusão usa a rodada final sobre os quatro arquivos Python congelados por SHA-256 e as repetições válidas acima. Totais únicos finais: **1.457 passed e 1 skipped**, mais três probes POSIX locais. Não são somadas novamente as rodadas exploratórias ou a repetição E-F03. Os timeouts iniciais de setup foram resolvidos pela repetição com menor concorrência; nenhum limite foi relaxado.

O skip integrado de symlink é limitação do privilégio do host Windows. Traversal é exercitado integralmente e a recusa real de symlink/FIFO foi adicionalmente executada em POSIX (§24). Não se atribui passe a suites PostgreSQL não executadas nem a generalização de plataforma.

## 24. Static Checks

`../Clarus/venv/Scripts/ruff.exe check .`: All checks passed. `../Clarus/venv/Scripts/ruff.exe format --check .`: 443 files already formatted na conferência final (442 na primeira rodada). `git --no-optional-locks diff --check`: sem erros; arquivos novos conferidos separadamente.

Equivalentes reais de `python manage.py check` e `python manage.py makemigrations --check --dry-run`: `django.setup()` com settings de teste, `call_command("check")` e `call_command("makemigrations", check=True, dry_run=True)`. DB_NAME=clarus_ef04_offline, DB_USER/DB_PASSWORD sintéticos, DB_HOST=127.0.0.1 e DB_PORT=1; BaseDatabaseWrapper.ensure_connection substituído por OperationalError fixo antes dos comandos. Saída: `System check identified no issues (0 silenced).` e `No changes detected`. Warning esperado: histórico de migrations não pôde ser consultado por `offline database guard`. Não houve conexão nem validação de histórico em PostgreSQL; isso não é um passe de teste de banco.

Três probes POSIX adicionais executaram as funções reais `_read` e `_write_private` extraídas do AST do arquivo final, em Python3 WSL: symlink local recusado; arquivo 0600/diretório 0700 e escrita atômica confirmados; FIFO recusado sem bloqueio e bytes regulares preservados com leitura binária/não bloqueante. Esses probes verificam guardas locais e não equivalem a executar scorer/dependências no Linux. O teste integrado de symlink em Windows conserva seu skip caso falte privilégio.

## 25. Files Changed

Somente cinco arquivos novos:

- backend/apps/documents/evaluation/reevaluation.py
- backend/tests/ef04_oracle.py
- backend/tests/test_evaluation_phase_ef04.py
- backend/tests/test_evaluation_phase_ef04_mutations.py
- backend/evaluation/PHASE_E_F04_REPORT.md

## 26. Preservation

Nenhum arquivo preexistente alterado. Fases A–D, E-F01–E-F03, scorer, cliente, protocolo, fingerprint, corpus/dataset e RAG são preservados. Golden E-F02 e guardas não foram editados. Inventário final e hashes dos worktrees no §29.

Auditoria semântica das 22 perguntas: (1) somente geração derivada pela ND-03 e caso preparado/literal por evidência explícita; nenhuma observação obrigatória inventada; (2) não; (3) não; (4) não; (5) não; (6) não; (7) não; (8) não; (9) não; (10) não; (11) não; (12) não; (13) não; (14) não; (15) não; (16) não; (17) não; (18) não no derivado; (19) não; (20) não; (21) não; (22) nenhuma execução operacional de RAG/OpenAI/banco: apenas produtor histórico com fakes, explicitamente autorizado para o golden. Mutantes violadores foram confinados aos testes descartáveis.

## 27. Remaining Limitations

A auditoria independente (§5, A4; §20, F-3) demonstrou cobertura parcial de truncamento. A C02/C01-R1 esclarece as três situações:

1. Abaixo de `top_k`, com `comparable_prefix_observed=true`: o reader identifica a inconsistência do prefixo truncado com `rag_retrieval` e retorna `comparable_mismatch`.
2. Abaixo de `top_k`, com `comparable_prefix_observed=false`: um truncamento coerente com esse indicador e com as demais observações e metadados pode ser aceito pelo reader. Não há detecção incondicional de todo truncamento abaixo de `top_k`.
3. Na cauda do ranking diagnóstico além de `top_k`: não há detecção estrutural garantida pelo reader. Dependendo da observação e da avaliação histórica, uma diferença pode aparecer posteriormente como `divergent` na comparação da avaliação; isso não é validação estrutural direta do reader.

A correção de F-3 na C01 e este esclarecimento C02 são exclusivamente documentais; não acrescentam heurística nem modificam `diagnostic_limit`.

Autenticidade histórica não é provada: run/1 não tem selo e commit/dirty são autodeclarados. Alterações coerentes de relatório/observações não são detectáveis universalmente; hashes verificam consistência dos artefatos, não autoria. Registro de produtores é deliberadamente finito. Geração é regra derivada do adapter, não observação do provider. Sem runs institucionais reais, não há generalização empírica. Igualdade sintética não é equivalência causal. Holdout não reavaliado, com limitações metodológicas já aprovadas. Ground truth/revisão humana/baseline continuam pendentes.

M-01, origem/observador, bytecode/código nativo e ambiente da E-F03 permanecem; os testes atuais documentam a plataforma efetivamente usada, sem prometer portabilidade não executada. Retenção/disponibilidade futura de EXT e PD-10 definitivo continuam pendentes. D-N09 não foi aceita implicitamente; documentação de riscos não é sua aprovação. D-N06/E-F05/E-F06 não foram decididas/implementadas nesta rodada.

## 28. Scope Compliance

Nenhuma E-F05/E-F06, integração T09/T10, mudança em comparação/run, atestação parcial, baseline, migração, endpoint ou UI. Não houve seleção nova nem pontuação holdout. Comparador existente rejeita o novo schema; não foi adaptado para consumi-lo.

## 29. Git Final State

Auditoria de preservação executada com `git --no-optional-locks`: original 14/14 arquivos existentes com os mesmos hashes, status, branch e HEAD; H4 limpo; staging vazio nos três worktrees. Index de ambos os worktrees preservados também permaneceu byte a byte igual ao snapshot desta sessão. Não se usa o hash antigo da E-F01 como alegação sobre stat-cache atual.

| Worktree | Branch | HEAD | Estado |
|---|---|---|---|
| Clarus | feat/bk-020-ai-evaluation | ff07f4b270c0254d44f657cd40268d360167ebd8 | mesmos 7 modificados e 7 untracked; staging vazio |
| clarus-bk020-e-f01 | feat/bk-020-e-f01-evaluator-boundary | b77ce5d86525e84bf30841b7a3eb6ace68bdd048 | limpo, lock intacto, staging vazio |
| clarus-bk020-e-f04 | feat/bk-020-e-f04-offline-reevaluation | b77ce5d86525e84bf30841b7a3eb6ace68bdd048 | somente os cinco arquivos novos do §25; staging vazio |

Índices de preservação desta sessão: original `c6579e0fd5de1aa82f1d8352b8e2383d8cffd2e55448f799b1dec583001e816e`; H4 `ac060452e2542e956ed2a1c45e67612d0a7eebd6be8885395fc7dc3cc2346e94`. O diff rastreado da E-F04 é vazio, incluindo cached. Os arquivos novos foram inspecionados separadamente; diff sozinho não os mostra. Nenhum commit/staging/push criado. Clones de teste independentes podem conter commits sintéticos conforme autorização; não são commits de desenvolvimento. A auditoria foi repetida após todos os testes: 14/14 hashes originais, ambos os índices, branches/HEADs, lock e staging conferem; os quatro arquivos Python finais mantêm exatamente os hashes congelados antes da rodada final.

## 30. Final Status

READY FOR INDEPENDENT REVIEW

T01–T06 concluídas, sem falhas pendentes. Golden independente em arquivo, equivalência exata nos cenários elegíveis, 14/14 mutantes E-F04 mortos, regressões aprovadas e preservação confirmada. O skip Windows e limites metodológicos permanecem documentados. Este status prepara a revisão técnica independente do Claude Code; não aprova a E-F04, comparabilidade ou baseline.


## 31. BK-020 E-F04-C01 — Correções de qualidade pós-revisão

### 31.1. Executive Summary

Delta exclusivo dos quatro findings LOW da aprovação independente **APPROVED WITH DOCUMENTED LIMITATIONS**. F-1/F-2 acrescentam controles; F-3 corrige a afirmação sobre A4; F-4 acrescenta uma guarda de quatro linhas no reader. A arquitetura e as decisões aprovadas permanecem vigentes. **READY FOR FOCUSED INDEPENDENT REVIEW**. V1: 12 passed; V2: 3/3 mutantes adicionais detectados; V3: 131 passed/1 skipped; V4: 14/14 mutantes originais detectados; V5: golden 36/36 exato; V6: 1.314 regressões funcionais passed. Checks e preservação Git confirmados. A C01 requer revisão independente própria.

Autoridade consultada antes de editar: estado real, relatório independente, reader/testes/mutações, este relatório, PHASE_E.md e contratos A–D/E-F02/E-F03. Relatório independente consultado em arquivo local privado `clarus-c01-independent-review.txt`, SHA-256 `d62cb4fe3f9c1848877fb456fb718d95f58ea73f7d711f234af6473f268e6e28`; rastreabilidade: §§5 (A4), 11–12 (ND-05/06), 17 (mutantes) e 20 (F-1–F-4). Nenhum AGENTS.md aplicável encontrado.

### 31.2. Git Baseline

WSL Git, worktree `clarus-bk020-e-f04`, branch `feat/bk-020-e-f04-offline-reevaluation`, HEAD `f68ecb78573dc27b18c5cae3badf59f3047a917a`, limpo, sem staging. Commits `3742fba`, `0afb6af`, `f68ecb7` preservados. Os comandos iniciais solicitados foram executados antes de editar.

Original `Clarus`: branch `feat/bk-020-ai-evaluation`, HEAD `ff07f4b`, 7 modificados + 7 untracked, staging efetivamente vazio. H4 `clarus-bk020-e-f01`: branch `feat/bk-020-e-f01-evaluator-boundary`, HEAD `b77ce5d`, limpo, lock administrativo intacto. Snapshot próprio antes das edições confirmou todos os campos do snapshot anterior: status, branches, HEADs, índices, lock e os 14 hashes do original. Os caminhos/locks administrativos não foram corrigidos nem convertidos. Git for Windows só é chamado pelos leitores de objetos/harness preexistentes, com caminhos explícitos; administração dos worktrees pelo WSL.

### 31.3. Findings Matrix

| Finding | Causa confirmada antes da alteração | Delta | Estado C01 |
|---|---|---|---|
| F-1 | Controles negativos não isolavam um descendente real com blobs compatíveis | Integração com commit real e diagnóstico exato; X2 | PASS — V1/V2/V3 |
| F-2 | D2 alterava retrieval por diferença grande | Controles independentes answerability-only e 1 ULP; X5b/X5c | PASS — V1/V2/V3 |
| F-3 | A4 atribuía PASS geral ao truncamento | Cobertura parcial explícita em §§17/22/27 | PASS documental; limitação funcional mantida |
| F-4 | Chave opcional evaluation só era validada para evaluated | Guarda por presença imediatamente após validar outcome | PASS — V1/V3 |

### 31.4. F-1 — Producer Validation

Selecionado `7c2e2c4e8d7eeb4495a95dc1cf09b09a2030465d`, commit histórico real da implementação inicial do comparador. `git rev-parse '7c2e2c4^{commit}'` confirma o objeto; `git merge-base --is-ancestor 44881d0 7c2e2c4` termina em 0. `git diff 7c2e2c4 ff07f4b --` nos seis arquivos produtores é vazio. O teste repete existência, ancestralidade, igualdade dos seis blobs e ausência em PRODUCERS.

A run histórica registrada é primeiro aceita com `equal`, provando reader, literal, artefatos, scorer e demais pré-condições. Muda-se exclusivamente `code.commit`, com `dirty=False`; a run continua passando no reader. O spy confirma a chegada a `verify_producer`; exige-se exatamente `unknown_producer`, sem scorer/writer. Nenhum produtor é acrescentado ao registro.

### 31.5. F-1 — Mutation X2

`test_C01_X2_registry_killed` substitui somente a guarda do registro por ancestralidade Git real de `44881d0`. Não remove igualdade de blobs, leitura literal ou validação de artefatos. O mutante fornece a prova do literal para o commit não registrado, chega ao snapshot e pontua os dois casos. O mesmo probe que passa em produção falha porque a recusa específica `unknown_producer` desaparece. O lookup posterior do registro no corpo do relatório continua intacto: ele ainda causa `reevaluation_failed`, e não é apresentado como aceitação de um relatório válido. A evidência de X2 é o bypass da política de entrada, a prova do produtor e a passagem efetiva pelas guardas posteriores. O probe legítimo é repetido ao final. **X2 detectado em V2 e novamente em V3**. Mutação restrita a módulo em memória.

### 31.6. F-2 — Answerability

Campo único: `cases[0].evaluation.answerability.canonical_insufficiency_literal.value`, de `False` para `True`, com `status=computed` e `reason=null` preservados. É um booleano estruturalmente válido dessa métrica; a observação não é alterada. O objetivo é detectar adulteração histórica, sem torná-la a avaliação correta da resposta. `validate_evaluation` e o reader aceitam a estrutura. Restaurar essa única folha reconstrói os bytes canônicos de toda a run original: retrieval, contexto, fontes, groundedness, denominadores, ordem e todos os demais campos permanecem idênticos. O hash do resultado real continua sendo o do golden e o hash histórico é o da adulteração. Resultado executado V1/V2/V3: somente esse caso `divergent`, os outros 35 `equal`.

### 31.7. F-2 — One ULP

Campo único: `RAG-0005`, posição 3, `evaluation.retrieval.metrics.mrr_at_20.value`. Original histórico `0.5`; `math.nextafter(original, math.inf)` produz `0.5000000000000001`. Diferença `1.1102230246251565e-16`, exatamente `math.ulp(0.5)`, menor que `1e-9`. O passo inverso retorna exatamente o original. Ambos finitos e estritamente dentro de `(0,1)`. Os bytes canônicos diferem, sem arredondamento. Só a folha numérica muda; `first_rank`, status e todas as demais métricas permanecem. O reader e a validação estrutural aceitam o controle. Resultado executado V1/V2/V3: caso 3 `divergent`, outros 35 `equal`. Fórmulas/arredondamento/canonical_bytes inalterados.

### 31.8. F-2 — Mutations

X5b altera apenas a expressão booleana de equivalência para comparar todas as famílias exceto answerability. Hashes completos e demais guardas permanecem. `test_C01_X5b_answerability_killed` exige a falha específica `answerability-only difference missed: equal`.

X5c altera apenas a expressão de equivalência para igualdade recursiva com tolerância absoluta `1e-9` em floats; tipos, booleanos, chaves, ordem e outros valores continuam estritos. `test_C01_X5c_tolerance_killed` exige a falha específica `ulp-only difference missed: equal`. Não há alteração de answerability nesse controle. Cada teste passa com produção antes e depois do mutante, isoladamente, sem mutante persistido. **X5b e X5c detectados separadamente em V2 e novamente em V3**; as falhas esperadas são as mensagens específicas acima, com equivalência indevidamente igual.

### 31.9. F-3 — Documentation

A4 permanece **PARCIAL**, com rastreabilidade à auditoria independente (§5/A4, §20/F-3) e ao esclarecimento C02/C01-R1:

1. Abaixo de `top_k`, com `comparable_prefix_observed=true`, a inconsistência do prefixo truncado com `rag_retrieval` é identificada pelo reader como `comparable_mismatch`.
2. Abaixo de `top_k`, com `comparable_prefix_observed=false`, um truncamento coerente com esse indicador e com as demais observações e metadados pode ser aceito pelo reader. A detecção abaixo de `top_k` não é incondicional.
3. Na cauda além de `top_k`, não há detecção estrutural garantida pelo reader; uma diferença pode aparecer posteriormente como divergência da avaliação, dependendo da observação e da avaliação histórica.

Matriz A4 e §§22/27 descrevem as mesmas condições. F-3 e C02/C01-R1 são remediações documentais; a limitação funcional permanece, sem heurística, contagens novas ou alteração de ranking/diagnostic_limit. Nenhuma divergência posterior é apresentada como validação estrutural direta do reader.

### 31.10. F-4 — Reader Validation

Depois de conferir `outcome in OUTCOMES`, exige-se `outcome == evaluated or evaluation not in row`. Falha estável: `unexpected_historical_evaluation`. A presença da chave é suficiente, inclusive valor null, `{}`, avaliação completa válida ou string. A validação dos casos evaluated permanece intacta. Nenhum scorer/produtor histórico/protocolo/outcome alterado.

### 31.11. F-4 — Population

Fixtures autênticas `aborted` e `failed`, produzidas pelo runner histórico, cobrem população totalmente não avaliada e população mista. Sem evaluation nos casos falhos, preservam IDs/ordem, outcomes, selected=2, contagens originalmente avaliadas/não avaliadas e novas contagens. Só IDs originalmente avaliados chegam ao scorer; casos falhos não recebem métricas/identity executada. Com evaluation indevida, o reader recusa a run inteira antes do scorer/writer, também na run mista; não existe relatório de sucesso parcial nem redução de denominador. D-N07 mantida.

### 31.12. Tests Added

Em `test_evaluation_phase_ef04.py`: produtor histórico descendente (1), answerability-only (1), 1 ULP (1), população legítima totalmente falha/mista (1), chave inesperada em duas runs × quatro valores (8): **12 cenários novos**. `c01_golden` compara os 36 resultados do scorer isolado real com avaliações persistidas pelo oracle histórico antes dos controles. Replays só reutilizam esses replies após igualdade canônica da requisição, excetuando exclusivamente a localização temporária do snapshot cujos artefatos já foram novamente validados por digest. Nenhuma avaliação esperada vem do scorer novo.

Em `test_evaluation_phase_ef04_mutations.py`: X2, X5b e X5c (3 cenários). Reutilizam os mesmos probes focais; uma mutação por vez, com controle/restauração do código legítimo em memória. Infraestrutura original de mutação preservada.

### 31.13. Original Mutations

**14/14 mutantes originais detectados; 0 sobreviventes.** V4 dedicada: **15 passed, 3 deselected, 73,88 s**, exit 0. São M01–M14 e o controle adicional M04; os três C01 são os deselected dessa rodada. Os originais também passaram em V3 completa. Todos os probes originais e guardas não relacionados foram preservados.

### 31.14. Golden

**36/36 casos dev com igualdade exata**, em nova execução V5 de `test_A1_D1_historical_persisted_golden[dev36]`: **1 passed, 497,34 s**, exit 0. A fixture existente também prepara suas variantes históricas, sem holdout. Confere hash canônico de cada avaliação completa e bytes imutáveis da run; não usa arredondamento. `c01_golden` repetiu a igualdade completa durante V1/V2/V3 antes de cada controle de equivalência. Nenhum golden/dataset/corpus foi atualizado.

### 31.15. Regression Results

Execução sequencial na ordem V1–V8, sem ampliar limites:

| Etapa | Resultado real C01 | Tempo |
|---|---|---|
| V1 — novos focais | 12 passed, 102 deselected | 402,32 s |
| V2 — X2/X5b/X5c | 3 passed, 15 deselected; 3/3 detectados | 484,85 s |
| V3 — E-F04 completa, dois arquivos | 131 passed, 1 skipped | 1.449,86 s |
| V4 — mutações originais | 15 passed, 3 deselected; 14/14 detectados | 73,88 s |
| V5 — golden dev36 dedicado | 1 passed; 36/36 casos exatos | 497,34 s |
| V6 — A–D/E-F02/E-F03 funcionais | 1.314 passed, sem skips/falhas | 1.807,94 s |
| V7 — checks | Ruff, format, Django, migrations dry-run e diff: exit 0 | executados |
| V8 — Git | três worktrees preservados, snapshot conferido | executado |

V6 por arquivo: A **239**, B **133**, C **58**, C.2 **11**, C hardening **28**, D **91**, D.1 **91**, D.2 **486** = **1.137** A–D; E-F02 **87**; E-F03 **90**. Contagens extraídas das linhas PASSED da execução, total **1.314**. Golden E-F02: 32/32 controles; no-fallback e integridade E-F03 aprovados, incluindo estabilidade entre PIDs/checkouts/commits irrelevantes. Os arquivos de mutações E-F02/E-F03 não foram reexecutados nesta C01; não recebem crédito novo. Nenhum PostgreSQL real foi executado. O único skip V3 é `test_H1_symlink_escape`, por privilégio do host Windows; não é contado como passe. Os probes POSIX históricos dos §§23–24 não são nova execução C01.

Total único C01: **1.445 passed, 1 skipped** (V3 + V6). As repetições V1/V2/V4/V5 não são somadas novamente. Rodada exploratória inicial: **9 passed, 3 failed, 102 deselected, 398,92 s**. As três falhas eram expectativas do harness: localização diferente do snapshot no replay (duas) e omissão de `originally_not_evaluated` na expectativa da população (uma). Foram corrigidas nos testes; a rodada já havia importado a versão anterior. V1 final e todas as etapas seguintes passaram com os três arquivos Python congelados pelos mesmos SHA-256. Nenhum defeito de produção adicional nem relaxamento de contrato/timeout.

Comando comum reproduzível, a partir da raiz, usando os mesmos argumentos efetivamente executados abaixo (redirecionamento dos logs apenas em área temporária privada):

```bash
../Clarus/venv/Scripts/python.exe -u -c "import os,sys,pytest; os.environ.update(DB_NAME='clarus_c01_offline',DB_USER='synthetic',DB_PASSWORD='synthetic',DB_HOST='127.0.0.1',DB_PORT='1'); raise SystemExit(pytest.main(sys.argv[1:]))" <argumentos>
```

| Etapa | Argumentos pytest |
|---|---|
| V1 | `backend/tests/test_evaluation_phase_ef04.py -k C01 -v --tb=short` |
| V2 | `backend/tests/test_evaluation_phase_ef04_mutations.py -k C01 -v --tb=short` |
| V3 | `backend/tests/test_evaluation_phase_ef04.py backend/tests/test_evaluation_phase_ef04_mutations.py -v --tb=short` |
| V4 | `backend/tests/test_evaluation_phase_ef04_mutations.py -k 'not C01' -v --tb=short` |
| V5 | `'backend/tests/test_evaluation_phase_ef04.py::test_A1_D1_historical_persisted_golden[dev36]' -v --tb=short` |
| V6 | `backend/tests/test_evaluation_phase_a.py backend/tests/test_evaluation_phase_b.py backend/tests/test_evaluation_phase_c.py backend/tests/test_evaluation_phase_c2.py backend/tests/test_evaluation_phase_c_hardening.py backend/tests/test_evaluation_phase_d.py backend/tests/test_evaluation_phase_d1.py backend/tests/test_evaluation_phase_d2.py backend/tests/test_evaluation_phase_ef02.py backend/tests/test_evaluation_phase_ef03.py -v --tb=short` |

Matriz focal executada/conferida:

| ID | Resultado e evidência C01 |
|---|---|
| C01-01 | PASS — produtor registrado aceito, baseline equal em `unregistered_descendant` |
| C01-02 | PASS — descendente real, exclusivamente unknown_producer |
| C01-03 | PASS — X2 detectado em V2/V3 |
| C01-04 | PASS — golden histórico equal, avaliações completas |
| C01-05 | PASS — answerability-only divergent; outros 35 equal |
| C01-06 | PASS — X5b detectado isoladamente |
| C01-07 | PASS — 1 ULP divergent; domínio/bytes/uma folha comprovados |
| C01-08 | PASS — X5c detectado isoladamente |
| C01-09 | PASS documental registrado na C01; ressalva C02/C01-R1: abaixo de `top_k`, flag true com inconsistência retorna `comparable_mismatch`; flag false com truncamento coerente pode ser aceito |
| C01-10 | PASS documental — cauda além de top_k descrita como cobertura parcial |
| C01-11 | PASS — aborted/failed sem evaluation; not_reevaluated e scorer só para elegíveis |
| C01-12 | PASS — null recusado nas duas runs |
| C01-13 | PASS — objeto vazio recusado nas duas runs |
| C01-14 | PASS — avaliação completa estruturalmente válida recusada nas duas runs |
| C01-15 | PASS — run mista inconsistente: scorer/writer não chamados |
| C01-16 | PASS — população mista legítima e todas as contagens preservadas |
| C01-17 | PASS — V5: 36/36 dev exatos |
| C01-18 | PASS — V4: 14/14 originais detectados |
| C01-19 | PASS — `private_sanitized`, redação de motivos e M14 em V3/V4 |
| C01-20 | PASS — scorer/fecho inalterados no diff e regressões E-F02/E-F03 |
| C01-21 | PASS — bytes/hash run/1 preservados; M13 detectado |
| C01-22 | PASS — snapshot final dos três worktrees confere |

C01-09/10 são conferências documentais contra o achado independente, conforme o escopo exclusivamente documental F-3; não alegam nova detecção universal pelo reader.

### 31.16. Static Checks

Checks C01 executados com exit 0:

- `../Clarus/venv/Scripts/ruff.exe check .`: **All checks passed!**
- `../Clarus/venv/Scripts/ruff.exe format --check .`: **443 files already formatted**.
- Django `call_command('check')`: **System check identified no issues (0 silenced).**
- `call_command('makemigrations', check=True, dry_run=True)`: **No changes detected**.
- `git --no-optional-locks diff --check`: sem erros; warnings de autocrlf não são alterações nem falhas.

Equivalentes dos comandos manage.py com `config.settings.test`, mesmos parâmetros sintéticos DB de V1–V6 e `BaseDatabaseWrapper.ensure_connection` substituído por `OperationalError('offline database guard')` antes de `django.setup()`. `socket.connect` e construtores OpenAI síncrono/assíncrono também bloqueados. Warning esperado em makemigrations: histórico de migrations não pôde ser consultado por `offline database guard`. Esse histórico PostgreSQL permanece não verificado; não é um passe de teste de banco. Nenhuma migration criada.

Ambiente existente CPython **3.13.15 Windows**, pytest **9.1.1**, Django **6.1.2**, invocados por WSL; nenhuma dependência instalada. Os três hashes dos arquivos Python abaixo foram congelados antes de V1 final e conferidos após V1–V6/checks:

| Arquivo | SHA-256 dos bytes testados |
|---|---|
| `reevaluation.py` | `f6b11ca9ec5c9c33b3bf20139c67192f56484d9f5cdf06c3bf0fc490780d6601` |
| `test_evaluation_phase_ef04.py` | `bcaa91cf9815f205144f4aee970d03d8661f7849d735a3c6c256976c774527aa` |
| `test_evaluation_phase_ef04_mutations.py` | `ddea792faf99e0e0af41b63da9bf27d368e7dbc4301b81536d746a72c93d0179` |

Uma tentativa de agregar o log Windows como UTF-8 estrito falhou pela codificação do caminho; a leitura foi repetida com substituição de caracteres inválidos. As linhas ASCII de teste foram contadas e somam exatamente 1.314. Isso não foi falha de teste nem alterou o resultado de execução.

### 31.17. Acceptance Criteria

| Critério | Estado | Evidência |
|---|---|---|
| AC-C01-01 — Commit real validado | PASS | §31.4, existência/ancestralidade/blobs/registro |
| AC-C01-02 — Recusa unknown_producer | PASS | V1/V3, spy confirma verify_producer |
| AC-C01-03 — X2 detectado | PASS | V2/V3, snapshot e dois scorings sob mutação |
| AC-C01-04 — Answerability-only divergent | PASS | V1/V3, uma folha e outros 35 equal |
| AC-C01-05 — X5b detectado | PASS | V2/V3, mensagem específica com equal indevido |
| AC-C01-06 — 1 ULP divergent | PASS | V1/V3, nextafter e prova canônica |
| AC-C01-07 — X5c detectado | PASS | V2/V3, tolerância 1e-9 falha no probe de ULP |
| AC-C01-08 — ND-05 integral | PASS | Comparador legítimo intacto; hashes completos |
| AC-C01-09 — A4 parcial documentada | PASS | §§17/22/27 e 31.9 |
| AC-C01-10 — Dois cenários de truncamento distintos | PASS | §31.9, esclarecido pela C02/C01-R1: abaixo de `top_k` condicionado ao flag; cauda sem garantia estrutural; possível divergência posterior |
| AC-C01-11 — Nenhuma heurística de truncamento | PASS | Produção: somente guarda F-4 |
| AC-C01-12 — Não avaliado legítimo | PASS | legitimate_population, aborted/failed |
| AC-C01-13 — Presença de evaluation sempre recusada | PASS | Oito combinações: null/objeto/objeto vazio/string |
| AC-C01-14 — Run mista inconsistente recusada | PASS | scorer e writer não chamados |
| AC-C01-15 — População mista legítima preservada | PASS | Contagens e IDs/ordem completos |
| AC-C01-16 — Sem métricas nos não avaliados | PASS | status not_reevaluated; só elegíveis chegam ao scorer |
| AC-C01-17 — D-N07 preservada | PASS | V1/V3, no_partial_or_fallback e falha tardia |
| AC-C01-18 — Registro de produtores intacto | PASS | Diff só adiciona guarda de outcome/evaluation |
| AC-C01-19 — Golden histórico exato | PASS | V5, 36/36 |
| AC-C01-20 — Mutações originais detectadas | PASS | V4, 14/14 |
| AC-C01-21 — Regressões pertinentes executadas | PASS | V6, 1.314 passed |
| AC-C01-22 — run/1 e comparison/1 intactos | PASS | Diff e golden; comparador rejeita derivado |
| AC-C01-23 — Scorer/identidade/corpus/dataset/RAG intactos | PASS | Diff restrito; E-F02/E-F03 aprovadas |
| AC-C01-24 — Três worktrees e commits preservados | PASS | §31.21, snapshot e ancestralidade dos commits |
| AC-C01-25 — Nenhuma chamada OpenAI real | PASS | Fakes e guardas de construtores/processo/rede |
| AC-C01-26 — Nenhuma E-F05 | PASS | Inventário/diff, nenhuma integração nova |
| AC-C01-27 — Nenhum commit/staging/push de desenvolvimento | PASS | HEADs, índices e staging preservados nos três worktrees |

### 31.18. Files Changed

| Arquivo | Justificativa C01 |
|---|---|
| `backend/apps/documents/evaluation/reevaluation.py` | Apenas quatro linhas da guarda F-4 |
| `backend/tests/test_evaluation_phase_ef04.py` | Controles F-1/F-2/F-4 e fixture de resultados reais |
| `backend/tests/test_evaluation_phase_ef04_mutations.py` | Três mutações isoladas e import dos probes |
| `backend/evaluation/PHASE_E_F04_REPORT.md` | Correção A4 e relatório focal C01 neste §31 |

### 31.19. Scope Compliance

D-N07/ND-01–06 preservadas. Scorer E-F02, identidade E-F03, runner/ReportWriter, protocolos, T09/T10, run/1, comparison/1, métricas, fórmulas, corpus, dataset e RAG não integram o delta. Registro PRODUCERS e comparação legítima por canonical_bytes intactos. Nenhuma feature E-F05, migration, dependência, endpoint, UI, CLI, baseline, publicação ou nova decisão de produto. Nenhum holdout ou OpenAI real. LIMITED e pendências D-N06 completa/D-N09/PD-09/PD-10 definitivo/avaliação empírica do holdout preservadas.

As regressões preexistentes E-F03 usam repositórios e commits sintéticos descartáveis independentes para provar identidade; isso não cria staging/commits em qualquer dos três worktrees nem altera seu histórico compartilhado. Nenhum commit inventado é usado no controle F-1.

### 31.20. Remaining Limitations

Mantidas as limitações já aprovadas: cauda diagnóstica parcialmente verificável, proveniência autodeclarada sem selo, alterações coerentes não universalmente detectáveis, modelo de ameaça Python/observador e código nativo, ambiente exercitado, evidência sintética, ausência de validação institucional/semântica humana, ausência de execução PostgreSQL/holdout. Resultados sintéticos não aprovam comparabilidade, baseline, retenção ou D-N09. A C01 não tenta resolver esses limites.

### 31.21. Git Final State

Preservação confirmada por comparação integral com snapshot próprio anterior às edições: os 14 hashes/status do original e os índices/HEADs/branches/locks dos outros worktrees coincidem byte a byte. Nenhum desvio exigiu restauração. Staging vazio em todos os três, conforme estado real inicial. Commits `3742fba`, `0afb6af`, `f68ecb7` continuam ancestrais do HEAD C01, que permanece exatamente `f68ecb7`.

| Worktree | Branch | HEAD inicial = final | Estado final |
|---|---|---|---|
| Clarus | feat/bk-020-ai-evaluation | ff07f4b270c0254d44f657cd40268d360167ebd8 | mesmos 7 modificados + 7 untracked; 14/14 hashes iguais; staging vazio |
| clarus-bk020-e-f01 | feat/bk-020-e-f01-evaluator-boundary | b77ce5d86525e84bf30841b7a3eb6ace68bdd048 | limpo; lock administrativo idêntico; staging vazio |
| clarus-bk020-e-f04 | feat/bk-020-e-f04-offline-reevaluation | f68ecb78573dc27b18c5cae3badf59f3047a917a | somente quatro arquivos rastreados modificados do §31.18; zero untracked; staging vazio |

Índice original: `c6579e0fd5de1aa82f1d8352b8e2383d8cffd2e55448f799b1dec583001e816e`. Índice H4: `ac060452e2542e956ed2a1c45e67612d0a7eebd6be8885395fc7dc3cc2346e94`. Ambos iguais antes/depois. Lock H4 mantém exatamente `BK-020 E-F02 managed with WSL Git; preserve cross-environment worktree metadata`.

Executados status, stat, name-status, diff check, cached e untracked, além de worktree porcelain e comparação de hashes. Conteúdo dos quatro arquivos alterados revisado. Nenhum comando de escrita Git nos três worktrees, nenhum amend/rebase/merge/reset/clean/gc/prune/remove, nenhum lock editado; nenhum staging/commit/push de desenvolvimento. Os repositórios sintéticos descartáveis preexistentes dos testes E-F03 são independentes, conforme §31.19.

### 31.22. Final Status

**READY FOR FOCUSED INDEPENDENT REVIEW**

F-1–F-4 remediados no escopo autorizado; 3/3 mutantes adicionais e 14/14 originais detectados, golden 36/36 exato, 1.314 regressões funcionais aprovadas, checks e preservação Git confirmados. O skip de symlink e os limites documentados permanecem explícitos. Nenhuma decisão nova de produto.

A E-F04 permanece **APPROVED WITH DOCUMENTED LIMITATIONS**; este estado significa que a **C01 está pronta para sua própria revisão técnica independente**, sem reabrir a aprovação arquitetural e sem antecipar E-F05.
