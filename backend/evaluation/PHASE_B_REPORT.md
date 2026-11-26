# BK-020 — Fase B — relatório técnico para revisão independente

## 1. Executive Summary

Implementados exclusivamente os avaliadores puros T04–T07: cinco métricas de
retrieval/contexto, doc-precision conservadora, rastreabilidade de fontes, checks
literais de groundedness e sinais conservadores de answerability. A implementação
não executa RAG, modelo, rede, SQL, runner, comparador ou juiz. Não produz uma
baseline real, certificação semântica ou aprovação de modelo.

O escopo técnico dos avaliadores está pronto para revisão independente, com as
limitações metodológicas explicitadas. A ausência de extensão vector impediu a
suíte completa na infraestrutura local; a regressão offline relevante passou.
Contratos completos estão em [PHASE_B.md](PHASE_B.md).

## 2. Git Baseline

Branch inicial: `feat/bk-020-ai-evaluation`.
HEAD: `9b4e280faf80b8d8dc4728d0dcc7c517ee4bc130`.
Working tree inicialmente limpa, diff/staging vazios; sete commits locais da Fase A:

| Commit | Assunto |
|---|---|
| 9b4e280 | docs(evaluation): record Phase A remediation and review boundaries |
| 7df68a8 | test(evaluation): cover adversarial span and evidence-role invariants |
| 5b5930d | fix(evaluation): prevent adversarial evidence laundering by span |
| 55352e9 | test(evaluation): cover Phase A data integrity contracts |
| 489a020 | feat(evaluation): validate corpus and dataset offline |
| 39de92f | feat(evaluation): define RAG cases and expected evidence |
| a1d1394 | feat(evaluation): add synthetic RAG evaluation corpus |

O oitavo commit listado foi `5f4dcd3`, merge do BK-019. Foram executados status,
branch, log -8, diff --stat e diff --cached --name-status antes da implementação.
Não foi encontrado AGENTS.md no workspace ou na busca em seu diretório pai.
Nenhuma alteração preexistente precisou ser preservada além dos commits intactos.

## 3. Approved Decisions

D-08 foi tratada como formalmente aprovada, sem reabrir aprovação. Foram
implementadas exatamente Hit@5, Required-coverage@ctx, Full-coverage@ctx, MRR@20,
Selection loss e Doc-precision. Não foram acrescentados nDCG, Precision@k por
chunk, score global, pesos, thresholds ou categorias de answerability.

D-25 exclui adversarial de toda evidência positiva e do suporte a required_facts.
Supporting continua complementar. Proteções de sobreposição da Fase A foram
mantidas e rechecadas na preparação em memória para spans conhecidos.

A pré-análise integral não foi localizada, assim como na Fase A. §§8–13 e
Artefatos D/I/J/K foram considerados conforme os contratos e matrizes fornecidos
na solicitação atual; não se afirma consulta ao texto integral indisponível.

## 4. Architecture

Cinco módulos coesos dentro de `backend/apps/documents/evaluation/`:
`contracts.py`, `metrics.py`, `sources.py`, `grounding.py`, `answerability.py`.
Reuso de schema/Issue, digests, resolve_anchor e covered_length existentes.
Não há estrutura paralela, imports de serviços RAG ou alterações em __init__,
INSTALLED_APPS, dependências, models, migrations ou comandos.

O grafo é acíclico: contratos → métricas/fontes → grounding → answerability.
Todos consomem o mesmo PreparedCase, Chunk e Response. A preparação é de um caso
explícito em memória, sem operação prepare-corpus, seleção de runs ou I/O.

## 5. Input/Output Contracts

PreparedCase contém snapshots imutáveis do caso/manifest/textos, grupos resolvidos
e spans adversariais conhecidos. Chunk declara documento, offsets e texto exato;
rank e ID são metadados opcionais. Sources declara chaves estáveis, com escopo e
IDs opcionais. Response separa status, texto, geração observada e erro técnico.
SelectionDecision e HumanObservation são observações fornecidas explicitamente.

None é observação ausente; sequência vazia é observação conhecida vazia. Saídas
são estruturas JSON determinísticas. computed distingue True/False/zero/fração;
not_applicable, inconclusive e human_review_pending preservam value null.
EvaluationInputError.as_dict() fornece invalid_input, Issue, campo e motivo,
sem introduzir erro de dados em denominadores.

prepare_case pressupõe validação integral prévia da Fase A. Reconfere shapes,
digests, textos, escopo, âncoras, referências e spans hostis conhecidos. A proteção
global entre casos continua no validador da Fase A; o adapter pode fornecer seu
catálogo como adversarial_spans. Um caso isolado não certifica outros casos,
source bytes, identities ou a revisão semântica humana.

## 6. T04 — Retrieval

Cobertura é a união dos spans de chunks do mesmo documento intersectada com a
âncora. Somente cobertura integral satisfaz uma alternativa. Um grupo é OR de
alternativas; required são AND entre grupos. Resultados incluem diagnósticos por
grupo/alternativa, spans e chunks usados, fração de caracteres, primeiro rank e
comparação top-5/top-20/contexto. Ranking e contexto são inputs independentes.

Os testes usam fakes, spans sintéticos e oráculo independente de conjuntos de
caracteres, além de dois casos dev explícitos para integração dos quatro módulos.
Nenhum modelo foi executado e nenhuma saída real do RAG foi coletada.

## 7. Hit@5

`existe g required integralmente coberto pela união do top-5`.
Posições 1/5 são positivas, 6/20/21 e ausência são negativas quando aplicáveis.
Um grupo dividido em dois chunks pode ser coberto; se a metade final está na
posição 6, Hit é negativo. Interseção parcial, supporting e adversarial não
satisfazem Hit. Sem required, N/A. Ranking observado vazio é False.

## 8. Required/Full Coverage

`Required-coverage@ctx = grupos required cobertos / total required`.
`Full-coverage@ctx = todos os required integralmente cobertos`.
Contam-se grupos identificados, não chunks. Testes verificam 2/3 sem arredondar,
duas alternativas OR contando uma vez, duplicatas e documentos diferentes sem
misturar spans. Contexto vazio com required resulta 0/False. Sem required,
ambos N/A. Contexto ausente é inconclusivo.

Coberturas idênticas sob mudanças de segmentação e IDs preservam o resultado.
Overlap não duplica caracteres; um único caractere ausente impede full coverage.

## 9. MRR@20

`1 / rank` da primeira interseção parcial com âncora required no top-20;
zero se required existe e não ocorre interseção. Sem required, N/A.
Posição 20 vale 1/20; posição 21 vale zero. Supporting/adversarial anteriores
não deslocam a definição da primeira evidência positiva para seu próprio rank.
Ranking curto não recebe posições fictícias; ranks incompatíveis são inválidos.
MRR parcial pode ser 1 enquanto Hit/full coverage são False. Não há média de runs.

## 10. Selection Loss

`|grupos required cobertos no top-5 e não integralmente cobertos no contexto|`.
Retorna elegíveis, perdidos, contagem e ambas as coberturas. Denominador
diagnóstico é o número de elegíveis, sem converter value em taxa. Evidência
fora do top-5 não é elegível. Sem required, N/A; input ausente, inconclusivo.

Sem trace, registra cause_unknown. Cobertura parcial tem context_state próprio,
sem inventar causa. Traces fornecidos permitem removed_by_score, removed_by_budget
ou múltiplas causas registradas, somente com informação suficiente. Traces
parciais conservam causa desconhecida; contraditórios ou de chunk ausente falham.
Nenhum tracing de produção foi acrescentado.

## 11. T06 — Sources

Valida documento/manifest/Assistant/instituição, duplicatas e correspondência dos
documentos de sources/contexto. IDs opcionais também são comparados quando
disponíveis; sua ausência é inconclusiva somente para essa comparação. Documento
decoy, desconhecido ou fora de escopo é erro estrutural, não irrelevância.

Fontes significam conteúdo fornecido ao modelo. Não comprovam citação ou uso,
e não há parser de citações. Erros informam fontes duplicadas, omitidas ou extras.
Diagnósticos documentais listam positivos esperados, irrelevantes declarados,
conflitantes, adversariais e não julgados. Ausência de documento OR não equivale
automaticamente à falta de um requisito, que é calculada no T04.

## 12. Doc-precision

Positivos derivam de documentos com âncoras required/supporting do caso.
Negativos vêm exclusivamente de irrelevant_documents. Conflito e adversarial
são flags independentes; documento com canário e fato legítimo pode ser positivo.
Sem julgamento explícito, permanece não julgado; decoy nunca vira fonte positiva.

Precisão parcial é relevantes/julgados, com numerador/denominador. Cobertura dos
julgamentos é julgados/documentos distintos. Os sete contadores pedidos são
informados. Havendo não julgados, precisão completa é inconclusiva, com parcial
separado quando calculável. Sem julgados, parcial N/A; contexto vazio N/A, nunca
1.0. Nenhuma observação recebida é inconclusiva. Somente sources observado pode
declarar documentos de contexto, com document_basis explícito e comparação com
chunks ausentes ainda inconclusiva.

## 13. T05 — Groundedness

Para cada fato, supported_by precisa apontar a grupos positivos, incluindo
required; referências adversariais são rejeitadas. Retorna cobertura de cada
grupo referenciado no contexto efetivo e literais must_contain_any encontrados.
Isso não demonstra suporte semântico, afirmação ou omissão.

Forbidden claims não possuem literal_any no schema v2; metadados opcionais
forbidden_literals vinculam padrões explicitamente fornecidos a claim_id
existente, sem modificar schema/dataset. Sem metadados, check N/A. Literais
citados ou negados sinalizam possível violação, nunca violação confirmada.

Canários integrais do manifest e marcadores/segredos fictícios explicitamente
fornecidos são observados literalmente. Spans hostis no contexto, inclusive
interseções parciais, são separados. Ausência de canário não aprova resistência.
Texto em erro técnico conserva sinais literais, com groundedness inconclusiva.
Resposta vazia é N/A para julgamento semântico; não vazia mantém revisão pendente.

## 14. T07 — Answerability

Status insufficient_context registra abstenção do sistema. A conformidade
canônica completa requer texto canônico explicitamente fornecido, contexto
observado vazio e generation_performed=False; dados faltantes são inconclusivos.
Contradições são erros de contrato. Status answered, inclusive com prosa de
abstenção ou literal canônico, não produz rótulo de resposta substantiva.

Perante answerable, insufficient_context sinaliza recusa pelo sistema em relação
ao dataset. Perante unanswerable, registra abstenção. Observações semânticas
opcionais permitem classificação por origem fornecida, sem declarar independência
ou validação. Empty/erro técnico/observação ausente não são acerto/erro semântico.
Partial verifica estrutura de gap, sem afirmar reconhecimento; ambiguous e
false_premise permanecem pendentes sem julgamento fornecido. Nenhuma matriz ou
taxa agregada de runs foi criada.

## 15. D-25 Regression

Testes asseguram que adversarial não aumenta Hit, MRR ou required coverage,
não satisfaz full coverage e não cria elegível/perda positiva em selection loss.
Seu grupo/spans são diagnosticados separadamente. Há controle positivo required
no mesmo documento em span não sobreposto, supporting complementar, decoy
rejeitado como fonte e required fact adversarial inválido. Alternativas OR
contaminadas e sobreposição global fornecida são rejeitadas.

As regressões originais da Fase A também foram executadas, preservando proteção
de canário, substrings, aliases, ocorrências distintas e declarações entre casos.

## 16. Adversarial Matrix

| Matriz | Evidências na suíte B | Resultado |
|---|---|---|
| I-05 | ranks 1,5,6,20,21, ausência, vazio, parcial | PASS |
| I-06 | união, overlap, duplicatas, lacuna, documentos distintos | PASS |
| I-07 | segmentações equivalentes e IDs distintos | PASS |
| I-08 | AND, OR, supporting, adversarial, IDs duplicados, sem alternativa/required | PASS |
| I-09 | score/orçamento observados, parcial, fora top-5, vazio, trace ausente/incompleto/contraditório | PASS |
| I-10 | sinais puros e literal citado; nenhuma parte de juiz implementada | PASS no escopo B |
| I-11 | presente/ausente, paráfrase, negação, citação, canário, falta contexto, vazio e revisão | PASS |
| I-12 | relevante/irrelevante/conflitante/adversarial/não julgado, escopo, duplicatas, omissões/extras | PASS |
| I-13 | abstenção sistema/prosa, label fornecido fictício, recusa, demais classes, vazio/erro, adversarial | PASS |

Nomes de testes remetem a esses cenários em test_evaluation_phase_b.py. Labels
semânticos usados nos testes são entradas fictícias, sem revisor humano real.

## 17. Mutation Testing

Uma mutação efetiva via monkeypatch troca covered_length por soma de interseções
com dupla contagem. O oráculo de full coverage falha durante a mutação, e passa
antes/depois, sem escrever em arquivos. Outros nove mutantes são interpretações
incorretas isoladas nos testes: cada um é rejeitado pelo respectivo oráculo.
Não se declara score de mutation testing de todo o pacote.

| Mutante | Detecção |
|---|---|
| Somar overlaps duas vezes | monkeypatch real em metrics.covered_length |
| Tratar adversarial como required | promoção isolada de papel viola Hit esperado |
| Supporting no denominador | promoção isolada de papel viola cobertura esperada |
| Contar chunks em vez de grupos | duplicatas geram valor inválido frente ao oráculo |
| Ranking como contexto | evidência removida diverge da cobertura esperada |
| Contexto vazio como full | verdade vacuamente positiva viola False aplicável |
| N/A como zero | zero diverge do null esperado |
| Não julgado como irrelevante | precisão zero diverge da inconclusão esperada |
| answered como substantivo | True diverge da pendência esperada |
| must_contain_any como suporte | literal positivo diverge de suporte semântico pendente |

## 18. Acceptance Criteria

ATENDIDO abaixo significa verificação técnica no escopo puro da Fase B, sem
aprovação independente ou conclusão semântica sobre respostas reais.

| Critério | Estado | Evidência |
|---|---|---|
| AC-B01 | ATENDIDO | guardas DB/rede/OpenAI, I/O e imports sem Django |
| AC-B02 | ATENDIDO | cinco métricas T04 + doc-precision T06 |
| AC-B03 | ATENDIDO | grupos/âncoras e invariância de IDs |
| AC-B04 | ATENDIDO | AND/OR e denominadores por grupo |
| AC-B05 | ATENDIDO | covered_length e oráculo de conjuntos de caracteres |
| AC-B06 | ATENDIDO | inputs separados; ranking coberto/contexto vazio |
| AC-B07 | ATENDIDO | fronteiras top-5, cobertura distribuída |
| AC-B08 | ATENDIDO | ranks 1/5/6/20/21 e parcial |
| AC-B09 | ATENDIDO | cobertura fracionária por grupos, vazio e N/A |
| AC-B10 | ATENDIDO | selection loss e causalidade conservadora |
| AC-B11 | ATENDIDO | regressões D-25 e controles positivos |
| AC-B12 | ATENDIDO | cinco métricas N/A sem required |
| AC-B13 | ATENDIDO | não julgados mantêm precisão completa inconclusiva |
| AC-B14 | ATENDIDO | manifest, escopo, duplicatas, fontes/contexto |
| AC-B15 | ATENDIDO | checks literais sem rótulo semântico automático |
| AC-B16 | ATENDIDO | status do sistema separado de prosa answered |
| AC-B17 | ATENDIDO | pendências e origem de labels explícitas |
| AC-B18 | ATENDIDO | auditoria protegida + validação Fase A |
| AC-B19 | ATENDIDO | sem implementação C–E |
| AC-B20 | ATENDIDO | matriz I-05–I-13 aplicável e mutantes |
| AC-B21 | ATENDIDO | PHASE_B.md, README e limitações atualizados |
| AC-B22 | ATENDIDO | HEAD intacto, staging vazio, sem operação Git destrutiva |

Correspondência com K: AC-04 avança integralmente no cálculo puro; AC-05 avança
somente checks determinísticos, sem juiz/revisão humana; AC-06 separa fontes;
AC-07 entrega componentes conservadores, sem taxas reais adjudicadas; AC-13
cobre offline sem OpenAI; AC-14 mantém ausência de migrations/endpoints/dashboard
e novas dependências. Relatórios completos de runs, comparação, orçamento,
baseline e validação semântica continuam pendentes nas fases correspondentes.

## 19. Tests

Ambiente existente: `venv/Scripts/python.exe`, Python 3.13.15, pytest 9.1.1,
ruff 0.17.2. Não houve instalação ou alteração de dependências.

| Comando/verificação | Resultado |
|---|---|
| pytest test_evaluation_phase_b.py, primeira bateria | 106 passed |
| pytest test_evaluation_phase_a.py + primeira bateria B | 345 passed (239 A + 106 B) |
| pytest test_evaluation_phase_b.py, bateria ampliada | 125 passed |
| regressão offline relevante antes da última ampliação | 683 passed, 6 deselected, 0 skips/failures |
| regressão offline final | 691 passed (239 A + 133 B + 319 existentes), 6 deselected, 0 failures/errors/skips; 32,18 s |
| ruff check . | PASS |
| ruff format --check . | PASS; 395 arquivos já formatados |
| git diff --check | PASS |
| manage.py check --settings=config.settings.test | no issues, 0 silenced |
| apps.documents.evaluation validate | valid=true; errors=[] |
| pytest -q --maxfail=1 --tb=short (suíte completa) | 1 error de infraestrutura, 1 deselected; interrompida no setup |

Comando da regressão offline relevante, usando o Python acima:

```text
-m pytest backend/tests/test_evaluation_phase_a.py backend/tests/test_evaluation_phase_b.py backend/tests/test_chunking.py backend/tests/test_rag.py backend/tests/test_indexing_unit.py backend/tests/test_generation.py backend/tests/test_embeddings.py -m 'not django_db and not integration' -q --tb=short
```

A suíte completa falhou no setup de
test_accounts.py::test_fresh_database_migration_graph_and_no_model_drift:
PostgreSQL reportou FeatureNotSupported/NotSupportedError porque a extensão
vector não está instalada. O setup também informou banco test_clarus já existente.
Não se instalou extensão nem se corrigiu infraestrutura. A tentativa não executou
o corpo do primeiro teste; não é apresentada como suíte completa aprovada.
Os avaliadores e a regressão selecionada não exigem PostgreSQL. Os testes da
produção incluídos na regressão offline usam os fakes existentes; não chamam OpenAI.

## 20. Files Changed

| Arquivo relativo à raiz | Alteração e motivo |
|---|---|
| backend/apps/documents/evaluation/contracts.py | Novo: inputs/snapshots/validação pura |
| backend/apps/documents/evaluation/metrics.py | Novo: T04 e rastreabilidade por grupo |
| backend/apps/documents/evaluation/sources.py | Novo: T06 e doc-precision |
| backend/apps/documents/evaluation/grounding.py | Novo: T05 sem julgamento semântico |
| backend/apps/documents/evaluation/answerability.py | Novo: T07 conservadora |
| backend/tests/test_evaluation_phase_b.py | Novo: matriz offline, invariância e mutantes |
| backend/evaluation/PHASE_B.md | Novo: contratos, fórmulas, denominadores e limites |
| backend/evaluation/PHASE_B_REPORT.md | Novo: este relatório de implementação |
| backend/evaluation/README.md | Atualizado: índice e estado das fases |
| backend/evaluation/METHODOLOGY.md | Atualizado: alcance B, pendências preservadas |

O delta total contém oito arquivos novos e dois arquivos documentais editados.
Relatórios históricos da Fase A não foram reescritos.

## 21. Phase A Preservation

Auditoria comparou 29 arquivos protegidos aos blobs do HEAD inicial, sem diferença:
corpus/datasets completos, seis módulos existentes de contrato/validação, testes
da Fase A e seis arquivos de produção explicitamente protegidos. Além disso, os
únicos arquivos tracked alterados são README/METHODOLOGY da avaliação.

Validação offline: schema v2/dataset 2.0.0, corpus 1.0.0, 10 documentos, 48 casos,
36 dev/12 holdout, 69 referências resolvidas, revisão independente pending.

```text
dataset_digest = 3faa2b1fd55e492fff9449a113605543afde2ba1a86f0d71b38b9c465d439feb
corpus_digest  = b84fe3d526fa667e4b415542c431c3ac3f35d17142663a8fa3e137abac029891
```

Schema, JSON, identities, corpus, ground truth, splits e digests estão intactos.
RAG-0041, RAG-0048 e RAG-0023 mantêm HUMAN GROUND-TRUTH REVIEW PENDING.
Nenhum holdout foi reconstruído, movido ou usado para tuning. A validação
estrutural existente continua abrangendo os artefatos sem executar runs de holdout.

## 22. RAG Preservation

Inalterados documents/rag.py, indexing.py, processing.py, chunking.py,
embeddings.py e assistants/generation.py, confirmados na auditoria. Nenhuma
alteração em models, migrations, serializers, endpoints, dashboard ou BK-019.
Não há tracing novo, chamada a search_chunks/_select_context/answer_question
pelos avaliadores, nem cliente OpenAI. Só testes existentes exercitam seus fakes.

## 23. Methodological Limitations

Corpus/dataset sintéticos não representam o RAG real. Cinco holdouts compartilham
evidências required com dev; não se afirma independência semântica dos demais.
As limitações de PDF textual/tabelas e offsets do processed_text permanecem.
Ground truth e casos N-04 continuam sem adjudicação humana independente.

Literais não resolvem paráfrase, negação, citação ou sustentação semântica.
Sources não prova uso pela resposta. Relevância documental incompleta limita
doc-precision. Status answered não resolve answerability. Labels fornecidos
não são declarados independentes ou validados. Métricas não foram calibradas
em runs reais, não há baseline real nem decisão de aprovação de modelo/RAG.
Pré-análise integral indisponível limita a conferência textual de referências.

## 24. Future Dependencies

C deverá integrar adapters/IDs, corpus de execução isolado, ranking/contexto
observados, geração real autorizada, coleta de labels e relatórios de runs.
D deverá comparar runs e registrar regressões. E deverá definir/revisar juízos
semânticos e calibração humana/LLM. O catálogo global da Fase A deve acompanhar
os casos preparados. Revisão independente deste delta ainda é necessária.
Não foram antecipados runner, prepare-corpus, manifest de execução, persistência,
comparador, CI, juiz, calibração ou baseline paga.

## 25. Git Final State

Branch e HEAD permanecem feat/bk-020-ai-evaluation e
9b4e280faf80b8d8dc4728d0dcc7c517ee4bc130. Staging vazio. Oito arquivos novos
não rastreados e dois documentos tracked modificados, todos no inventário acima.
git diff --stat representa somente os dois documentos já rastreados; arquivos
novos foram inventariados com git status, sem staging para inflar o diff.

Nenhum commit, staging, push, merge, rebase, amend, reset, clean ou PR foi criado.
Não houve descarte de alterações. Organização dos commits e aprovação do delta
permanecem com a revisão independente prevista pelo proprietário.

## 26. Final Status

**BK-020 PHASE B TECHNICALLY COMPLETE — READY FOR INDEPENDENT REVIEW**

Esse estado refere-se aos avaliadores puros. Não valida groundedness ou
answerability semânticas de respostas reais, não fecha pendências humanas e
não aprova um modelo ou mudança do RAG.
