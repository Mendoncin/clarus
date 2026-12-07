# BK-023 P4 — consolidação dos 66 skips da R5 histórica D-14

**Complemento final local:** os 65 especializados passaram nesta rodada em laboratório
novo e descartável; symlink histórico passou em Linux nativo. São seleções independentes:
os 66 skips da R5 anterior permanecem registrados. R5 nova foi bloqueada pelo gate
ambiental. Ver [relatório final local](bk-023-p4-d14-final-local-validation-report.md).

Esta análise documental integra as partes 1 e 2 do aditivo D-14. Não
executa os testes omitidos nem concede dispensa de requisitos. A origem é a R5
`resumption-final`: 5.102 passed, 2 failed, 66 skipped, 0 errors e 0 not_run.
Esses resultados pertencem à candidata anterior ao import EF06 corrigido.

A [lista nominal com razões](bk-023-evidence/p4-d14/resumption-final/skips.json)
e o JUnit real conservam **26 + 39 + 1 = 66**. Os 60 deselected são uma categoria
separada, incluindo o C01 histórico substituído 1:1. Não foram adicionados skips,
xfails ou quarantine neste aditivo. Nenhum skip conta como requisito executado.

## Matriz de requisitos e lacunas

| Grupo observado | Requisitos visados pelos testes omitidos | Provas complementares já executadas | Lacuna remanescente / critério de bloqueio |
|---|---|---|---|
| **26 PostgreSQL/pgvector**: 17 de `test_evaluation_phase_c_postgres.py` + 9 de `test_evaluation_phase_c_hardening_postgres.py` | Preparação/reuso do corpus, processamento/indexação reais, busca/resposta com escopo e orçamento; recusas de corpus/identidade divergentes; reserva de custo/retry/interrupção; papel de avaliação sem privilégios e sensibilidade do guard | Global anterior: 58 casos C e 28 hardening aprovados, sobretudo contratos e fronteiras simuladas. R2/R3 têm provas próprias de pipeline/isolamento com PostgreSQL. Isso é cobertura parcial de propriedades relacionadas | **Não executados** nessa R5: integração do laboratório de avaliação com `test_clarus_eval_*`, sessão de papel próprio e DDL de privilégios. Bloqueia alegar cobertura integral dessas propriedades. Se forem exigidas para aceite, é necessária execução própria válida ou decisão expressa de escopo da coordenação; os perfis sistêmicos não são equivalência automática |
| **39 PostgreSQL C.2**: `test_evaluation_phase_c2_postgres.py` | Login real da aplicação sem privilégios; associação direta/transitiva a papéis; metadados de catálogo; rechecagem de conexão/sessão e antes de SQL/provider; propriedade real de chunks; sensibilidade de mutações | Global anterior: 11 casos C.2 determinísticos aprovados; R2/R3 preservam suas provas de isolamento. Não comprovam as mesmas operações de associação/login/catálogo C.2 | **Não executados** os cenários reais C.2 no cluster identificado. Bloqueia declarar cumpridos R1–R7/C.2 de integração e controles reais de propriedade de chunks apenas a partir das simulações. Execução específica ou decisão expressa continua pendente |
| **1 symlink**: `test_H1_symlink_escape`, em EF04 | Recusar manifesto cujo caminho atravessa um symlink real para fora da raiz permitida | EF04 anterior: 113 passed, incluindo controles de traversal/manifesto, e 18 mutações aprovadas. Os controles lexicais não substituem o comportamento de resolução de um link real | O host recusou criar o symlink antes da asserção de recusa. Bloqueia alegar exercício desse vetor de filesystem. Para comprovar o requisito, usar ambiente isolado que permita symlinks, com o teste inalterado; este aditivo não o executa |

Os rótulos Cxx/HCxx/C.2 são os requisitos internos do laboratório de avaliação.
R1–R7 nos testes C.2 não são os perfis sistêmicos R1–R5. As provas complementares
acima são históricas e explicitamente parciais; não são novos resultados da
candidata do aditivo.

## Decomposição e precondições: 26 = 17 + 9

A razão observada nos 26 foi `Requires an explicitly disposable
test_clarus_eval_* database`. A fixture `live_options` recusa o nome F07 da R5
antes das operações específicas desses testes. Não se deve renomear o banco R5
nem remover o guard para reduzir a contagem de skips.

| Casos | Obrigações identificadas no código dos testes |
|---|---|
| 17 de fase C PostgreSQL | C23 processamento/indexação repetidos sem custo extra; busca e resposta reais com escopo/orçamento; C04 documento extra; C05/C24 seis incompatibilidades de corpus; C02 marcador do servidor; C07 isolamento; C16 orçamento; C17 retry/reserva ambígua; C18 autenticação; C21 interrupção; variante de embedding e dados reais disfarçados por slug reservado |
| 9 de hardening PostgreSQL | HC05 positivo com papel sem privilégios; HC06/07/08 para quatro condições (`SUPERUSER`, ownership, `CREATEDB`, `CREATEROLE`) com guard ativo e mutação removendo-o, incluindo restauração |

Execução futura exige **outro laboratório descartável**, banco de teste
`test_clarus_eval_*`, PostgreSQL/pgvector, corpus/fixtures sintéticos, marker e
identidade próprios. Os nove casos de hardening também exigem
`CLARUS_DISPOSABLE_PG_CLUSTER` com prefixo `clarus_hc_` e `SHOW cluster_name`
coincidente. Essa segunda precondição não chegou a ser a razão desses nove skips:
a precondição de banco falhou primeiro. Não basta trocar uma variável ou usar
cluster compartilhado/histórico. Há DDL de papel e ownership; requer provisionamento
próprio, autoridade/identidade positivas e cleanup específico antes de executar.
Nenhum recurso desse laboratório foi criado nesta parte do aditivo.

## Decomposição e precondições: 39 C.2

A razão foi `Requires a provisioned disposable PostgreSQL C.2 cluster`.
A fixture `app_env` requer `CLARUS_DISPOSABLE_PG_CLUSTER=clarus_hc_*`, cluster_name
exato, banco `test_clarus_eval_*`, login inicial de administração e transação
adequada. Depois cria login/papéis próprios, muda ownership/comentário do banco,
confere a conexão realmente autenticada e restaura as alterações no teardown.
Esses efeitos não são autorizados em recursos históricos ou compartilhados.

| Casos | Família de obrigação |
|---:|---|
| 8 | Associações diretas/transitivas a quatro classes de papel recusadas antes de escrita/provider |
| 6 | M1: remoção do guard detectada nas associações especificadas |
| 4 | R6: associação permanece relevante mesmo sem SET/INHERIT |
| 1 | R5 interno: login real sem privilégios prepara e executa a avaliação |
| 4 | Política não é ampliada para proibições não aprovadas (`BYPASSRLS`, `REPLICATION` e dois papéis de filesystem/programa) |
| 3 | Mudança de conexão, associação dentro da operação e rechecagem antes do provider |
| 4 | R7: metadados ausentes/malformados recusados |
| 1 | Falha real de permissão de catálogo e classificação operacional |
| 1 | Identidade de sessão após SET ROLE |
| 6 | C2.11–14: propriedade real de chunks, incluindo os cinco negativos e positivo especificados |
| 1 | M2: confiar apenas na origem declarada é detectado |
| **39** | Total, sem duplicar parâmetros |

Os testes C.2 determinísticos de exceções/retry/holdout não executam esse catálogo
de roles real. Os guards próprios C01/F07 protegem outros recursos e identidades;
também não substituem esse laboratório. A lista nominal original permanece a prova
da população omitida, sem coleta ou execução nova desses 39 casos.

## Symlink e condições de aceite

O caso EF04 cria um link real e chama a reavaliação esperando recusa. O skip é
levantado no `OSError` de criação, antes dessa asserção. Portanto não comprova nem
uma falha de produto nem que o guard de symlink foi exercitado com sucesso. A
lacuna é específica; não invalida os 113 resultados positivos já observados nem
os converte em substitutos do caso omitido.

Critérios que permanecem explícitos para revisão e coordenação:

1. Não declarar os 66 como aprovados/executados; não confundir com deselections.
2. Se o aceite exigir todas essas integrações/propriedades, os respectivos skips
   são bloqueantes até prova válida ou decisão expressa e delimitada de escopo.
3. Não há, neste pedido, dispensa formal transcrita para esses 66 requisitos.
   O uso histórico de `--allow-historical-skips` permite registrar a execução;
   não constitui aceite de cobertura nem autorização para skips novos.
4. Serviço ausente nos novos cenários BK-023 continua sendo falha de preflight,
   não skip silencioso. Não alterar nomes/guards/pins/asserts para fabricar verde.
5. A R5 histórica continua vermelha por EF02 e EF06. A correção EF06 aprovada e
   validada focalmente agora não reescreve aquela R5 nem prova uma R5 nova verde.
   EF02, causalidade histórica EF04, revisão independente e CI hospedada continuam
   com seus estados específicos no checkpoint.

## Complemento da parte 2: evidência BK-021 e aplicabilidade

O registro histórico [specialized-postgres.txt](bk-021-evidence/d14-20261128/specialized-postgres.txt)
contém **65 passed em 140,64 s, exit 0**, em 28/11/2026, sem arquivos alterados
sob teste. São os mesmos 17 + 9 + 39 casos PostgreSQL; o symlink EF04 não integra
essa execução. Isso complementa a matriz acima com prova histórica real, sem
alterar os **66 skips efetivamente observados na R5 BK-023**.

A associação ao estado `b913b03e4a043fdc5865bd44da98366860f031ec` foi conferida
por conteúdo: os hashes dos **37 arquivos examinados** no snapshot da rodada
coincidem com os blobs daquele commit (cinco módulos produtivos, 29 arquivos do
pacote de avaliação e três módulos especializados de testes). O log não registra
`b913b03` como HEAD da execução: a execução antecede a criação desse commit.
Portanto a equivalência demonstrada é desses arquivos, não uma afirmação sobre
toda a árvore ou o HEAD usado naquela hora. [Comparação e hashes](bk-023-evidence/p4-d14/aditivo-ef02-part2/bk021-applicability.json).

Os 29 arquivos do pacote de avaliação e os três módulos especializados
permaneceram idênticos entre `b913b03` e `e6a0d5d`. Já o
[diff produtivo real](bk-023-evidence/p4-d14/aditivo-ef02-part2/bk021-to-bk023-production.diff)
mostra alterações em `indexing.py`, `processing.py`, `embeddings.py`, `rag.py` e
`generation.py`. Incluem observabilidade e classificação de falhas, contexto de
provider, publicação de tarefas, fencing/geração de processamento e caminhos de
retry. O fato de parte do delta ser observabilidade não dispensa regressão: esses
wrappers também executam nos caminhos de sucesso, exceção e interrupção.

| Cobertura histórica | Alcance do delta e lacuna BK-023 |
|---|---|
| Guardas de privilégios HC05–HC08; associação de roles, catálogo e identidade C.2 | Lógica de avaliação e testes estáveis: os PASS históricos são evidência relevante dos guards. Não comprovam o provisionamento, configuração/dependências ou execução desses cenários na candidata BK-023 |
| C23 — `test_C23_real_processing_indexing_repeated_without_cost` | Processamento/indexação reais e repetição sem custo extra atravessam módulos alterados. O PASS BK-021 não fecha regressão atual de preparação, publicação/fencing ou contabilização |
| C17 — `test_C17_actual_retry_keeps_ambiguous_reservation` | Retry real e reserva ambígua atravessam embeddings/provider e tratamento de falhas. Requer decisão sobre confirmação seletiva na árvore nova |
| C18 — `test_C18_embedding_auth_raw_error_aborts_without_retry` | Erro de autenticação de embedding, ausência de retry e proteção do erro bruto atravessam o wrapper de provider alterado |
| C21 — `test_C21_interrupt_actual_provider_preserves_reservation` | Interrupção real de provider e preservação da reserva atravessam o tratamento de exceções/contextos alterados |
| R5 **interno do C.2** — `test_R5_actual_unprivileged_application_can_prepare_and_run` | Login real sem privilégios prepara/executa a avaliação; integra processamento/indexação/embeddings/RAG/geração alterados. Não equivale ao perfil sistêmico R5 |
| Busca/resposta reais e C2.11–14 de propriedade dos chunks | O guard de avaliação estável não cobre sozinho regressões dos caminhos reais de preparação, recuperação e geração alterados |
| Symlink EF04 | Não há execução histórica desse caso no registro dos 65; permanece sem prova de exercício do link real |

**Decisão reservada à coordenação:** definir eventual reexecução seletiva das
integrações afetadas em laboratório próprio, ou delimitar expressamente o escopo
de aceite. Esses são possíveis gates de regressão; não há aprovação automática,
dispensa dos skips ou atribuição dos 65 PASS à árvore BK-023. Se as propriedades
forem obrigatórias para aceite, as lacunas permanecem bloqueantes até prova válida
ou decisão formal delimitada. Os guards estáveis têm suporte histórico mais
direto, com a mesma limitação de identidade ambiental e de candidata.

Nenhum dos 65 testes especializados nem o symlink foi executado na parte 2.
As 30 observações EF02 e os diagnósticos separados são relatados no
[relatório específico](bk-023-p4-ef02-diagnostic-report.md); nenhuma R5 global nova
foi executada. A população e as razões dos 66 skips originais permanecem intactas.


## Correções F1/F5 — complemento final local autorizado

Esta seção atualiza a aplicabilidade para além da comparação BK-021 anterior.
Os resultados históricos e os 66 skips da R5 vermelha permanecem intactos.

| Evidência histórica | Resultado confirmado | Proveniência e limite |
|---|---|---|
| BK-021, d14-20261128/specialized-postgres.txt | 65 PASS, 140,64 s | Há nodeids individuais e snapshot de fontes; equivalência parcial com b913b03 já demonstrada |
| [BK-022 inicial](bk-022-evidence/specialized-postgres.txt) | 65 PASS, 482,40 s; exit 0 | Log contém pontos/contagem, sem nodeids/JUnit; não atribuir individualmente os 65 nomes a esse log |
| [BK-022 remediation-01](bk-022-evidence/remediation-01/specialized-postgres.txt) | 65 PASS, 305,78 s; exit 0 | Log também só agrega contagens. O comando dos três módulos em reproduction.md e lf-overlay.json fornecem proveniência complementar, com essa limitação |

O lf-overlay mais recente confirma indexing/processing/embeddings/rag/generation/
signals equivalentes byte a byte aos blobs do HEAD BK-023. O diff
`5a0cee0..e6a0d5d` de `backend/apps` é vazio. Assim, o delta amplo em cinco
módulos desde BK-021 não representa sozinho a lacuna mais recente. A comparação
foi ampliada para `settings/base.py`, `signals.py`, `config/observability/*`,
`conftest.py` e demais módulos apps/config alterados desde BK-021.
[Hashes e proveniência](bk-023-evidence/p4-d14/final-local-validation/historical-postgres-provenance.json).

O delta produtivo posterior ao BK-022 concentra-se em
`config/observability/operations.retry_pending` (retry_status e contexto confiável),
`celery_signals` (pedido/publicação/falha de retry), enums de `events`, `metrics`
e opções Redis em `settings/base.py`. Middleware/ObservabilityConfig/logging,
signals e wrappers de pipeline já têm suporte histórico BK-022 na extensão
demonstrada pelos hashes. Conftest também mudou em BK-023: ajustes restritos ao
harness sistêmico/teardown; as três suítes usarão settings de teste, SDK fake e
seus logins reais, preservando fixtures e asserções.

| Cenário | Aplicabilidade verificada e alcance da revalidação |
|---|---|
| C17 | Prioridade de revalidação aprovada. Faz preparação/indexação real antes de injetar 429 e executar run; o caminho de indexação contém retry_pending. Porém o corpo injeta o erro **depois** da preparação, no embedding de consulta; não prova execução do ramo retry_pending apenas por passar. O mapeamento amplo da revisão não deve ser confundido com cobertura desse ramo específico |
| C23 | Exercita processamento/indexação reais e reuso sem custo; exige revalidação do pipeline/contexto. O ramo transitório de processing.py:410 não é necessariamente alcançado pelo sucesso |
| R5 interno C.2 | Exercita preparação e avaliação com login real sem privilégios; exige revalidação ponta a ponta. Não equivale ao perfil sistêmico R5 |
| C18/C21 | Preparação seguida de erro de autenticação/interrupção em run; não alcançam diretamente retry_pending nos caminhos revistos. Evidência BK-022 mais diretamente aplicável; ainda serão reexecutados por autorização dos 65 completos |
| HC05–08 e catálogo/papéis C.2 | Guards/testes estáveis, contexto com suporte BK-022. Prova histórica mais diretamente aplicável, sem transformar contagem agregada em JUnit nominal |
| Publicação Redis/retry Celery | Configurações novas não são integralmente exercitadas por suíte eager de PostgreSQL; dependem das provas sistêmicas/observabilidade próprias e da análise de equivalência |
| Symlink | Seleção independente; tentativa Linux/WSL autorizada, sem usar os 65 como substituto |

A coordenação autorizou agora os **65 especializados completos**, não só os três
prioritários, em laboratório novo identificado e descartável. Esta autorização
substitui a decisão de seleção ainda pendente no texto histórico; não concede
aprovação P4 ou dispensa automática. A execução atual será registrada separadamente
no relatório final, sem reclassificar os skips das R5 anteriores.
