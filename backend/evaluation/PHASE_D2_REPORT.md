# BK-020 — Fase D.2: F-07, F-08 e F-09

## 1. Executive Summary

Elegibilidade de interpretação corrigida no fluxo completo: casos, agregados,
direções, melhorias, T10 e serialização consultam a mesma política. F-07 foi
reproduzido no núcleo e na CLI antes da correção. Controles 3+3 válidos continuam
funcionando nos três sentidos. F-08 tem teste independente da guarda dirty em
comparability; F-09 documenta inventário versus candidato T10.

A segunda revisão confirmou F-01–F-06 resolvidos, mas concluiu **CHANGES REQUIRED —
F-07 HIGH**. Este é um relatório técnico de remediação, não o parecer independente
seguinte. A nova revisão permanece pendente. Nenhuma baseline/qualidade/severidade
foi aprovada automaticamente.

## 2. Git Baseline

Branch confirmada: `feat/bk-020-ai-evaluation`.
HEAD: `39fc8ea76ea7a6a272a3ba3e205e8baf88b0048f`.
Antes de editar: management command já modificado e oito arquivos untracked D/D.1;
staging vazio. Status, branch, log -8, diff stat/name-status/cached e untracked
foram inspecionados. Snapshot externo preservou os nove arquivos locais e hashes
dos 534 rastreados. Nenhuma alteração anterior foi descartada/substituída pelo HEAD.

Nenhum AGENTS.md aplicável foi encontrado no repositório ou ancestrais. O relatório
integral da segunda revisão não foi localizado em docs/evaluation/`.claude`;
usaram-se o veredito e as reproduções fornecidos pelo proprietário. Não se alega
leitura de documento indisponível. As pré-análises integrais continuam ausentes.

## 3. Findings Matrix

| Finding | Estado técnico D.2 | Evidência |
|---|---|---|
| F-07 HIGH | Corrigido; sujeito à nova revisão | Política central com contexto; CLI; matriz completa; mutações de bypass |
| F-08 LOW | Cobertura independente adicionada | Controle clean e alteração apenas de dirty; mutação restrita a comparability |
| F-09 INFO | Documentado | PHASE_D.md: aborto seguro, proveniência, exclusão, escopo e inventário ≠ T10 |

## 4. F-07 Root Cause

D.1 calculava required=3 e registrava insufficient_independent_repetitions, mas
`metric_interpretation_allowed` recebia apenas tipo declarado, dimensão e estado
técnico. Comparability não incorpora insuficiência de repetições em seu status.
Assim, VALID_CONTROLLED com 1+1 continuava produzindo interpretações de geração.
Contradições também não eram consultadas pela política. O blocker global não
impedia construir favorable/unfavorable, melhorias e candidatos antes de concluir
inconclusive. Não era um defeito do contador de runs nem da matemática D-08.

## 5. Interpretation Eligibility Policy

A função pura existente foi aperfeiçoada; não foi criado outro mecanismo de
aprovação. Inputs: tipo declarado, dimensão, descriptor técnico produzido pela
comparabilidade (grupos efetivamente observados, contradições e avaliador),
quantidades elegíveis baseline/candidate, mínimo já aprovado e blockers de
corpus/processamento/código/configuração/população.

Retorna allowed, reasons, required_baseline_runs, required_candidate_runs,
actual_baseline_runs e actual_candidate_runs. A política trata separadamente:

- Fonte INVALID: sem interpretação métrica, preservando a correção F-02.
- Falta de compatibilidade do avaliador e demais evidências impeditivas: descrição.
- Retrieval/index/ingestion: demais dimensões sempre não causais, conforme F-01.
- Geração/prompt/end-to-end: 3+3 para dimensões fora de retrieval/contexto.
- Contradição: impede interpretação de geração mesmo com 3+3.
- Retrieval/contexto: não herdam isoladamente a insuficiência de runs de geração;
  continuam dependendo de suas próprias evidências comparáveis e população.

Os blockers globais de repetição/contradição são consumidos por dimensão, em vez
de serem copiados cegamente para todas elas. O restante das limitações aprovadas
continua impeditivo. A conclusão global conserva D-18/PD-01 integralmente.
Evidência ausente não vira equivalência: por exemplo, ingestion sem atestado de
âncoras mantém seus deltas comuns descritivos.

## 6. Interpretation Call Graph

```text
CLI evaluate_rag compare
  load_sides / validate_run
  compare_runs
    eligible_runs (complete, split, IDs independentes, exclusões)
    comparability (fontes/texto/índice/pipeline/código/avaliador/contradições)
    populations (case_id+case_digest, datasets e população fixa)
    contexto de blockers e contagens aprovadas
    metric_interpretation_allowed [decisão única por dimensão/métrica]
      pares válidos → direção por caso / observed_changes
      mesma allowed → melhorias / candidato métrico T10
      valores individuais → médias/min/max → direção agregada
      mesma decisão → interpretation_eligibility por caso e agregado
    isolation_incidents [fluxo de auditoria D.1, funcionalmente inalterado]
    conclusão global [sem aprovação ou confirmação de regressão]
  envelope / validate_comparison
    reaplica metric_interpretation_allowed com o contexto da análise
    recusa contradições entre decisão, caso, agregado, observed, melhoria e T10
  write_comparison [mesma escrita exclusiva/atômica]
```

`direction` é apenas aritmética descritiva; recebe preference=None quando a decisão
nega interpretação. `candidate_record` não classifica qualidade: o único call de
métrica é condicionado à mesma allowed. O outro call é de isolamento, separado.
A serialização recusa inconsistência, não remove candidatos silenciosamente.
O management command não implementa uma política própria.

## 7. Eligibility Matrix

Matriz-base, sempre condicionada às evidências das outras colunas:

| Tipo coerente | Runs B+C | R/C permitidos | Groundedness/answerability e demais dimensões | Motivo quando suprimidas |
|---|---|---|---|---|
| retrieval | 1+1 / 2+3 / 3+2 / 3+3 | Sim, com evidência | Não | noncausal_observation_only |
| index | 1+1 / 2+3 / 3+2 / 3+3 | Sim, com evidência | Não | noncausal_observation_only |
| ingestion | 1+1 / 2+3 / 3+2 / 3+3 | Condicionado a fontes/texto/âncoras | Não | noncausal_observation_only e lacunas aplicáveis |
| generation | 1+1 / 2+3 / 3+2 | Sim, com evidência | Não | insufficient_independent_repetitions |
| generation | 3+3 | Sim, com evidência | Sim, com evidência | — |
| prompt | 1+1 / 2+3 / 3+2 | Sim, com evidência | Não | insufficient_independent_repetitions |
| prompt | 3+3 | Sim, com evidência | Sim, com evidência | — |
| end_to_end | 1+1 / 2+3 / 3+2 | Sim, com evidência | Não | insufficient_independent_repetitions |
| end_to_end | 3+3 | Sim, com evidência | Sim, sem causalidade isolada | — |

Matriz complementar de evidências/contradição, cruzada com cada linha acima:

| Tipo | Runs | Contradição | Comparabilidade real | Dimensão | Interpretação | Saída permitida | Motivo |
|---|---|---|---|---|---|---|---|
| Qualquer | Qualquer | Qualquer | INVALID | Todas métricas | Não | Valor/delta/observed_change ou unchanged | source_documents_changed |
| Qualquer | Qualquer | Qualquer | UNVERIFIED por avaliador | Todas métricas | Não | Descritiva | evaluator_compatibility_unverified |
| Qualquer | Qualquer | Qualquer | UNVERIFIED por dirty | Todas métricas | Não | Descritiva | dirty_or_unverified_code e códigos associados |
| Qualquer | Qualquer | Qualquer | População/dataset incompatível | Todas métricas | Não | Interseção descritiva | divergent_case_populations / dataset_identity_not_equivalent |
| Tipos representáveis | Até 3+3 | Sim | UNVERIFIED pela contradição | Geração e demais dimensões não R/C | Não | Descritiva | experimental_declaration_contradiction |
| Tipos representáveis | Até 3+3 | Sim | Demais evidências verificadas | Retrieval/contexto | Condicionada | Direção descritiva interpretável, sem causalidade isolada | Não herdar apenas blocker de geração |
| generation/prompt/end_to_end | Até 3+3 | Não | LIMITED hipotético com evidências | Geração | Só 3+3 | Conforme política | Fronteira testada, não atestado de âncoras |

A matriz executada usa 11 pares tipo/coerência representáveis × quatro contagens ×
três proveniências × três sentidos = **396 comparações completas**, examinando
retrieval, contexto, groundedness, answerability, fontes e operação. Cada uma
verifica valores, pares, direção agregada, elegibilidade/motivos, melhorias, T10,
conclusão e JSON serializado. São 2.376 linhas por dimensão na exportação externa
`/tmp/clarus-d2-eligibility-matrix.csv`, sem perguntas/respostas ou runs brutas.
SHA-256: `97e25042a0ef32be3df2ba84ca8ac6f9fc31d00b6ae7224cf0bef80985ae2db3`.
A fonte reproduzível é `CONDITIONS`, `COUNTS`, `matrix_result` e o teste
`test_full_eligibility_matrix` no novo arquivo de testes.

Não se inventaram combinações impossíveis: end_to_end permite todos os grupos no
contrato atual, portanto não há declaração contraditória construível nessa
categoria. Ingestion com texto diferente não produz um VALID/LIMITED real sem
prova de âncoras. LIMITED foi exercitado em 12 testes de fronteira da política;
não foi fabricada evidência no run/1 ou um relatório LIMITED completo.

## 8. Generation Reproductions

Antes da correção, foram adicionados e executados 38 testes iniciais: **28 falhas
esperadas** nos negativos (núcleo e CLI, piora e melhora) e dez controles aprovados.
As falhas ocorreram na existência de T10/melhoria de geração, antes de exigir o
novo diagnóstico. Os 182 testes D/D.1 existentes ainda passavam antes da correção.

| Reprodução | Antes | Depois |
|---|---|---|
| P-D2-01 generation 1+1 | Blocker coexistia com interpretação/T10 ou melhoria | Descritivo, sem T10/melhoria de geração |
| P-D2-02 generation 2+3 | Mesmo defeito | Mesmo bloqueio correto |
| P-D2-03 generation 3+2 | Mesmo defeito | Mesmo bloqueio correto |
| P-D2-04 prompt 1+1 | Mesmo defeito | Mesmo bloqueio correto |
| P-D2-05 end_to_end 1+1 | Mesmo defeito | Mesmo bloqueio correto |
| P-D2-06 generation contraditória 1+1 | Interpretação indevida | Repetições e contradição rastreáveis, sem geração interpretada |
| P-D2-08 generation contraditória 3+3 | Interpretação indevida | Contradição continua impeditiva |

Cada reprodução foi executada pelo núcleo e pelo CLI real, nos sentidos favorável
e desfavorável. Payloads sintéticos com IDs únicos b-*/c-*, mesmo caso/digest,
fontes compatíveis, código clean e sinais literais/abstenção; nenhum conteúdo real.

## 9. Positive Controls

Generation/prompt/end_to_end 3+3 coerentes, seis IDs distintos, população fixa,
fontes iguais, mesmo avaliador clean, sem blockers. Piora permite candidato pendente;
melhora permite improvement não confirmado; igualdade não cria candidato.
Os nove controles puros e nove CLI passaram. VALID_CONTROLLED ou VALID_END_TO_END
mantêm seus nomes. 3+3 não atribui severidade nem confirma qualidade semântica.

## 10. Per-case Interpretations

Antes, um canary false→true e undue_refusal false→true podiam produzir unfavorable
com uma única run. Agora, a mesma observação continua com delta +1, mas com
observed_change, allowed=false e o motivo aplicável. O sentido inverso conserva
delta -1, sem melhoria interpretada. Valores computed/N/A/inconclusive continuam
sob os mesmos critérios; pares inválidos não entram em denominadores.
O diagnóstico opcional é o mesmo compartilhado com o agregado.

## 11. Aggregate Interpretations

Média/min/max/valores individuais continuam descritivos quando não há elegibilidade.
A mesma decisão determina preference=None para a direção agregada. Não se recupera
interpretação proibida por média. A mutação M-D2-06 altera somente o agregado e é
detectada apesar de os casos permanecerem corretamente descritivos.
Sem observações válidas, allowed=false/missing_observation, valor/delta ausentes.

## 12. T10 Candidates

O ponto de criação métrica exige allowed e direção unfavorable produzidos pela
mesma decisão. Insuficiência, contradição, INVALID, avaliador não verificado,
dirty e população impeditiva não geram T10 métrico de uma dimensão suprimida.
M-D2-07 constrói candidato diretamente do delta bruto e é detectado no resultado
completo. O writer reaplica a política e recusa esse bypass antes da publicação.
Candidatos legítimos continuam pending, reviewer=null, severity=null e
confirmed_regression=false. Isolamento não é confundido com candidato métrico.

## 13. Improvements

A mesma allowed controla improvements, sem regra compensatória. Os testes cobrem
piora/melhora/igualdade e nenhuma entrada favorável escapa com poucas runs ou
contradição. A serialização também rejeita improvement injetado para métrica
suprimida. Valores brutos favoráveis podem aparecer como observações não causais.

## 14. Contradictions

O mecanismo existente confronta declaração e grupos efetivamente alterados.
Generation declarada com retrieval também alterado permanece contraditória; 3+3
satisfaz a quantidade, mas não esclarece a intenção experimental. A política não
escolhe silenciosamente end_to_end. O blocker global e o motivo por dimensão
permanecem. M-D2-02 remove somente a condição interpretativa de contradição; o
blocker global continua registrado e o teste detecta o T10 indevido mesmo assim.

## 15. Incomplete/Duplicate Runs

Três arquivos baseline com uma incomplete/aborted dão apenas duas elegíveis.
Duas cópias do mesmo run_id também dão duas, não três, mesmo em caminhos distintos.
Núcleo e CLI verificam os três cenários. Retries não alteram o total. Deltas
comuns permanecem; geração fica suprimida por insufficient_independent_repetitions.
Incidente de run abortada permanece no inventário global, fora da população.
M-D2-04 e M-D2-05 detectam a inclusão/duplicação indevida com resultado completo.

## 16. F-08 Dirty Guard

Controle: seis runs clean, gen 3+3 coerente, VALID_CONTROLLED, avaliador verificado
e nenhum blocker. Altera-se **só** dirty de uma run. Esperado/obtido:
evaluator_compatibility.status=unverified, comparabilidade UNVERIFIED, conclusão
inconclusive e deltas preservados.

M-D2-03 neutraliza exclusivamente a atribuição de clean em comparability. Não
altera received_run_has_dirty_code nem fonte/caso/repetições. A conclusão global
ainda pode ser inconclusiva pelo blocker redundante; o teste falha especificamente
porque o avaliador passa a verified e a comparabilidade a VALID. Código legítimo
volta a passar. Não foi necessário mudar o comportamento funcional da guarda.

## 17. F-09 Documentation

PHASE_D.md explica que incidentes reais normalmente abortam seguramente o runner,
podendo aparecer em aborted/incomplete ou entradas excluídas. D.1 preserva esses
registros com run/lado/status/split, escopo, exclusões e evidência sanitizada, sem
contribuição métrica indevida. Inventário ≠ T10: não promete candidato, severidade,
conclusão de qualidade ou alerta causal para todo incidente.
O código funcional do inventário e sua deduplicação não foram alterados em D.2.

## 18. Mutation Testing

| Mutação D.2 | Alteração restrita | Falha específica observada | Resultado |
|---|---|---|---|
| M-D2-01 | Remover contagem mínima na política | T10 de geração com 1+1/2+3/3+2, prompt/end_to_end 1+1 | Killed em cinco cenários |
| M-D2-02 | Remover restrição de contradição na política | T10 indevido em generation 3+3 contraditório | Killed |
| M-D2-03 | Neutralizar dirty só em comparability | Avaliador verificado/comparabilidade VALID | Killed |
| M-D2-04 | Aceitar incomplete nas elegíveis | Geração interpretada com apenas duas runs completas | Killed |
| M-D2-05 | Duplicar contribuição do mesmo ID | Geração interpretada com duas runs independentes | Killed |
| M-D2-06 | Usar preferência direta no agregado | Agregado unfavorable com casos observed_change | Killed |
| M-D2-07 | Construir T10 do delta bruto | Candidato de dimensão suprimida | Killed |

Sete defeitos focalizados, onze execuções de mutação D.2 (M-D2-01 em cinco cenários).
Mais dez mutações D e seis D.1: **27 testes de mutação aprovados**, nenhum
sobrevivente ou não executado nessa seleção. Namespaces AST/Python descartáveis,
sem alteração permanente. As invariantes legítimas passam antes/depois.

A antiga M2 D.1 de ingestion agora verifica também a razão específica da restrição
focalizada: a ausência independente de atestado de âncoras já impede T10 mesmo se
essa restrição for retirada. Não se fabricou LIMITED para matar o mutante nem se
alega que ele volta a produzir T10 no cenário sem prova. A razão da política
removida é a propriedade detectada nessa mutação anterior.

## 19. Findings F-01–F-06 Preservation

Os mesmos 182 testes D/D.1 foram mantidos e passaram. Casos antigos que exigiam
candidatos agora usam configurações tecnicamente controladas, em vez de depender
de UNVERIFIED/no_experimental_group_change_demonstrated. Ingestion sem prova
continua com deltas, mas não interpreta qualidade de retrieval/contexto sem a
evidência exigida. Isso aplica D-17 no gate, sem alterar corpus ou fabricar provas.

F-01 preserva família focalizada; F-02 mantém INVALID sem T10 métrico; F-03 mantém
todas as entradas no inventário; F-04 mantém domínios/zero/N/A; F-05 mantém sinal -1
de selection_loss e X3; F-06 mantém decisões e proveniência documental. Nenhum
finding foi reaberto para simplificar a nova política.

## 20. Adversarial Matrix

P = teste executado/aprovado; Doc/Audit = verificação documental/estática, sem
confundi-la com teste executado.

| ID | Evidência |
|---|---|
| D2-01 | P: retrieval 1+1, R/C permitidos sob evidência |
| D2-02 | P: index sem geração interpretada |
| D2-03 | P: ingestion descritiva, sem atestado inventado |
| D2-04 | P: generation 1+1 suprimida, núcleo/CLI |
| D2-05 | P: generation 2+3 suprimida, núcleo/CLI |
| D2-06 | P: generation 3+2 suprimida, núcleo/CLI |
| D2-07 | P: generation 3+3 positivo |
| D2-08 | P: prompt 1+1 suprimido |
| D2-09 | P: prompt 3+3 positivo |
| D2-10 | P: end_to_end 1+1 suprimido |
| D2-11 | P: end_to_end 3+3 positivo |
| D2-12 | P: declaração contraditória registrada |
| D2-13 | P: contradição persiste com 3+3 |
| D2-14 | P: groundedness favorável sem improvement |
| D2-15 | P: groundedness desfavorável sem T10 |
| D2-16 | P: answerability favorável sem improvement |
| D2-17 | P: answerability desfavorável sem T10 |
| D2-18 | P: agregado desfavorável fica observed_change |
| D2-19 | P: agregado favorável sem improvement |
| D2-20 | P: valores/deltas/estatísticas descritivos preservados |
| D2-21 | P: incomplete excluída |
| D2-22 | P: aborted excluída e incidente visível |
| D2-23 | P: ID duplicado não aumenta amostra |
| D2-24 | P: INVALID sem candidato métrico |
| D2-25 | P: dirty não VALID |
| D2-26 | P: mutação dirty detectada independentemente |
| D2-27 | P: mutação de repetição detectada nos cinco probes |
| D2-28 | P: mutação de contradição detectada com 3+3 |
| D2-29 | P: piora 3+3 permite candidato pendente, sem severidade |
| D2-30 | P: melhora 3+3 permite improvement não confirmado |
| D2-31 | P: R/C não herdam apenas insuficiência de geração |
| D2-32 | P: incidente em aborted permanece no inventário |
| D2-33 | P: incidente excluído tem escopo/motivos |
| D2-34 | P: marcador textual não exportado em JSON/CSV |
| D2-35 | P + Audit: mesmos nomes públicos |
| D2-36 | P: comparison/1 validado, atributos opcionais, legado compatível |

## 21. Acceptance Criteria

| Critério | Estado/evidência |
|---|---|
| AC-D2-01 | Atendido: política central com decisão estruturada |
| AC-D2-02 | Atendido: declarado e grupos/contradições observados |
| AC-D2-03 | Atendido: counts das runs elegíveis |
| AC-D2-04 | Atendido: contradições por dimensão |
| AC-D2-05 | Atendido: corpus/código/avaliador/população/configuração |
| AC-D2-06 | Atendido: família retrieval/index/ingestion preservada |
| AC-D2-07 | Atendido: mínimo 3+3 sem redução |
| AC-D2-08 | Atendido: generation 1+1 núcleo/CLI |
| AC-D2-09 | Atendido: generation 2+3 núcleo/CLI |
| AC-D2-10 | Atendido: generation 3+2 núcleo/CLI |
| AC-D2-11 | Atendido: prompt/end_to_end 1+1 núcleo/CLI |
| AC-D2-12 | Atendido: contradição impede geração |
| AC-D2-13 | Atendido: 3+3 não esclarece contradição |
| AC-D2-14 | Atendido: direção por caso usa mesma decisão |
| AC-D2-15 | Atendido: agregado usa mesma decisão |
| AC-D2-16 | Atendido: improvements usa mesma decisão |
| AC-D2-17 | Atendido: T10 usa mesma decisão |
| AC-D2-18 | Atendido: reasons e contagens rastreáveis |
| AC-D2-19 | Atendido: deltas brutos preservados |
| AC-D2-20 | Atendido: nove controles puros e nove CLI |
| AC-D2-21 | Atendido: incomplete/aborted núcleo/CLI |
| AC-D2-22 | Atendido: duplicata núcleo/CLI |
| AC-D2-23 | Atendido: mutação só na guarda dirty |
| AC-D2-24 | Atendido: avaliador dirty unverified |
| AC-D2-25 | Atendido: comparabilidade dirty UNVERIFIED |
| AC-D2-26 | Atendido: PHASE_D.md explicita inventário ≠ T10 |
| AC-D2-27 | Atendido: testes D.1 e D.2 de exclusões |
| AC-D2-28 | Atendido: regressão F-01–F-06 e mutações anteriores |
| AC-D2-29 | Atendido: schema comparison/1 e nomes preservados |
| AC-D2-30 | Atendido: hashes dos 534 rastreados preservados |
| AC-D2-31 | Atendido: RAG sem alteração |
| AC-D2-32 | Atendido: nenhuma Fase E |
| AC-D2-33 | Atendido: mutações de repetição/contradição detectadas |
| AC-D2-34 | Atendido: regressão offline e checks; seção 22 |
| AC-D2-35 | Atendido: HEAD/index preservados, sem commit/staging/push |

## 22. Test Results

Comandos efetivamente executados da raiz, no venv existente:

```bash
# Baseline e reproduções antes da correção
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d.py backend/tests/test_evaluation_phase_d1.py -q --disable-warnings
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d2.py -q --disable-warnings
# Específicos completos depois da correção
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d.py backend/tests/test_evaluation_phase_d1.py backend/tests/test_evaluation_phase_d2.py -q --disable-warnings
# Mutações novas e anteriores
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d2.py::test_D2_mutations_detect_specific_bypass backend/tests/test_evaluation_phase_d.py::test_mutations_killed_in_memory backend/tests/test_evaluation_phase_d1.py::test_D1_focused_mutations_killed backend/tests/test_evaluation_phase_d1.py::test_D1_29_X3_direction_mutant_is_killed -q --disable-warnings
# Regressão offline pertinente completa
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_a.py backend/tests/test_evaluation_phase_b.py backend/tests/test_evaluation_phase_c.py backend/tests/test_evaluation_phase_c_hardening.py backend/tests/test_evaluation_phase_c2.py backend/tests/test_evaluation_phase_d.py backend/tests/test_evaluation_phase_d1.py backend/tests/test_evaluation_phase_d2.py -q --disable-warnings
venv/Scripts/python.exe -m ruff check .
venv/Scripts/python.exe -m ruff format --check .
venv/Scripts/python.exe backend/manage.py check --settings=config.settings.test
env DB_HOST=127.0.0.1 DB_PORT=1 DB_NAME=clarus_eval_offline_check DB_USER=offline_check DB_PASSWORD='' venv/Scripts/python.exe backend/manage.py makemigrations --check --dry-run --settings=config.settings.test
git diff --check
```

| Execução | Passed | Failed | Errors | Skipped | Deselected |
|---|---:|---:|---:|---:|---:|
| D/D.1 antes da correção | 182 | 0 | 0 | 0 | 0 |
| Primeiros 38 cenários D.2 antes da correção | 10 | 28 reproduzidas/esperadas | 0 | 0 | 0 |
| D/D.1/D.2 final | 668 | 0 | 0 | 0 | 0 |
| Mutações D/D.1/D.2 | 27 | 0 | 0 | 0 | 0 |
| Offline A/B/C/D/D.1/D.2 | 1137 | 0 | 0 | 0 | 0 |

A regressão offline final levou 82,17 s. Os 486 testes D.2 incluem matriz parametrizada, CLI, controles, evidências,
serialização e mutações. Os 182 anteriores foram preservados, sem remover testes
para obter verde. Falhas de fixtures intermediárias foram corrigidas tornando os
controles interpretativos tecnicamente controlados, sem afrouxar o contrato.

Ruff check: Passed. Ruff format: Passed (420 arquivos). Django check: Passed, zero
issues. Makemigrations check/dry-run: Passed, No changes detected, sem migration
criada. Essa verificação não certifica histórico de um banco real. Git whitespace:
Passed. O comparador puro e seus testes não exigem PostgreSQL disponível.

Not run: suíte global com persistência/serviços/PostgreSQL, baseline real/OpenAI,
LIMITED positivo completo (evidência ausente em run/1) e contradição end_to_end
não representável pelo contrato. Nenhum deles foi mascarado por skip ou descrito
como aprovado. Não houve chamada paga ou alteração de dados institucionais.

## 23. Files Changed

Delta focalizado D.2 sobre D+D.1 locais:

| Arquivo | Justificativa |
|---|---|
| `backend/apps/documents/evaluation/comparison.py` | Política contextual e diagnóstico compartilhado por todos os consumidores |
| `backend/apps/documents/evaluation/comparison_schema.py` | Diagnóstico opcional em METRIC/PAIR, sem versão/estado novo |
| `backend/apps/documents/evaluation/comparison_io.py` | Reaplicar a mesma política e rejeitar serialização incoerente |
| `backend/tests/test_evaluation_phase_d.py` | Controles que precisam interpretar agora demonstram grupo alterado |
| `backend/tests/test_evaluation_phase_d1.py` | Preservar restrições e testar razão de ingestion sem prova fictícia |
| `backend/tests/test_evaluation_phase_d2.py` | Novo: reproduções, matriz, CLI, controles e mutações |
| backend/evaluation/PHASE_D.md | Política D.2 e documentação F-09 |
| backend/evaluation/PHASE_D_REPORT.md | Nota histórica apontando a nova revisão/remediação |
| backend/evaluation/PHASE_D1_REPORT.md | Mesma atualização de contexto, preservando evidências anteriores |
| backend/evaluation/PHASE_D2_REPORT.md | Novo: este relatório |

O management command já alterado por D permanece byte a byte como no início D.2;
integra o delta completo para revisão, sem edição nova nesta rodada.
A matriz CSV foi exportada fora do repositório; não é baseline/run/1 versionado.

## 24. Phase Preservation

534 arquivos rastreados byte a byte iguais ao início D.2. Corpus/dataset 2.0.0,
48 casos/splits 36/12, schema v2, ground truth, digests, D-25, canários e decoy
intactos. Avaliadores B e matemática D-08 intactos. Runner C, run/1, orçamento,
retry, guardas, isolamento, preparação e atomicidade intactos. RAG, modelos,
requirements, migrations, endpoints/UI, BK-019/F07 e serviços sem alterações.

## 25. Public Contract Preservation

`clarus.ai-evaluation.comparison/1` preservado. Estados exatamente:
VALID_CONTROLLED, VALID_END_TO_END, LIMITED, INVALID, UNVERIFIED. Direções e
interpretações usam os nomes anteriores, sem nova categoria pública.

O único diagnóstico adicional é interpretation_eligibility opcional nos objetos
METRIC/PAIR: enumera razões e contagens existentes para tornar a supressão auditável.
Nenhum campo antigo foi removido/renomeado. O schema aceita o formato anterior;
o writer não concede interpretação indevida só porque a metadata foi omitida ou
adulterada. Testes de serialização injetam bypass em caso/agregado/T10/improvement/
observed e tentam falsear/remover o diagnóstico; todos são recusados.

## 26. Remaining Limitations

Run/1 não prova revalidação individual de âncoras para LIMITED nem equivalência
versionada de avaliadores entre commits. UNVERIFIED é preservado onde faltam essas
evidências. Os casos LIMITED da política são apenas controles de fronteira.
Corpus sintético, revisão do ground truth, adjudicação semântica, calibração,
amostras pequenas e cinco holdouts com evidências compartilhadas permanecem
limitações. Faixas min/max não são significância estatística. Não há regressão
semântica confirmada ou severidade material automática. Nova revisão independente
continua pendente.

## 27. Product Decisions

Nenhuma decisão nova: D-15/17/18/19 e PD-00–08/11–14 permanecem vigentes. D.2 aplica
as restrições já aprovadas antes da construção da interpretação. Não reduz 3+3,
não impõe 3+3 a retrieval/contexto por mera falta de geração e não inventa prova
ou política para combinações não representáveis. PD-09/10, registry, aprovações,
publicação, judge e demais itens da Fase E continuam adiados.

## 28. Git Final State

Branch e HEAD conforme seção 2. Um arquivo rastreado modificado desde D
(management command, inalterado em D.2) e dez untracked, onze arquivos no delta
acumulado D+D.1+D.2. Staging vazio. `git diff --stat` normal mostra só o command,
68 inserções/1 remoção; não inclui os untracked. A seção 23 identifica o delta
D.2 sobre o snapshot inicial. Status/name-status/cached/check/diff e os arquivos
untracked foram inspecionados. Nenhum add/commit/push/merge/rebase/amend/reset/clean,
branch switch, PR ou descarte de trabalho anterior.

## 29. Final Status

`BK-020 PHASE D.2 REMEDIATION COMPLETE — READY FOR INDEPENDENT REVIEW`

F-07/F-08/F-09 tratados e verificados, sem substituir o próximo parecer independente.
