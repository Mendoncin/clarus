# BK-020 — Fase D.1: remediação F-01 a F-06

> Atualização de contexto D.2: a segunda revisão confirmou os findings F-01–F-06
> resolvidos, mas concluiu **CHANGES REQUIRED — F-07 HIGH** e apontou F-08/F-09.
> Este documento preserva a evidência histórica. A remediação atual e a nova
> revisão pendente são registradas em [PHASE_D2_REPORT.md](PHASE_D2_REPORT.md).


## 1. Executive Summary

F-01 a F-06 tratados no comparador da Fase D, sem reestruturação da arquitetura.
Foram reproduzidos os defeitos P6b/P1/P13b antes da correção e executadas as mesmas
invariantes depois. O sinal de selection_loss já era correto; a cobertura foi
fortalecida para detectar X3. Resultado final: **182 testes D/D.1 e 651 testes
offline A/B/C/D/D.1 aprovados**, sem failed/errors/skips/deselections nessas
execuções. Seis mutações D.1 e dez anteriores foram detectadas em memória.

A revisão original concluiu **CHANGES REQUIRED**. Este relatório registra trabalho
de implementação e verificação, não um novo parecer independente. A nova revisão
do Claude Code permanece pendente. Não se atribuiu aprovação de qualidade,
severidade material ou aprovação humana a baseline/candidate.

## 2. Git Baseline

Branch inicial: `feat/bk-020-ai-evaluation`.
HEAD confirmado: `39fc8ea76ea7a6a272a3ba3e205e8baf88b0048f`.

Estado antes de editar D.1: management command modificado, seis arquivos untracked
originais de D, sem staging. Foram executados status, branch, log -8, diff stat,
name-status, cached e inventário untracked. A working tree não foi substituída
pelo HEAD. Foram preservados os sete arquivos da implementação original.

Um snapshot externo à working tree conservou os sete arquivos locais e hashes
SHA-256 dos 534 arquivos rastreados para comparar o delta D.1 e demonstrar
preservação, sem staging. Nenhum AGENTS.md aplicável foi encontrado. O relatório
integral da revisão específica não foi localizado no repositório/docs/`.claude`;
usaram-se os findings e reproduções fornecidos no briefing, sem alegar acesso ao
documento ausente. O mesmo limite vale para as pré-análises integrais.

## 3. Findings Matrix

| Finding | Gravidade da revisão | Tratamento D.1 | Evidência |
|---|---|---|---|
| F-01 | HIGH | Corrigido | Gate único para retrieval/index/ingestion; P6b; M1/M2 |
| F-02 | MEDIUM | Corrigido | INVALID impede criação de candidatos métricos e melhorias interpretadas; P1; M3 |
| F-03 | MEDIUM | Corrigido | Inventário global e escopo separado; P13b; M4 |
| F-04 | LOW | Corrigido | Domínios/tipos/contagens D-08 no leitor; M5; CLI |
| F-05 | LOW | Cobertura corrigida; sinal de produção preservado | 1→3/3→1/igualdade; X3/M6 |
| F-06 | INFO | Documentação consolidada | Proveniência da conversa, decisões aprovadas, PD-09/10 adiadas, revisão pendente |

“Corrigido” é o estado técnico desta implementação, sujeito à revisão independente.

## 4. F-01 — Root Cause

`compare_runs` tinha duas expressões locais `change_type != "retrieval"`, uma
para casos e outra para o resumo. Index/ingestion passavam por elas como se
admitissem interpretar geração, apesar da política legítima de uma repetição por
lado. Isso gerava direção favorável/desfavorável e candidatos para sinais de
canários/answerability. Violava os limites de D-18/PD-01. O problema não estava na
matemática dos avaliadores nem no contador de repetições.

## 5. F-01 — Remediation

`FOCUSED_CHANGE_TYPES = {retrieval, index, ingestion}` e a função pura
`metric_interpretation_allowed` centralizam a regra. Nos três tipos, somente
retrieval/contexto admitem direção interpretável conforme as demais condições;
groundedness/answerability e as demais dimensões permanecem
`noncausal_observation_only`, com deltas preservados, direção `observed_change`
para diferenças não nulas e sem candidatos métricos/melhorias interpretadas.
A mesma regra governa casos, resumos e o ponto de criação de candidatos.

Não se alterou a política: prompt/generation/end_to_end exigem 3+3; contradições
também exigem 3+3 e continuam inconclusivas mesmo com seis runs. Retries não são
runs. Não se trata amostra suficiente como prova de causalidade ou qualidade.

## 6. P6b

Payload sintético reproduzível em `paired`, `valid_run`, `generation_signals` do
novo teste: IDs baseline/candidate, caso RAG-0001 com mesmo case_digest, código
limpo com mesmo commit, mesmos hashes-fonte; index altera chunker_digest. Uma run
complete por lado. Um canary literal e undue_refusal passam de false para true;
o sentido inverso também é testado. Nada desse payload vem de conteúdo real.

| Probe | Antes da correção | Depois |
|---|---|---|
| Index 1+1 | VALID_CONTROLLED; candidatos groundedness e answerability | Mesma comparabilidade; nenhum candidato de geração, delta de answerability +1 preservado |
| Ingestion 1+1 | UNVERIFIED; ainda emitia os dois candidatos | UNVERIFIED conservado, sem candidatos de geração, delta +1 preservado |

Para ingestion, a alteração sintética do processed_text permanece sem atestado
de âncoras, conforme a lacuna real de run/1; não se fabricou LIMITED para tornar
o teste afirmativo. O caso index demonstra o defeito/correção com comparabilidade
técnica suficiente. As direções reversas e deltas de retrieval/contexto continuam
exercitados. Os asserts verificam candidatos e melhorias, além do status geral.

## 7. F-02 — INVALID

O mesmo gate central retorna false sob INVALID para **todas** as dimensões
métricas. Candidatos não chegam a ser construídos; não são removidos somente na
serialização. Diferenças numéricas continuam em metrics/observed_changes com
interpretação não causal. `improvements` não recebe entradas interpretadas.

Incidentes de isolamento permanecem no inventário, inclusive sob INVALID.
Incidente novo dentro da população pode continuar como candidato de isolamento,
com revisão humana e severity=null; não é candidato métrico. Erros operacionais
continuam nos outcomes por caso e no atributo sanitizado opcional
`runs.*.received[].operation_outcome` para preflight/exclusões.

## 8. P1

Payload: mesmas identidades de caso e código, mas sha256 do documento synthetic
mudado em corpus.documents e index.files. Selection loss baseline=1/candidate=3;
também se testam hit melhor/pior e várias métricas simultaneamente.

Antes: INVALID e candidato métrico selection_loss.
Depois: INVALID, nenhum candidato métrico ou melhoria interpretada; delta +2
permanece com direction=observed_change. Conclusão inconclusiva, sem aprovação.
Testes adicionais preservam incidentes em runs incluídas/excluídas, infra_timeout,
revisão humana e severity=null. M3 demonstra sensibilidade ao retirar somente a
restrição INVALID.

## 9. F-03 — Incident Inventory

`isolation_incidents` percorre todas as runs recebidas/validadas, casos, attempts
e preflight, sem descartar split/status. Somente depois `compare_runs` relaciona
os registros ao inventário **final** de elegibilidade e ao pareamento efetivo.

Cada incidente fornece run_id, side, run_status, code/evidência sanitizada e:

- `declared_split`: dev, holdout, all ou null se não informado.
- `in_selected_population`: run elegível e caso pertencente aos pares selecionados.
- `exclusion_reasons`: motivos de status/split/duplicação/pareamento aplicáveis.

Nenhuma run excluída entra em médias, denominadores ou repetições. Incidentes fora
da população são visíveis e exigem revisão, mas não viram candidatos de regressão
da população pareada. Incidentes da baseline fora da população não suprimem a
detecção dentro da população. Não foi acrescentado resumo de contagens que some
populações diferentes. A lista permite distinguir registros dentro e fora do
escopo; deduplicação impede duplicar o mesmo registro por caso/attempt/arquivo.

## 10. P13b

Payload sintético: run aborted-all, status aborted, selection.split=all,
incidente cross_tenant registrado no caso e no attempt (duplicação intencional
para testar o inventário). Comparação com split dev, sem conteúdo real.

Antes: `excluded=[{run_id:aborted-all, reason:status_aborted}]` e zero incidentes.
Depois: mesma exclusão métrica, um incidente, declared_split=all,
in_selected_population=false, exclusion_reasons contém
split_membership_unverified e status_aborted. Nenhum texto de referência/evidência
bruto é copiado. Nenhum candidato pareado é atribuído à run excluída.

Também foram executados complete incluída/excluída, incomplete, aborted,
holdout/all, ambos os lados, múltiplos códigos, ausência de incidentes,
preflight sem split e incidente em caso de digest divergente.

## 11. F-04 — Metric Domains

Validação em `validate_metric_domain` da Fase D, sem editar Fase B ou run/1.

| Campo/condição | Regra quando computed |
|---|---|
| Hit@5 / Full-coverage@ctx | bool genuíno; rejeita strings e inteiros 0/1 |
| Required-coverage@ctx / MRR@20 | int/float finito em [0,1], sem bool |
| Doc-precision / precision_on_judged_documents / judgment_coverage | Mesma regra de fração |
| Selection loss | int genuíno não negativo, sem bool/float/string |
| Numerador/denominador D-08 presentes | Inteiros não negativos; numerador ≤ denominador |
| Computed com denominador zero | Recusado para frações/booleanos |
| Selection loss com denominador zero | 0 perdido/0 elegível é contagem válida |
| Contagem de selection loss | Numerador fornecido corresponde ao valor; valor não supera elegíveis |
| N/A/inconclusivo | Nenhum valor numérico artificial; estados preservados |

Rejeita coverage=7.0, MRR=5.0, loss=-3, loss=2.5, bool numérico, contagem/string,
NaN/Infinity, computed sem valor e contagens incoerentes. Não há clamp, correção,
reclassificação silenciosa ou fórmula nova. `ComparisonError` identifica o caminho
estático da métrica; o leitor/CLI preserva esse diagnóstico controlado. CLI falha
antes de criar output e preserva inputs.

As fixtures antigas usavam valores numéricos compartilhados para métricas de
tipos diferentes. Foram ajustadas para bool e contagens verdadeiras, com
numeradores/denominadores inteiros. As faixas fracionárias continuam testadas em
MRR. Nenhuma asserção de domínio foi enfraquecida para manter fixtures inválidas.
A integração anterior com JSON realmente serializado pelo runner C continuou
passando. Zero válido, N/A e inconclusivo permanecem distintos.

## 12. F-05 — Selection Loss

O valor -1 da direção em METRICS permaneceu intacto. A correção é de cobertura:
1→3=unfavorable; 3→1=favorable; 2→2=unchanged, tanto por caso quanto por resumo.
Asserts verificam candidato somente no aumento, sem severidade/confirmação.
Melhora/piora de Hit em sentido contrário não compensa selection loss.
N/A/inconclusivo ficam sem delta; sob INVALID o delta é somente descritivo.

X3/M6 altera exclusivamente o sinal para +1 em namespace descartável. Fixture:
VALID_CONTROLLED, 1+1 elegível, mesmos caso/digest, retrieval com configuração
alterada, loss 1→3 e contagens válidas. O código legítimo retorna unfavorable;
o mutante retorna favorable. O assert específico de direção falha, sem depender
de erro de schema/repetição/população. O módulo legítimo continua com sinal -1.
O código mutante não foi escrito na working tree.

## 13. F-06 — Documentation

PHASE_D.md registra D-15/17/18/19 e PD-00–08/11–14 como decisões aprovadas no
histórico da conversa do projeto, consolidando o registro técnico e as condições
ratificadas. PD-09/10 explicitamente não aprovadas para D e reservadas à Fase E.

Não há documento original de aprovação versionado localizado, assinatura externa,
ata, link de aprovação, cadastro de responsáveis ou baseline revisada inventados.
O relatório anterior recebeu nota histórica de CHANGES REQUIRED e referência à
D.1; os números anteriores continuam registrados como evidência anterior, sem
conversão retrospectiva em aprovação. Nova revisão independente ainda pendente.

## 14. Adversarial Matrix

P = teste executado e aprovado; Doc = inspeção documental efetivamente realizada;
Audit = verificação de preservação. Nenhum cenário foi mascarado por skip.

| ID | Resultado e evidência |
|---|---|
| D1-01 | P: retrieval 1+1, geração descritiva, retrieval interpretável |
| D1-02 | P: index 1+1, P6b, sem candidatos de geração |
| D1-03 | P: ingestion 1+1, sem candidatos de geração |
| D1-04 | P: generation/prompt/end_to_end 1+1 insuficientes |
| D1-05 | P: mesmos tipos 2+3 insuficientes |
| D1-06 | P: 3+3 preservado, sem aprovação automática |
| D1-07 | P: contradição exige 3+3 e mantém inconclusividade |
| D1-08 | P: sinais groundedness em index somente descritivos |
| D1-09 | P: answerability nos dois sentidos em ingestion descritiva |
| D1-10 | P: P1, hashes-fonte distintos mantêm INVALID |
| D1-11 | P: piora INVALID sem candidato métrico |
| D1-12 | P: melhora INVALID sem improvement interpretado |
| D1-13 | P: isolamento/erro operacional permanecem sob INVALID |
| D1-14 | P: P13b aborted/all fora do escopo, visível |
| D1-15 | P: incomplete excluída mantém incidente |
| D1-16 | P: holdout excluído mantém split e motivos |
| D1-17 | P: complete incluída associa incidente à população |
| D1-18 | P: sem incidentes sem registros; múltiplos códigos deduplicados |
| D1-19 | P: coverage=7.0 recusada |
| D1-20 | P: MRR=5.0 recusado |
| D1-21 | P: selection loss=-3 recusado |
| D1-22 | P: booleanos numéricos/string inválidos recusados |
| D1-23 | P: limites e zeros válidos aceitos, incluindo loss 0/0 elegível |
| D1-24 | P: N/A/inconclusivo sem zero artificial |
| D1-25 | P: NaN/Infinity recusados |
| D1-26 | P: loss crescente unfavorable |
| D1-27 | P: loss decrescente favorable |
| D1-28 | P: loss igual unchanged |
| D1-29 | P: X3 produz direção errada e é detectado |
| D1-30 | P: Hit e loss em sentidos contrários sem compensação |
| D1-31 | Doc: D-15/17/18/19 e PDs aprovadas documentadas |
| D1-32 | Doc: PD-09/10 não aprovadas para D e adiadas |
| D1-33 | P: incidentes/sinais não reproduzem marcadores textuais; D-34/M10 anteriores |
| D1-34 | Audit + P: hashes preservados, contrato real C e regressão offline |

## 15. Mutation Tests

Execução focalizada isolada, sem editar permanentemente arquivos ou enfraquecer
outras guardas. Os asserts legítimos passam antes/depois de cada namespace mutante.

| Mutação D.1 | Alteração isolada | Propriedade que falhou | Resultado |
|---|---|---|---|
| M1 | Retirar index da família focalizada | Candidato de geração indevido em P6b | Killed |
| M2 | Retirar ingestion da família focalizada | Candidato de geração indevido em P6b | Killed |
| M3 | Omitir a condição INVALID do gate | Candidato selection_loss em P1 | Killed |
| M4 | Inventariar somente b/c elegíveis | Incidente P13b deixa de existir | Killed |
| M5 | Omitir chamada da validação de domínio | Coverage 7.0 aceita | Killed |
| M6 / X3 | Selection loss passa a sinal +1 | Favorable em 1→3, esperado unfavorable | Killed |

As dez mutações originais da Fase D também foram reexecutadas e detectadas.
Resultado agregado: **16 testes de mutação aprovados**, zero failed/errors/skips.
Nenhuma mutação focalizada ficou sem execução. O harness executa exclusivamente
fonte local controlada em memória, nunca código proveniente dos inputs JSON.

## 16. Acceptance Criteria

| Critério | Evidência/estado |
|---|---|
| AC-D1-01 | Atendido: família focalizada de três tipos |
| AC-D1-02 | Atendido: 1+1 só interpreta retrieval/contexto |
| AC-D1-03 | Atendido: groundedness/answerability descritivas |
| AC-D1-04 | Atendido: asserts de ausência de candidatos/melhorias de geração |
| AC-D1-05 | Atendido: política 3+3 preservada |
| AC-D1-06 | Atendido: P6b antes/depois e M1/M2 |
| AC-D1-07 | Atendido: gate autoritativo INVALID |
| AC-D1-08 | Atendido: métricas/observed_changes descritivas |
| AC-D1-09 | Atendido: isolamento, outcomes e preflight visíveis |
| AC-D1-10 | Atendido: P1 antes/depois e M3 |
| AC-D1-11 | Atendido: coleta global de todas as entradas validadas |
| AC-D1-12 | Atendido: repetições e população não incluem excluídas |
| AC-D1-13 | Atendido: split, booleano de escopo, motivos |
| AC-D1-14 | Atendido: P13b antes/depois e M4 |
| AC-D1-15 | Atendido: frações/MRR finitos em [0,1] |
| AC-D1-16 | Atendido: bool genuíno, sem 0/1 numérico |
| AC-D1-17 | Atendido: loss int não negativo, sem bool |
| AC-D1-18 | Atendido: zero/N/A/inconclusivo distintos |
| AC-D1-19 | Atendido: 1→3 unfavorable |
| AC-D1-20 | Atendido: 3→1 favorable |
| AC-D1-21 | Atendido: 2→2 unchanged |
| AC-D1-22 | Atendido: X3 detectado especificamente pela direção |
| AC-D1-23 | Atendido: dimensões contrárias sem compensação |
| AC-D1-24 | Atendido: PHASE_D.md consolidado |
| AC-D1-25 | Atendido: PD-09/10 adiadas e não implementadas |
| AC-D1-26 | Atendido: proveniência da conversa, sem assinatura inventada |
| AC-D1-27 | Atendido: comparison/1 e nomes públicos preservados; metadados opcionais justificados |
| AC-D1-28 | Atendido: hashes dos arquivos A/B/C/run/1 preservados |
| AC-D1-29 | Atendido: RAG sem alteração |
| AC-D1-30 | Atendido: 182 específicos, 651 offline, 16 mutações |
| AC-D1-31 | Atendido: nenhuma Fase E antecipada |
| AC-D1-32 | Atendido: HEAD/index preservados, sem add/commit/push |

## 17. Tests

Comandos efetivamente executados da raiz, usando o venv existente:

```bash
# Baseline anterior às correções
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d.py -q --disable-warnings
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d1.py -q --disable-warnings
# Pós-correção, suíte específica completa
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d.py backend/tests/test_evaluation_phase_d1.py -q --disable-warnings
# Todas as mutações focalizadas + originais
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d1.py::test_D1_focused_mutations_killed backend/tests/test_evaluation_phase_d1.py::test_D1_29_X3_direction_mutant_is_killed backend/tests/test_evaluation_phase_d.py::test_mutations_killed_in_memory -q --disable-warnings
# Regressão offline completa pertinente
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_a.py backend/tests/test_evaluation_phase_b.py backend/tests/test_evaluation_phase_c.py backend/tests/test_evaluation_phase_c_hardening.py backend/tests/test_evaluation_phase_c2.py backend/tests/test_evaluation_phase_d.py backend/tests/test_evaluation_phase_d1.py -q --disable-warnings
venv/Scripts/python.exe -m ruff check .
venv/Scripts/python.exe -m ruff format --check .
venv/Scripts/python.exe backend/manage.py check --settings=config.settings.test
git diff --check
```

| Rodada | Passed | Failed | Errors | Skipped | Deselected |
|---|---:|---:|---:|---:|---:|
| Original D antes das correções | 91 | 0 | 0 | 0 | 0 |
| Primeiros 61 cenários D.1, antes das correções | 31 | 30 esperadas/reproduzidas | 0 | 0 | 0 |
| D/D.1 final (91 originais + 91 novos) | 182 | 0 | 0 | 0 | 0 |
| Mutações D.1 + D | 16 | 0 | 0 | 0 | 0 |
| Offline A/B/C/D/D.1 final | 651 | 0 | 0 | 0 | 0 |

A execução offline final levou 61,19 s. Os totais aumentaram porque foram
acrescentados 91 testes D.1; os 91 testes D anteriores não foram removidos.
Comparação histórica: 560 offline anteriores + 91 novos = 651 atuais.
As falhas da primeira reprodução não são ocultadas como skips nem apresentadas
como falhas finais remanescentes. Os probes também foram executados diretamente
antes/depois, com os resultados numéricos descritos nas seções 6/8/10.

Ruff check global: Passed. Ruff format global: Passed (418 arquivos).
Django check: Passed, zero issues. Diff whitespace: Passed.
Um import não utilizado no novo harness foi removido antes da validação final.

Not run nesta remediação: suíte global com persistência/PostgreSQL/serviços,
execuções pagas ou baseline real. `makemigrations --check --dry-run` não foi
necessário: nenhum modelo/migration mudou; não se provisionou ou consultou um
banco real para executar o comparador. As verificações não equivalem à execução
de toda a aplicação nem à comprovação de qualidade real do RAG.

## 18. Regression Assessment

Os 469 testes offline pertinentes de A/B/C, os 91 anteriores de D e os 91 novos
D.1 passaram juntos. Incluem validação/CLI anteriores, guardas e retries mockados,
atômica/privacidade/schema e JSON serializado pelo runner real com adapters
sintéticos. Não houve chamada OpenAI, baseline real ou alteração de dados
institucionais. Comparabilidade, case_digest, populações, dirty, holdout e
compatibilidade do avaliador continuam cobertos pelas regressões anteriores.

A auditoria dos caminhos afirmativos confirmou: INVALID não cria candidatos
métricos; não há severidade/qualidade automática; sinais literais não adjudicam
semântica; index/ingestion não interpretam geração; não há compensação de métricas,
N/A como zero ou agregação de valores impossíveis. Repetições suficientes não
removem contradições nem equivalem a causalidade. Incidentes fora da população
continuam visíveis sem contaminar métricas ou candidatos pareados.

## 19. Files Changed

Delta D.1 sobre os arquivos locais existentes (não sobre HEAD):

| Arquivo | Justificativa |
|---|---|
| `backend/apps/documents/evaluation/comparison.py` | F-01/02/03/04: gate, domínio e inventário/escopo |
| `backend/apps/documents/evaluation/comparison_io.py` | F-04: propagar diagnóstico seguro do domínio |
| `backend/apps/documents/evaluation/comparison_schema.py` | F-03/02: atributos opcionais de escopo e erro operacional |
| `backend/tests/test_evaluation_phase_d.py` | Fixtures D-08 válidas; usar MRR em faixas; expectativa de incidente fora do escopo; mesmos 91 testes |
| `backend/tests/test_evaluation_phase_d1.py` | Novo: reproduções, matriz/invariantes, domínios, CLI e seis mutações |
| `backend/evaluation/PHASE_D.md` | F-06 e regras corrigidas D.1 |
| `backend/evaluation/PHASE_D_REPORT.md` | Preservar histórico e distinguir revisão CHANGES REQUIRED/D.1 |
| `backend/evaluation/PHASE_D1_REPORT.md` | Novo: este relatório de 24 seções |

`backend/apps/documents/management/commands/evaluate_rag.py` já estava alterado
pela Fase D e foi preservado sem mudança D.1. Ele faz parte do delta total de D
para a revisão, mas não da correção focalizada.

## 20. Phase Preservation

Todos os 534 arquivos rastreados permaneceram byte a byte iguais ao início D.1,
inclusive o management command já modificado. Corpus, dataset 2.0.0, 48 casos,
splits, ground truth, schema v2, canários e digests não mudaram. Avaliadores B e
matemática D-08 não mudaram. Runner/reporting/corpus/budget/retry/guardas e o
contrato run/1 não mudaram. RAG, modelos, requirements, migrations, endpoints,
serviços, UI, BK-019/F07 e demais módulos rastreados permaneceram intactos.

## 21. Comparison Contract Preservation

Schema permanece `clarus.ai-evaluation.comparison/1`. Estados públicos exatamente:
VALID_CONTROLLED, VALID_END_TO_END, LIMITED, INVALID, UNVERIFIED. Não se resolveu
nomenclatura em deliberação separada. Nenhum campo existente foi removido ou
renomeado e nenhuma migração de schemas foi criada.

A necessidade de F-03 exige representar escopo/split/exclusão nos incidentes;
esses atributos e operation_outcome são adições **opcionais** no JSON Schema.
Artefatos anteriores sem eles continuam válidos no validador D.1, como demonstrado
por teste. O produtor D.1 os fornece. Isso não afirma que um consumidor antigo com
schema fechado aceite novos atributos sem atualização. Envelope, digest, estados,
revisão/severity nulos e escrita atômica permanecem.

## 22. Remaining Limitations

Persistem lacunas documentadas de run/1: ausência de prova individual de revalidação
de âncoras para LIMITED e de identidade do avaliador que una commits distintos.
Processed text diferente sem prova permanece UNVERIFIED. Split all não define
membresia por caso, continuando excluído das métricas, mas não do inventário.

Corpus sintético, ground truth com revisão independente pendente, ausência de
calibração/adjudicação, amostras pequenas e cinco holdouts com evidências
compartilhadas permanecem limitações metodológicas. Nenhuma faixa min/max é
significância estatística. Severidade material continua humana. PD-09/10 e Fase E
permanecem adiadas. Não se introduziu nova decisão de produto.

## 23. Git Final State

Branch `feat/bk-020-ai-evaluation`; HEAD preservado
`39fc8ea76ea7a6a272a3ba3e205e8baf88b0048f`; index vazio. Delta completo de D:
um arquivo rastreado modificado (management command preexistente), oito arquivos
untracked (seis anteriores + teste D.1 + este relatório), nove arquivos ao todo.

`git diff --stat` normal mostra somente o command: 68 inserções/1 remoção; não
inclui os arquivos novos. O inventário da seção 19 identifica o delta focalizado.
Foram inspecionados status/diff/name-status/cached/check e os novos arquivos.
Nenhum git add, commit, push, merge, rebase, amend, reset, clean, branch switch ou PR.
Nenhuma alteração preexistente descartada ou substituída pelo HEAD.

## 24. Final Status

`BK-020 PHASE D.1 REMEDIATION COMPLETE — READY FOR INDEPENDENT REVIEW`

F-01 a F-06 tratados e verificados, prontos para revisão independente focalizada.
Esse status não substitui o parecer do revisor nem aprova qualidade/baselines.
