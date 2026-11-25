# BK-020 E-F04 — Reavaliação offline de observações congeladas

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
| A4 | strict_contract: rank, truncation e consistency | PASS |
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

AC-01–AC-18 atendidos no escopo da implementação e da plataforma exercitada. H1 conserva a ressalva de integração Windows e os probes POSIX documentados. Isso não substitui revisão independente nem aceita riscos residuais D-N09.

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
