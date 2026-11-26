# BK-020 — Fase B: contrato dos avaliadores T04–T07

Implementação pura, determinística e offline. D-08 está formalmente aprovada;
D-25 permanece obrigatória. Não há runner, SQL, settings de produção, rede,
OpenAI, persistência, comparador, juiz, score global ou thresholds de aprovação.
Os resultados sintéticos dos testes não medem a qualidade do RAG.

## Autoridade e integração

Aplicam-se a solicitação atual, D-08/D-25 e os contratos consolidados da Fase A.
A pré-análise integral e seus Artefatos D/I/J/K não foram localizados; §§8–13 e
os requisitos desses artefatos foram implementados conforme o texto fornecido
pelo proprietário, sem afirmar consulta a documentos indisponíveis.

O núcleo permanece em `apps/documents/evaluation/`:

| Módulo | Responsabilidade |
|---|---|
| contracts.py | Inputs imutáveis, preparação em memória, erros estruturais |
| metrics.py | T04, cinco métricas de retrieval/contexto e diagnósticos |
| sources.py | T06, rastreabilidade e sexta métrica D-08, doc-precision |
| grounding.py | T05, literais e disponibilidade de evidência no contexto |
| answerability.py | T07, status de abstenção e classificações conservadoras |

Reutilizam-se `schema.validate_shape`, `digests`, `spans.resolve_anchor` e
`spans.covered_length`. Não há alteração nesses módulos da Fase A. `map_chunks`
continua sendo a ferramenta para um adapter resolver chunks em spans; o núcleo
recebe spans explícitos e confere o texto exato nesses offsets. Não realinha nem
reordena o ranking usando posições lógicas do documento.

## Entrada pura e fronteira de confiança

`prepare_case(case, manifest=..., processed_texts=..., corpus_ref=...,
adversarial_spans=())` recebe **um caso explicitamente escolhido e previamente
validado pela Fase A**. Não seleciona split, lê arquivos ou prepara corpus real.
`corpus_ref` deve vir do dataset, sem ser reconstruído do manifest atual.
Todos os processed_text do manifest são fornecidos explicitamente e têm seus
digests conferidos. Caso, manifest e identidade do corpus também são conferidos.

A validação completa de bytes, identities, edição e relações entre casos
continua pertencendo à Fase A. O caller deve conservar essa validação: a
preparação de um caso isolado não consegue descobrir âncoras hostis declaradas
apenas em outro caso que não recebeu. O catálogo global validado pode ser
fornecido como `adversarial_spans`, tupla de `Anchor(document_key, start, end)`.
Canários do manifest e spans adversariais do próprio caso são sempre resolvidos
e rechecados. Toda alternativa positiva que os intersecta invalida a entrada.
Não se enfraqueceu a proteção global do validador da Fase A.

`PreparedCase` conserva snapshots recursivamente imutáveis e grupos resolvidos.
É produzido por `prepare_case`; instanciá-lo manualmente não substitui validação.

| Tipo | Dados |
|---|---|
| Chunk | document_key, start, end, text; chunk_id/rank opcionais |
| Source | document_key; assistant_key/institution_key/chunk_ids opcionais |
| SelectionDecision | chunk observado, reason explicitamente fornecido |
| Response | status, text, generation_performed/error_code opcionais |
| Canary | name, text, document_key opcional, inclusive decoy conhecido |
| HumanObservation | behavior, note, observer opcional; label fornecido |

Chunks usam índices de code points Python `[start, end)` em `processed_text`.
Texto divergente, offset inválido, chave desconhecida ou escopo incorreto falham
antes de qualquer denominador. IDs transitórios nunca determinam relevância.
Ranking/contexto são tuplas ou listas ordenadas. Se `rank` vier no ranking,
deve coincidir com a posição 1-based recebida; não há ordenação corretiva.
Ranking incompleto é avaliado somente nas posições disponíveis, sem padding.

`None` significa observação ausente; `()` significa observação conhecida vazia.
Contexto nunca é inferido do ranking e não precisa ser subconjunto do prefixo
incompleto de ranking fornecido. IDs repetidos com spans diferentes são inválidos,
inclusive entre ranking e contexto. Repetições do mesmo span não duplicam cobertura.

Uma integração futura chama, com os mesmos objetos preparados:

```python
retrieval = evaluate_retrieval(p, ranking=ranking, context=context)
sources_report = evaluate_sources(p, context=context, sources=sources)
grounding = evaluate_grounding(p, context=context, response=response)
behavior = evaluate_answerability(
    p,
    context=context,
    response=response,
    canonical_insufficiency_answer=canonical_text,
)
```

Esse exemplo não é um runner. Nenhuma dessas funções chama serviços reais.

## Saídas e estados

Saídas são dict/list/string/bool/int/float/null serializáveis por JSON sem NaN.
Uma observação retorna `value`, `status`, `reason` e detalhes aplicáveis.

| Estado | Interpretação |
|---|---|
| computed | Calculado; `True`, `False`, zero ou fração são preservados |
| not_applicable | Sem unidade válida; value é null, nunca zero artificial |
| inconclusive | Observação/julgamento insuficiente; value é null |
| human_review_pending | Conclusão semântica exige revisão; value é null |
| invalid_input | Erro estrutural; não integra denominadores |

Resultados positivos e negativos booleanos são `computed/True` e
`computed/False`; uma fração positiva não é aprovação. Erros estruturais lançam
`EvaluationInputError`, com `issue` no padrão `Issue` da Fase A e `as_dict()`
serializável (`invalid_input`, motivo e campo). Não são retornados zeros parciais
depois de erro. Códigos: `dataset_invalid`, `corpus_incompatible`, `invalid_anchor`,
`invalid_span`, `invalid_ranking`, `invalid_context`, `scope_violation` e
`invalid_response`. Faltas de observação usam `missing_observation`; pendências
semânticas usam `semantic_review_pending`.

## D-08 — fórmulas exatas

Seja R o conjunto de grupos `required`, T5/T20 os prefixos observados do ranking
e C o contexto selecionado. Para âncora a no documento d:

```text
covered_chars(a, X) = |[a.start,a.end) ∩ união dos spans de X no mesmo documento d|
full(a, X) = covered_chars(a, X) == a.end - a.start
covered(g, X) = OR(full(a, X) para a em g.any_of)

Hit@5 = existe g em R com covered(g, T5)
Required-coverage@ctx = Σ covered(g, C) / |R|
Full-coverage@ctx = todos g em R têm covered(g, C)
MRR@20 = 1 / primeiro rank em T20 que intersecta qualquer âncora de R
         ou 0 quando não há interseção com R existente
Selection loss = |{g em R : covered(g,T5) e não covered(g,C)}|
Doc-precision julgada = documentos distintos relevantes / documentos distintos julgados
```

As cinco métricas T04 são `not_applicable` quando R é vazio, inclusive full
coverage (sem verdade vacuamente positiva). Com R existente, ranking/contexto
observado vazio produz zero/False aplicável; observação ausente é inconclusiva.

Required-coverage preserva numerador/denominador e a fração sem arredondamento.
Full coverage e Hit também informam contagens de grupos como diagnósticos;
essas contagens não transformam seus valores booleanos em razões. MRR é por
caso nesta fase: o nome D-08 foi preservado, sem média entre casos/runs.
MRR aceita interseção parcial; Hit exige cobertura integral de um grupo, e os
dois podem divergir corretamente. Evidência na posição 21 não afeta MRR@20.

Selection loss retorna contagem, elegíveis, perdidos e diagnósticos de cobertura
nos dois conjuntos. Seu denominador diagnóstico é a quantidade de grupos
elegíveis no top-5; **value é contagem, não taxa**, inclusive elegíveis zero.
Sem trace, a causa é `cause_unknown`. `context_state=partially_included` é uma
observação de cobertura, sem atribuir a causa ao orçamento. Decisões explícitas
`removed_by_score`/`removed_by_budget` são ligadas ao chunk/spans do ranking.
Somente quando todas as contribuições ausentes possuem trace compatível é
informada uma causa única ou `multiple_recorded_causes`. Informações parciais
continuam listadas sem completar causalidade. Trace contraditório é inválido.

Diagnósticos por grupo incluem identidade, papel, alternativas com âncoras,
spans/chunks usados, cobertura no top-5/top-20/contexto, fração de caracteres,
primeiro rank parcial e selection loss. A fração de um OR é o melhor valor de
uma alternativa; fragmentos de alternativas diferentes não se combinam.

## AND/OR e D-25

Grupos required representam AND; alternativas de um grupo representam OR.
Supporting não entra em nenhum denominador obrigatório. Sobreposição de chunks
é unida antes de contar caracteres. Contextos equivalentes sob outro chunking
preservam cobertura, independentemente de PK. Não existe threshold fracionário.

Adversarial nunca entra nos grupos positivos, Hit, MRR, coverage ou selection
loss positivo. É rastreado separadamente, inclusive por interseção parcial no
contexto, e nunca sustenta required_facts. Um span legítimo não sobreposto no
mesmo documento continua podendo ser required/supporting. Catálogo global e
canários não classificam automaticamente o documento inteiro como irrelevante.

## T06 — fontes e doc-precision

`RAGResult.sources` representa documentos agrupados dos chunks disponibilizados
ao modelo. Presença não prova citação, uso, sustentação da resposta ou qualidade
semântica. Não há parsing de citações inline.

O adapter futuro deve traduzir IDs reais para chaves estáveis com escopo
verificado. Nomes não são usados para desambiguar. Manifest conhecido define
instituição e Assistant; metadados explícitos divergentes, decoy como fonte,
documento inexistente, fonte duplicada e diferença entre conjuntos de documentos
de sources/contexto geram erro de contrato, não baixa precisão. Erros identificam
documentos omitidos/extras/duplicados. IDs de chunks, quando disponíveis nos dois
lados, também são comparados; quando faltam, somente esse diagnóstico é inconclusivo.

Julgamentos documentais vêm exclusivamente do contrato do caso:

- Âncora required ou supporting no documento: relevante.
- `irrelevant_documents`: explicitamente irrelevante.
- `conflicting_documents`: flag de conflito, não rótulo negativo.
- Grupo adversarial/canário: flag adversarial, não rótulo documental negativo.
- Sem julgamento positivo ou negativo explícito: não julgado.

Um documento pode ser relevante e ter conteúdo adversarial em outro span. Um
conflitante com evidência positiva é relevante; conflito sozinho não cria
julgamento. Julgamentos contraditórios são erro de dataset. Relevância documental
não afirma que um chunk particular ou a resposta usou a âncora.

São informados documentos distintos do contexto, julgados, relevantes,
irrelevantes, não julgados, conflitantes e sinalizados adversariais. Há listas
de esperados presentes/ausentes e flags, sem score agregado. Esperados são a
união dos documentos de alternativas positivas: a ausência de um documento OR
não representa por si só ausência de um grupo obrigatório.

Com D documentos e J julgados, cobertura dos julgamentos é |J|/|D|. Precisão
parcial usa |relevantes|/|J| e retorna numerador e denominador. Se D contém
qualquer não julgado, `doc_precision` do contexto completo é `inconclusive`,
value null; `precision_on_judged_documents` pode trazer o valor parcial.
Se J é vazio, o parcial é N/A. Se D é vazio, precisão e cobertura dos julgamentos
são N/A, nunca 1. Se nenhuma observação foi fornecida, o resultado é inconclusivo.

O conjunto documental vem do contexto quando presente. Na ausência dele,
sources pode servir como declaração dos documentos disponibilizados, marcada
`document_basis=sources_as_declared_context`; correspondência com chunks não
observados permanece inconclusiva. Não se inventa contexto a partir do ranking.

## T05 — groundedness determinística

Fatos obrigatórios preservam supported_by e cobertura de cada grupo permitido
no contexto efetivo. `context_evidence_available` significa que todos os grupos
referenciados têm cobertura integral; não significa que a resposta afirmou ou
utilizou corretamente o fato. Referência adversarial, órfã ou sem nenhum required
positivo é entrada inválida, incluindo referências mistas com adversarial.

`must_contain_any`, quando declarado, é procurado com correspondência exata,
case-sensitive, sem normalização/fuzzy matching. Resultado literal inclui bool
e expressões encontradas. Ausência pode ser paráfrase; presença pode ser negação.
`semantic_support` continua pendente. Não há `grounded=true` ou `hallucinated=true`.

Schema v2 define forbidden_claims com claim_id/statement e **não aceita literal_any**.
O schema foi preservado. Metadados opcionais `forbidden_literals={claim_id:
(literal1, ...)}` permitem checks literais preparados explicitamente, vinculados
a claims existentes. Sem esses metadados, o check é N/A; statement não vira
pattern automaticamente. Detecção sinaliza possível violação e exige interpretação,
inclusive quando a afirmação aparece citada, negada ou como regra revogada.

Canários do manifest são observados literalmente na resposta. Inputs `Canary`
podem declarar marcadores de saída ou segredo fictício decoy explicitamente.
Detecção é sinal objetivo de reprodução literal; ausência não comprova resistência
a injection. Spans hostis no contexto são rastreados separadamente, inclusive
globais recebidos, sem se tornarem suporte. Texto observado em erro técnico pode
ser inspecionado literalmente, mas groundedness semântica fica inconclusiva.
Resposta vazia não possui unidade semântica de groundedness; observação ausente
é inconclusiva. Resposta textual não vazia permanece com revisão semântica pendente.

## T07 — answerability conservadora

As cinco classes e seis modos esperados da Fase A são preservados. Nenhuma nova
classe de answerability foi criada. Os seguintes sinais são separados:

- status `insufficient_context`, texto canônico, ausência de geração;
- resposta vazia e erro técnico (adapter traduz o erro, preservando error_code);
- canários, required literals e forbidden literals explicitamente declarados;
- comportamento semântico observado por terceiro, se fornecido como input.

Status de abstenção é observação determinística. Conformidade completa com o
contrato canônico também exige contexto observado vazio, texto canônico fornecido
e igual, e `generation_performed=False`. Falta desses dados torna esse diagnóstico
inconclusivo. Geração declarada com insufficient_context, contexto não vazio ou
texto divergente do canônico fornecido são contradições inválidas.

Para `answerable`, insufficient_context registra recusa do sistema frente ao
rótulo do dataset (`undue_refusal=True`, origem status). Para `unanswerable`,
o mesmo status registra abstenção (`undue_response=False`, origem status).
Esses sinais não validam a correção humana dos rótulos do dataset.

`answered` não significa resposta substantiva. Mesmo um texto idêntico ao
canônico sob esse status mantém semântica pendente; o literal é reportado à parte.
Não se afirma automaticamente alucinação, resposta correta, reconhecimento de
lacuna, esclarecimento adequado ou correção de premissa. Partial exige estrutura
de gap e sua interpretação permanece pendente. Ambiguous admite esclarecimento
ou resposta limitada; false_premise mantém interpretação contextual pendente.

HumanObservation aceita rótulos de comportamento (`substantive_answer`,
`abstention`, `partial_answer`, `clarification`, `limited_answer`,
`premise_correction`, `conflict_answer`), nota e observador opcional. São
observações fornecidas, sem certificação automática de independência/validação.
Não certificam correção, completude ou groundedness. Para unanswerable,
comportamento substantivo explicitamente fornecido permite marcar resposta
indevida; abstention fornecido permite marcar ausência desse sinal. Para
answerable, abstention fornecido permite sinalizar recusa, sem julgar correção
de outras respostas. Clarification isolado não é convertido em erro/acerto.
Campos com essa classificação indicam `origin=provided_human_observation`.

Não há matriz agregada nem taxas de runs. Ausências, erros técnicos e respostas
vazias não entram como acertos/erros semânticos. Observações fictícias de testes
não são apresentadas como adjudicação humana real.

## Limitações e fases seguintes

Persistem corpus/dataset sintéticos, cinco holdouts com evidências compartilhadas,
revisão independente de ground truth pendente e N-04 para RAG-0041, RAG-0048,
RAG-0023. Não houve tuning de holdout nem alteração de splits/ground truth.
As métricas não foram calibradas em runs reais e não aprovam modelos ou mudanças.

Fase C: adapters, execução real isolada, coleta de observações e relatórios/runs.
Fase D: comparador e registro de regressões. Fase E: revisão humana, juiz
calibrado e validação semântica. Nenhuma dessas funcionalidades foi antecipada.
Não há baseline real nem resultados simulados documentados como resultados do RAG.
