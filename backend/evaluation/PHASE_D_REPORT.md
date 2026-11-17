# BK-020 — Relatório de implementação da Fase D (T09/T10)

> Atualização de contexto D.2: a segunda revisão confirmou os findings F-01–F-06
> resolvidos, mas concluiu **CHANGES REQUIRED — F-07 HIGH** e apontou F-08/F-09.
> Este documento preserva a evidência histórica. A remediação atual e a nova
> revisão pendente são registradas em [PHASE_D2_REPORT.md](PHASE_D2_REPORT.md).


> Registro histórico da implementação original. A revisão independente posterior
> concluiu **CHANGES REQUIRED**, com F-01 (HIGH), F-02/F-03 (MEDIUM), F-04/F-05 (LOW)
> e F-06 (INFO). Os 91 testes específicos e 560 offline registrados abaixo não
> eliminaram esses findings nem constituem aprovação da Fase D.
>
> A remediação D.1 é descrita em [PHASE_D1_REPORT.md](PHASE_D1_REPORT.md). A nova
> revisão independente continua pendente; este registro preserva o estado e as
> evidências originais, sem apresentá-los retrospectivamente como aprovação.

## 1. Executive Summary

Comparador offline puro, CLI `evaluate_rag compare`, contrato fechado
`clarus.ai-evaluation.comparison/1`, candidatos no próprio artefato, testes e
PHASE_D.md implementados. Não há decisão automática de qualidade, severidade,
aprovação de baseline ou funcionalidade da Fase E. Runs reais cujo contrato não
comprova comparabilidade produzem resultados conservadores e descritivos.

## 2. Git Baseline

Branch inicial: `feat/bk-020-ai-evaluation`.
HEAD: `39fc8ea76ea7a6a272a3ba3e205e8baf88b0048f`.
Working tree inicial limpa; index vazio. Foram executados status, branch, log -8,
diff stat/name-status e diff cached antes das alterações. Os oito commits
inspecionados terminavam em `77b5b05`; não se presumiu HEAD nem limpeza.
Não havia alterações preexistentes a descartar. Nenhum AGENTS.md aplicável foi
encontrado no repositório ou ancestrais inspecionados.

## 3. Pre-analysis Reconciliation

Relatório integral específico da Fase D e Artefato F integral não encontrados.
Buscas no inventário de arquivos, docs, backend/evaluation e `.claude`; referências
históricas a Fase D em PHASE_B.md/PHASE_C_HARDENING_REPORT.md não contêm a
pré-análise. Limitação registrada, sem afirmar leitura de fonte indisponível.
Aplicadas D-15/17/18/19 e PDs ratificadas do briefing, com precedência sobre
recomendações históricas. Matriz, grupos, evidências, repetições, overclaim e
schema foram reconciliados com runner/corpus/evaluators/reporting efetivos.

## 4. Architecture

`comparison.py`: validação dos campos consumidos e núcleo puro, sem Django,
DB, providers, corpus local ou runner. `comparison_schema.py`: contrato JSON
Schema e validação estrutural pura. `comparison_io.py`: leitor limitado,
envelope UTC e writer exclusivo atômico. Management command somente orquestra.
Não há efeitos colaterais no núcleo nem mutação dos relatórios recebidos.

## 5. D-15/D-17/D-18/D-19

| Decisão | Evidência implementada |
|---|---|
| D-15 | Artefatos ad hoc fora do repositório; sem aprovação/publicação de baseline |
| D-17 | Mapa fonte por documento, texto processado, casos, índice/config/modelos/código e estado separados |
| D-18 | Complete, IDs únicos, 3+3 em geração/prompt/end-to-end e contradições; retries excluídos da contagem |
| D-19 | Cinco categorias documentadas; severity/reviewer nulos, revisão humana pendente |

## 6. PD Decisions

| PD | Estado e implementação |
|---|---|
| 00 | Implementada: decisões e condições de revisão em PHASE_D.md |
| 01 | Implementada: declaração, confronto, contradições, 3+3 e bloqueio persistente |
| 02 | Implementada: recebidas, elegíveis, excluídas, motivos e IDs |
| 03 | Implementada: divergência populacional impede conclusão global |
| 04 | Implementada: pareamento case_id+case_digest; índice pode variar |
| 05 | Implementada conservadoramente: sem atestado real, nunca LIMITED |
| 06 | Implementada: individuais/média/min/max/quantidade/delta, sem teste estatístico |
| 07 | Implementada: dimensões independentes, sem compensação |
| 08 | Implementada: candidatos pendentes, sem severidade ou revisor inventado |
| 09 | Não implementada; expressamente reservada à Fase E |
| 10 | Não implementada; expressamente reservada à Fase E |
| 11 | Implementada: registro exclusivamente no JSON de comparação |
| 12 | Implementada: comparison/1 fechado e digest determinístico |
| 13 | Implementada: dev padrão, holdout explícito/finalidade/aviso |
| 14 | Implementada: dirty bloqueia; commits distintos não provam equivalência |

## 7. Comparison Schema

Envelope: report_schema, analysis_digest, comparison_id, created_at UTC, analysis.
Analysis: runs e exclusões, declaração, split/finalidade, repetições,
comparabilidade/evidências/contradições, populações, métricas/casos/repetições,
mudanças, melhorias descritivas, candidatos, isolamento, revisão, conclusão e
limitações. `comparison_schema.SCHEMA` é JSON Schema draft 2020-12 exportável.
Objetos fechados, estatísticas numéricas finitas e invariantes de revisão são
validados antes da escrita; o digest canônico também é conferido.
Timestamp fica fora da identidade analítica. Não depende de ordenação de arquivos
ou chaves. Não há campo de aprovação preenchido: quality_approval é sempre null.

## 8. CLI

`python backend/manage.py evaluate_rag compare --baseline B.json --candidate C.json
--change-type retrieval --output /private/comparison.json`.
As flags baseline/candidate podem se repetir. Tipos: ingestion/index/retrieval/
prompt/generation/end_to_end. Dev padrão; holdout exige purpose audit,
release_review ou research. `--report` é alias de destino, mutuamente exclusivo
com --output. Compare recusa split all; opções das operações A/C permanecem.
Erros de leitura/tipos/schema/escrita retornam não zero; comparação inconclusiva
bem formada retorna zero. Não importa execute nem exige max-tokens/DB.

## 9. Technical Comparability

VALID_CONTROLLED exige exatamente um grupo demonstravelmente alterado.
VALID_END_TO_END admite múltiplos grupos, sem causalidade isolada. INVALID é usado
para fonte confirmadamente divergente. UNVERIFIED explicita lacunas/contradições.
LIMITED é reservado à condição PD-05, nunca catch-all. Sem alteração demonstrada,
registra no_experimental_group_change_demonstrated e conserva deltas idênticos.
Conclusão separada: inconclusive ou descriptive_only, nunca aprovação de qualidade.

## 10. Source Hashes

`corpus.documents[].document_key -> sha256`; o mapa é comparado em todas as runs
elegíveis. Digest global diferente não invalida automaticamente. Hash ausente
impede verificar identidade. Inconsistência explícita entre corpus.documents e
index.files é recusada. Testes D-02/D-03 e mutação M1 exercitam a distinção.
Nenhum hash é buscado ou fabricado a partir de arquivos implícitos.

## 11. Anchor Revalidation

Run/1 registra hashes processados e validation.anchors_verified, mas não atestado
individual com identidade estável, documento, texto processado vinculado e
resultado de validação da âncora em cada lado. Counts, spans aparentes e complete
não comprovam revalidação. Mudança processada com fontes idênticas permanece
UNVERIFIED; campos extras inventados são ignorados como prova. O caminho positivo
LIMITED não é exercitável pelo contrato atual; D-04 testa precisamente a recusa
de uma falsa prova. Essa é limitação documental/contratual, não um teste positivo
LIMITED aprovado. Run/1 não foi alterado.

## 12. Evaluator Compatibility

Mesmo commit limpo, mesmo schema e configurações efetivamente inspecionadas são
a evidência de identidade de código disponível. Commits diferentes não causam
INVALID por si só: sem versão/digest do avaliador no run/1, produzem UNVERIFIED e
deltas descritivos. D-31 testa que metadados evaluator.compatible inventados não
fabricam essa ponte. Um cenário positivo com commits distintos e prova suficiente
não pode ser executado sobre o contrato atual; não foi declarado aprovado.
Não se presume equivalência por igualdade de chaves JSON.

## 13. Case Pairing

Par case_id+case_digest, seleção explícita e split coincidente. Registra população
de cada lado, interseção, exclusivos, digests divergentes e não avaliados.
Populações/datasets diferentes impedem conclusão global. Para cada métrica,
interseção elegível em todas as repetições: exclui falhas, N/A, inconclusivos,
revisão pendente, incidentes e métricas ausentes, com motivos. Não há padding zero.
Doc-precision com denominadores diferentes é excluída da comparação da dimensão.

## 14. Repetitions

Recebidas/elegíveis/excluídas/efetivas e IDs são separados. Incomplete, aborted,
dry_run, prepare-corpus e split não verificável não contam. Conteúdo conflitante
com mesmo run_id é recusado; cópia idêntica conta uma vez. Run compartilhada fica
excluída do lado candidate. Retries são custo/diagnóstico da própria run.
Independência é a unidade registrada por run_id, não autenticação da execução.

## 15. Change Type

Intenção declarada pelo operador, nunca inferida silenciosamente. Manifests
fornecem grupos efetivamente alterados; discrepância registra contradição e exige
3+3, sem remover a inconclusividade após seis runs. Configuração inconsistente
dentro de um lado também bloqueia conclusão. Retrieval-only limita interpretação
a retrieval/contexto; dimensões restantes são observações não causais.

## 16. Observed Metrics

Ranking/contexto/fontes, sinais determinísticos/literais de groundedness,
abstenção/answerability e operação mantêm dimensões separadas. Semântica pendente
não vira resultado numérico. Por caso: valores e contagens originais disponíveis,
run_id/lado, estatísticas e delta. Por run: macro média sobre população fixa por
métrica; por lado: valores individuais, média/min/max e observações válidas.
Tokens observados e estimados ficam separados; usage parcial não vira zero.
Sem arredondamento prematuro, score agregado ou compensação de pioras.

## 17. Regression Candidates

Candidatos no próprio analysis.regression_candidates. Caso/dimensão/métrica,
resultados, delta, motivo, compatibilidade e evidência sanitizada identificam o
sinal. Pending/humano necessário/severity=null/reviewer=null/confirmed=false.
Não há ledger, tabela, serviço, ticket, dashboard ou persistência separada.

## 18. Isolation Incidents

Inclui casos, tentativas e operation_error de preflight, inclusive em runs
abortadas/excluídas. Códigos conhecidos são preservados; desconhecidos são hashes.
Referências/textos arbitrários não são copiados. Incidentes novos geram candidatos
com revisão humana, sem severidade bloqueante. Falhas de índice não são
reclassificadas como isolamento. Preflight pode ter case_id=null.

## 19. Methodological Limitations

Corpus sintético; ground truth com revisão independente pendente; ausência de
calibração, baseline real, adjudicação semântica e inferência estatística.
Min/max não são intervalos de confiança. Amostra pequena não sustenta afirmações
fortes. Cinco holdouts compartilham evidências obrigatórias com dev, sem
independência completa nem tuning automático. Run/1 all não identifica split por
caso, por isso é excluído. Lacunas das seções 11/12 não são preenchidas por IA.

## 20. Privacy and Sanitization

Projeção de campos permitidos, sem cópia recursiva de inputs. Não exporta perguntas,
respostas, contexto/chunks, prompt, matches/literais, segredos de canários,
headers/credenciais, stack traces ou caminhos locais de corpus. Identidades e
hashes são metadados, não certificação de autenticidade. Identificadores de
checks literais são hashes. D-34, mutação M10 e contrato real serializado verificam
não reprodução de textos. Erros públicos usam mensagens controladas.

## 21. Adversarial Matrix

“Passed” abaixo significa execução de asserções, não apenas existência do teste.
D-04/D-31 têm distinção explícita entre cenário conservador executado e positivo
indisponível. Não são apresentados como comprovação de uma funcionalidade sem
suporte contratual.

| ID | Resultado efetivamente verificado |
|---|---|
| D-01 | Passed: deltas zero, sem regressão confirmada |
| D-02 | Passed: fonte divergente INVALID |
| D-03 | Passed: digest global isolado não invalida |
| D-04 | Passed conservador: falsa prova recusada; LIMITED positivo **Not run**, sem evidência contratual |
| D-05 | Passed: texto diferente sem prova inconclusivo |
| D-06 | Passed: contagem não é prova |
| D-07 | Passed: span aparente não é equivalência |
| D-08 | Passed: chunker pode mudar sem invalidação automática |
| D-09 | Passed: embedding pode mudar sem invalidação automática |
| D-10 | Passed: digest de caso divergente excluído |
| D-11 | Passed: população divergente bloqueia global |
| D-12 | Passed: interseção preserva delta descritivo |
| D-13 | Passed: incomplete excluída e registrada |
| D-14 | Passed: aborted excluída e registrada |
| D-15 | Passed: mesmo run_id não infla amostra; conflito recusado |
| D-16 | Passed: attempts não contam como repetições |
| D-17 | Passed: 3+3 elegíveis para geração |
| D-18 | Passed: 2+3 insuficientes |
| D-19 | Passed: contradição exige 3+3 e continua inconclusiva |
| D-20 | Passed: retrieval sem inferência semântica |
| D-21 | Passed: melhora/piora coexistem sem compensação |
| D-22 | Passed: sobreposição descritiva, sem teste estatístico |
| D-23 | Passed: ausência de sobreposição sem confirmação automática |
| D-24 | Passed: doc-precision com denominadores diferentes excluída |
| D-25 | Passed: N/A preservado, zero computado distinto |
| D-26 | Passed: infraestrutura fora da comparação semântica |
| D-27 | Passed: novo isolamento em attempt abortado exige revisão |
| D-28 | Passed: severity/reviewer não preenchidos |
| D-29 | Passed: dirty mantém conclusão inconclusiva |
| D-30 | Passed: commits distintos preservam descrição sem equivalência |
| D-31 | Passed conservador: equivalência inventada recusada; ponte positiva entre commits **Not run**, ausente no contrato |
| D-32 | Passed: dev padrão, holdout excluído |
| D-33 | Passed: holdout/finalidade explícitos e aviso |
| D-34 | Passed: texto bruto não exportado |
| D-35 | Passed: JSON/schema/chaves duplicadas/não finitos recusados |
| D-36 | Passed: mesmo relatório nos dois lados identificado e não duplicado |
| D-37 | Passed: ordem de arquivos/chaves não muda análise |
| D-38 | Passed: subprocesso bloqueia imports de Django/DB/OpenAI/runner/RAG |
| D-39 | Passed: destino input/existente recusado e preservado |
| D-40 | Passed: ausência de aprovação/Git/efeitos da Fase E |

Adicionais: contrato realmente serializado pela Fase C com adapters sintéticos,
checkpoint inicial, all sem split verificável, população fixa por métrica,
hashes conflitantes corpus/índice, schema aninhado, CLI offline, tipos inválidos,
cap de tamanho, escrita atômica e corrida de destino existente, métricas de custo,
preflight sem caso e dirty em run excluída.

## 22. Mutation Tests

Dez mutações **executadas**, uma por namespace Python descartável em memória,
sem editar permanentemente o código. Cada invariante detectou a falha introduzida.

| ID | Defeito introduzido | Resultado |
|---|---|---|
| M1 | Identidade por corpus_digest global | Killed |
| M2 | Digest do caso ignorado no pareamento | Killed |
| M3 | Attempts multiplicam runs elegíveis | Killed |
| M4 | Incomplete entra na amostra | Killed |
| M5 | Omitir bloqueio por população divergente | Killed |
| M6 | Aceitar processamento diferente sem atestado (contagens iguais) | Killed |
| M7 | Ocultar dirty das verificações e permitir conclusão | Killed |
| M8 | Severity blocking automática | Killed |
| M9 | Declarar significância estatística | Killed |
| M10 | Copiar candidate bruto para análise | Killed |

O `exec` do harness executa exclusivamente o código-fonte local mutado do módulo,
nunca conteúdo de um JSON. O caminho de produção não utiliza eval/exec.

## 23. Acceptance Criteria

| AC | Resultado/evidência |
|---|---|
| AC-D01 | Atendido: núcleo puro e subprocesso com imports proibidos |
| AC-D02 | Atendido: compare anterior ao import do runner; regressões A/C |
| AC-D03 | Atendido: schema fechado, validação estrutural e de identidade |
| AC-D04 | Atendido: hashes por documento, D-02 |
| AC-D05 | Atendido: D-03 e M1 |
| AC-D06 | Atendido conservadoramente: LIMITED nunca concedido sem prova; positivo indisponível no run/1 |
| AC-D07 | Atendido: UNVERIFIED e lacunas explícitas |
| AC-D08 | Atendido: case_id+case_digest e M2 |
| AC-D09 | Atendido: PD-03/D-11/M5 |
| AC-D10 | Atendido: interseção descritiva D-12 |
| AC-D11 | Atendido: objetos de experimento D-08/D-09 |
| AC-D12 | Atendido: declaração confrontada com manifests |
| AC-D13 | Atendido: contradição persiste com 3+3 |
| AC-D14 | Atendido: incomplete/aborted excluídas |
| AC-D15 | Atendido: retries/cópias/IDs compartilhados não inflam amostra |
| AC-D16 | Atendido: valores individuais/média/min/max/contagens |
| AC-D17 | Atendido: faixas descritivas e M9 |
| AC-D18 | Atendido: dimensões independentes, D-21 |
| AC-D19 | Atendido: interpretação não causal fora de retrieval/contexto |
| AC-D20 | Atendido: severity/reviewer nulos e schema invariável |
| AC-D21 | Atendido: isolamento em casos/attempts/preflight e revisão |
| AC-D22 | Atendido: candidatos internos, sem ledger |
| AC-D23 | Atendido: dev padrão e holdout explícito |
| AC-D24 | Atendido: aviso dos cinco holdouts compartilhados |
| AC-D25 | Atendido: dirty inclusive em run excluída |
| AC-D26 | Atendido conservadoramente: commits distintos não INVALID nem equivalentes; prova positiva ausente no run/1 |
| AC-D27 | Atendido: projeção explícita, D-34/M10/contrato real |
| AC-D28 | Atendido: PD-09/10 ausentes |
| AC-D29 | Atendido: nenhum diff em runner/reporting/run/1 |
| AC-D30 | Atendido: corpus/dataset/avaliadores/RAG sem alteração |
| AC-D31 | Atendido no escopo offline executável; positivos D-04/D-31 limitados pelo contrato conforme seção 21 |
| AC-D32 | Atendido: index vazio, HEAD intacto, sem staging/commit/push |

## 24. Tests

Ambiente efetivo: `venv/Scripts/python.exe` (Python 3.13.15, Django 6.1.2).
O Python Linux disponível não tinha o ambiente de dependências; usou-se o venv
existente, sem instalar dependências ou alterar requirements.

Comandos executados a partir da raiz (resumo da última rodada):

```bash
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d.py -q --disable-warnings
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_d.py::test_mutations_killed_in_memory -q --disable-warnings
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_a.py backend/tests/test_evaluation_phase_b.py backend/tests/test_evaluation_phase_c.py backend/tests/test_evaluation_phase_c_hardening.py backend/tests/test_evaluation_phase_c2.py backend/tests/test_evaluation_phase_d.py -q --disable-warnings
venv/Scripts/python.exe -m ruff check .
venv/Scripts/python.exe -m ruff format --check .
venv/Scripts/python.exe backend/manage.py check --settings=config.settings.test
venv/Scripts/python.exe -m pytest --collect-only -q --disable-warnings
git diff --check
```

| Verificação | Resultado |
|---|---|
| Fase D dedicada | Passed: 91 testes, zero failed/skipped |
| Mutações isoladas | Passed: 10/10 killed, zero failed/skipped |
| Regressões offline A/B/C/D | Passed: 560 testes, zero failed/skipped (101,15 s) |
| Ruff check global | Passed |
| Ruff format global | Passed: 416 arquivos já formatados |
| Django check | Passed: zero issues |
| Coleta da suíte global | Passed: 3561/3562 selecionados, 1 deselected; **coleta não é execução** |
| Diff whitespace | Passed |
| Suíte global de persistência e testes PostgreSQL | Not run; exigem PostgreSQL descartável/serviços e escrita de teste fora deste fluxo offline |
| OpenAI/baseline real | Not run; nenhuma chamada paga autorizada ou realizada |
| LIMITED positivo / ponte entre commits distintos | Not run; evidência ausente no contrato, não skipped oculto |

Falhas intermediárias de harness/integração foram corrigidas: PYTHONPATH do
subprocesso, fixture realmente serializada em JSON, MEDIA_ROOT isolado dos outputs,
fragmentos de mutação resistentes à formatação e chamada efetiva ao validador
estrutural. Não são apresentadas como resultados finais aprovados antes da
correção. A rodada conjunta anterior passou com 545 testes, antes dos adicionais.

## 25. Files Changed

Inventário exclusivo desta implementação, sem staging:

1. Novo `backend/apps/documents/evaluation/comparison.py`.
2. Novo `backend/apps/documents/evaluation/comparison_io.py`.
3. Novo `backend/apps/documents/evaluation/comparison_schema.py`.
4. Alterado `backend/apps/documents/management/commands/evaluate_rag.py`.
5. Novo `backend/tests/test_evaluation_phase_d.py`.
6. Novo `backend/evaluation/PHASE_D.md`.
7. Novo `backend/evaluation/PHASE_D_REPORT.md` (este relatório).

## 26. Phase Preservation

Sem alteração de schema v2, dataset 2.0.0, 48 casos, splits, corpus, ground truth,
âncoras, canários ou digests da Fase A. Sem alteração das fórmulas/critérios da
Fase B. Sem alteração de runner/run/1/reporting/corpus/budget/retries/isolamento da
Fase C. Somente novo ramo compare e suas flags no comando existente.
RAG, migrations, modelos, endpoints, UI, judge e requirements inalterados.
Nenhum dado institucional consultado ou armazenamento textual novo criado.

## 27. Future Dependencies

Evidência verificável de revalidação por âncora e identidade/versionamento do
avaliador entre commits dependem de deliberação contratual futura. Revisão humana,
adjudicação/calibração semântica, aprovação/assinatura de baseline, autoridade de
revisores e eventual publicação/versionamento pertencem à Fase E. Nada foi
implementado provisoriamente para antecipar PD-09/10.

## 28. Git Final State

Branch e HEAD preservados conforme seção 2. Index vazio, sem staging. Um arquivo
rastreado modificado (management command) e seis novos arquivos não rastreados.
`git diff --stat` não inclui arquivos não rastreados: mostra somente o comando
(68 inserções, 1 remoção); o inventário da seção 25 inclui todos os novos arquivos.
Auditoria: status, diff stat/name-status/cached, diff check e diff completo do
arquivo rastreado, além de inspeção dos novos módulos/testes/docs. Nenhum add,
commit, push, merge, rebase, amend, reset, clean, PR ou alteração de histórico.

## 29. Final Status

`BK-020 PHASE D IMPLEMENTED WITH DOCUMENTED COMPARABILITY LIMITATIONS — REVIEW REQUIRED`

Pronta para revisão técnica independente do Claude Code. As limitações são
explícitas: não se inventam atestados LIMITED ou equivalência de avaliadores que o
run/1 atual não registra. Esse estado não certifica qualidade do RAG nem aprovação
humana de qualquer baseline/candidate.


## Atualização D.1 — F-01 a F-06

As decisões D-15/17/18/19 e PD-00–08/11–14 permanecem aprovadas no histórico do
projeto; o registro técnico foi consolidado em PHASE_D.md. Os documentos originais
de aprovação e o relatório integral da revisão não foram localizados nesta
working tree. Isso não é assinatura independente, ata, baseline revisada ou
aprovação humana armazenada no repositório. PD-09/10 continuam não aprovadas para
D e reservadas à Fase E.

D.1 centraliza a restrição não causal de retrieval/index/ingestion e o bloqueio de
candidatos métricos sob INVALID; mantém 3+3 quando exigido. Inventaria isolamento
em todas as entradas, com escopo e exclusões explícitas, sem transformar incidentes
fora da população em regressões pareadas. Valida domínios D-08 e preserva zero/N/A;
fortalece a direção de selection_loss por teste e mutação X3. Não altera a fórmula
ou o sinal -1 original de selection_loss. O novo relatório identifica reproduções,
mutações, comandos e resultados efetivamente executados, critérios de aceite e
limitações. A política de repetições, schema comparison/1, nomes públicos dos
estados, Fases A/B/C, run/1 e RAG permanecem preservados.
