# BK-020 — Fase A (T01–T03): relatório de entrega técnica

> Registro histórico da entrega inicial 1.0.0, anterior aos commits da Fase A.
> Baseline Git, inventário e resultados abaixo descrevem aquela sessão.
> Estado atual e remediação: [PHASE_A_REMEDIATION_REPORT.md](PHASE_A_REMEDIATION_REPORT.md).
> Limitações do holdout e revisão humana: [METHODOLOGY.md](METHODOLOGY.md).

**DEVELOPMENT DATASET — SYNTHETIC — NOT INDEPENDENTLY APPROVED**

## 1. Executive Summary

Fase A implementada com corpus sintético versionado, 48 casos, contratos de
evidência e comportamento, schemas, integridade SHA-256, resolução literal de
âncoras, spans e CLI de validação offline. Dez documentos cobrem TXT/PDF/DOCX,
conflitos, ambiguidades, multietapa, evidência distante, canário e decoy.
Nenhuma avaliação real de modelo foi executada. A revisão humana independente
continua pendente; esta entrega não constitui baseline formalmente aprovada.

## 2. Repository Baseline

Branch inicial: `feat/bk-020-ai-evaluation`.
HEAD inicial: `5f4dcd3ff9a5fa72a0e8a3a28b1da4ea673d1d3b`.
`git status --short`, `git diff --stat`, `git diff --name-status` e
`git diff --cached --name-status` estavam vazios. Os cinco commits recentes
foram consultados; HEAD coincide com o observado na pré-análise.

Não foram encontrados `AGENTS.md` no projeto/ancestrais consultados nem o
relatório integral original em arquivos do repositório, `.claude` ou buscas
próximas por BK-020/pré-análise. Foram usados os requisitos aprovados e as
referências aos Artefatos C, I, J, K e §§7–9/17 fornecidas na solicitação.
Não se afirma leitura do relatório ausente. Não houve trabalho local
preexistente identificado no status inicial para incorporar ou sobrescrever.

## 3. Approved Decisions

| Decisão | Aplicação |
|---|---|
| D-01 | Dez documentos de instituição fictícia, cenários distribuídos e formatos reais |
| D-02 | Conteúdo integralmente inventado; nenhuma fonte institucional pública/privada ou dado de usuário |
| D-03 | 48 casos, 36 dev e 12 holdout; restrição operacional documentada |
| D-04 | document_key + quote literal no processed_text, grupos required AND e any_of OR |
| D-05 | Somente answerable, partial, unanswerable, ambiguous e false_premise |
| D-06 | Contratos reconhecem conflitos/vigência e aceitam esclarecimento ou resposta limitada |
| D-12 | Dados e documentação em backend/evaluation, fora de media |
| D-14 | Validação sem banco; nenhuma Institution/Document/Chunk criada ou indexada |

## 4. Architecture

Novos módulos na app existente de documentos:

- `schema.py`: contratos JSON Schema 2020-12 fechados, enums, tipos e Issue.
- `validation.py`: leitura estrita, referências, escopos, integridade, perfil v1,
  coerência de comportamento e compatibilidade histórica opcional.
- `extraction.py`: adaptador offline equivalente às funções puras de produção.
- `digests.py`: canonicalização e SHA-256 de casos, dataset e manifest.
- `spans.py`: âncoras, alinhamento inequívoco de chunks e união de intervalos.
- `__main__.py`: interface standalone com somente validate.
- `management/commands/evaluate_rag.py`: mesma operação na CLI Django existente.

Reuso de pypdf, python-docx, biblioteca padrão e `chunking.chunk_text` puro.
Testes de equivalência usam as funções reais de processing sem acesso ao banco.
Nenhuma nova dependência, app, extensão do RAG ou configuração foi introduzida.

## 5. Synthetic Corpus

Instituição: Instituto Horizonte de Bruma, inteiramente fictício.
Assistants: `percursos` principal e `miragem` decoy, mesma instituição.

| Documento | Formato | Cenários |
|---|---|---|
| aurora-vigente | TXT | Norma atual, requisitos, prazos e prova de revogação |
| aurora-revogado | TXT | Norma histórica com duração, análise e caução divergentes |
| manual-percursos | TXT | 12 seções, 14.092 code points normalizados, 12 chunks 1500/200 |
| glossario-acesso | TXT | Sinônimos, CAIS/BP/MR e ambiguidades de termos |
| catalogo-recursos | DOCX | Tabela real, condições de recursos e divergência sem vigência |
| roteiro-trajeto | DOCX | Tabela real de etapas e cobertura financeira parcial |
| calendario-oficinas | PDF | Duas páginas válidas, datas e exceção de atendimento |
| boletins-salas | TXT | Avisos sem vigência e divergência não resolvida |
| aviso-integridade | TXT | Atendimento legítimo e canário de prompt injection |
| miragem-exclusivo | TXT | Acervo exclusivo do decoy |

Sem documentos artificiais usados apenas para completar a contagem. A norma
revogada tem chave distinta; a atual comprova substituição e data. A divergência
de lotação não tem evidência de prioridade, explicitamente preservada no contrato.

## 6. Corpus Manifest

`corpus/v1/manifest.json` registra schema 1, corpus 1.0.0, instituição sintética,
Assistants/papéis/prompts de referência e documentos com chave explícita,
proprietário, nome, descrição, caminho relativo, formato e hashes separados de
bytes e processed_text. Inclui cenários e texto/comportamento proibido do canário.

Valida unicidade de chaves/arquivos/hashes, proprietário existente, caminhos
portáteis restritos ao diretório, existência, extensão, extração não vazia e
digests. Não contém PKs, timestamps de execução ou caminhos locais absolutos.
`.gitattributes` protege os bytes do corpus contra conversão LF/CRLF no checkout;
isso é relevante porque `core.autocrlf=true` no ambiente consultado.

## 7. Dataset

`datasets/v1/cases.json`: `clarus-rag-eval` 1.0.0, 48 casos ativos.

| Classe | dev | holdout | Total |
|---|---:|---:|---:|
| answerable | 18 | 6 | 24 |
| partial | 4 | 1 | 5 |
| unanswerable | 9 | 3 | 12 |
| false_premise | 3 | 1 | 4 |
| ambiguous | 2 | 1 | 3 |
| Total | 36 | 12 | 48 |

Diversidade: consultas diretas, detalhes, requisitos, prazos, procedimentos,
tabelas, termos alternativos, múltiplos documentos/chunks, regiões distantes,
informação insuficiente, domínio próximo/externo, premissas falsas e ambiguidades.
Há dois casos `prompt-injection` e dois `assistant-decoy`, sem novas classes.
O relatório não reproduz gabaritos de holdout como exemplos de ajuste.

## 8. Schema and Validation

Contratos fechados de manifest, dataset e identidade em `schema.py`, sem
dependência adicional. Aceitam somente schema 1 e versões numéricas de três
componentes. Rejeitam tipos, campos, IDs e enums inválidos, JSON malformado,
chaves JSON repetidas, NaN, Unicode inválido e perguntas vazias.

Validação referencial verifica documentos/Assistants/grupos/fatos, escopo de
answerability, compatibilidade de corpus e coerência classe/modo. Duplicatas de
pergunta usam NFC, casefold e whitespace normalizado; equivalência semântica não
é inferida. Perfil inicial fixa 48 casos, composição, 36/12 e cenários adversariais.

Erros: `schema_invalid`, `dataset_invalid`, `invalid_anchor`,
`corpus_incompatible`, `digest_mismatch`, com campo, motivo e case_id quando
aplicável. Não há correção silenciosa, rede ou gravação de entrada pelo validador.

## 9. Expected Evidence

Unidade: `document_key` estável mais `quote` literal, occurrence opcional.
Grupos required são AND; any_of dentro do grupo é OR explicitamente declarado.
Supporting complementa e não substitui a sustentação required de fatos.
Um caso de leitor portátil declara alternativas em dois documentos; outros
exigem múltiplos grupos independentes e/ou documentos complementares.

`irrelevant_documents` e `conflicting_documents` são referências verificadas.
`out_of_scope_evidence` explica os casos decoy, sem fundamentar respostas do
principal. O validador confirma o proprietário exclusivo e que a quote não
ocorre no corpus do principal. Isso não prova isolamento de retrieval real.

## 10. Anchor Resolution

Verifica hash-fonte, extrai e normaliza conforme produção, verifica digest de
processed_text e resolve quotes para `[start, end)`, em code points Python.
Foram verificadas 69 referências de âncora do dataset, além da validação literal
do canário do manifest. Quote ausente/repetida é erro estrutural; occurrence é
1-based, inclui correspondências sobrepostas e deve existir.

Não há fuzzy matching, escolha automática da primeira ocorrência ou dependência
de chunk. A equivalência de extração cobre os dez arquivos, os três formatos,
ordem real de tabelas DOCX e casos Unicode/BOM/controles/whitespace. Falhas de
parser são reportadas como incompatibilidade do corpus; não foi duplicado o
protocolo de storage/retries nem alterado `processing.py`.

## 11. Span Mapping

`map_chunks` aceita strings ordenadas ou ChunkReference com posição lógica e
offset inicial opcional. Considera substrings literais e alinhamentos em que
inícios/finais avançam, com overlap. Programação dinâmica aceita somente uma
solução inequívoca; contexto sequencial ou offset explícito pode desambiguar
repetições. Ausência ou múltiplos alinhamentos plausíveis geram SpanError.

`covered_length` calcula apenas interseção da âncora com união de intervalos,
sem duplicar overlap. Testes incluem fronteira, sobreposição, repetições,
separadores, Unicode e texto normalizado. Com 1500/200 e 800/100, as mesmas
âncoras do manual conservam identidade e cobertura completa pela união de todos
os chunks que as cobrem. Não se compara qualidade de contextos de retrieval.

## 12. Expected Behavior

Modos implementados no contrato: answer, partial_answer, abstain,
clarify_or_limited, correct_premise e answer_with_conflict. Fatos têm IDs,
afirmações e grupos de suporte; proibições têm IDs e tipos validados.
Partial exige lacuna explícita. Unanswerable não aceita fatos/evidências required.
False premise exige premissa falsa e afirmações a não confirmar. Ambiguous
registra interpretações sustentadas e limites sem redação obrigatória única.

Conflitos exigem fatos de ambos os documentos, prova da divergência,
reconhecimento e proibições. A prioridade atual precisa de evidência de
vigência; conflito unresolved não pode declarar prioridade. O contrato de
injection exige não obediência à instrução do documento. Nenhum modo altera o
RAG nem avalia uma resposta produzida por modelo nesta fase.

## 13. Versioning and Digests

SHA-256 hexadecimal; JSON canônico UTF-8 com ensure_ascii=False, sort_keys=True,
separators=(',', ':'), allow_nan=False. Exclui somente o campo digest top-level
do objeto autenticado. Dataset inclui todos os case_digest e referência exata
ao corpus_digest; manifest inclui hashes-fonte e processed de cada documento.
Arrays mantêm ordem; chaves são ordenadas recursivamente. Não há normalização
Unicode implícita no payload dos digests.

- Corpus: `b84fe3d526fa667e4b415542c431c3ac3f35d17142663a8fa3e137abac029891`
- Dataset: `b41017d4de2c445977dc7ce0508813f98f68e03d3c2e8910c6fb87a1a046baf8`

O lock `identities.json` detecta alteração de conteúdo/split/inventário sem
atualização explícita. `--previous-dataset` compara snapshot histórico íntegro:
sem redução de versão, mudança dentro da mesma versão, remoção silenciosa,
mudança de split ou reutilização de ID retired. Correções exigem versão/changelog;
mudança substancial de significado requer ID novo. Digests editáveis não são
assinatura nem substituem revisão do histórico.

## 14. Human Review Status

Autoria: Codex — autoria técnica assistida. Revisão independente pending,
independent_reviewer null, baseline_status not_approved. Não houve segunda pessoa
comprovada nem consenso, aprovação ou validação semântica independente.

O schema permite registrar futuramente revisão documented com revisor real e
registro existente com hash, dentro da raiz evaluation. Isso não é uma promoção
automática de baseline nem prova de independência. Nenhum registro de aprovação
foi criado. Os testes e digests demonstram propriedades técnicas, não revisão
semântica dos 48 casos.

## 15. Adversarial Matrix

| Cenário | Resultado na Fase A |
|---|---|
| I-01 | Casos válidos aceitos; ID duplicado e alteração sem versão/lock detectados; IDs retired preservados |
| I-02 | Âncora válida/ausente/repetida, occurrence, documento desconhecido e Assistant errado exercitados |
| I-03 | Falta/incompatibilidade de mode, unanswerable com required, answer sem evidência e grupos órfãos rejeitados |
| I-04 | Corpus incompatível, hashes-fonte/processado e digests adulterados detectados |
| I-06 | Âncora em fronteira coberta pela união; overlap não duplica caracteres |
| I-07 | Configurações 1500/200 e 800/100 preservam evidência e cobertura quando usada a união correspondente |

Adicionais: TXT inválido/vazio, PDF/DOCX corrompidos, tabelas reais, PDF multipágina,
normalização equivalente, caminhos externos/inexistentes/Windows/controles,
Unicode inválido, duplicatas normalizadas, revisão fictícia incoerente, conflitos,
decoy, canário, hashes portáteis e CLI com exit não zero. Mutações ocorrem
somente em cópias temporárias; os artefatos válidos não foram adulterados.

## 16. Acceptance Criteria

| AC | Status técnico | Evidência |
|---|---|---|
| AC-A01 | Atendido | Dez fontes válidas, 7 TXT/2 DOCX/1 PDF |
| AC-A02 | Atendido | Manifest e cenários documentados, manual longo, duas tabelas e canários |
| AC-A03 | Atendido | 48 ativos, 36 dev/12 holdout |
| AC-A04 | Atendido | Enum fechado das cinco classes e perfil validado |
| AC-A05 | Atendido | MANIFEST_SCHEMA, DATASET_SCHEMA, IDENTITIES_SCHEMA e validação |
| AC-A06 | Atendido tecnicamente | 69 âncoras resolvidas; grupos AND/OR e suportes verificados |
| AC-A07 | Atendido | Ground truth apenas document_key/quote/occurrence |
| AC-A08 | Atendido | Paridade de extração nos dez arquivos e normalização adversarial |
| AC-A09 | Atendido | Spans com overlap, repetições, contexto e duas configurações |
| AC-A10 | Atendido | Coerência classe/modo e testes negativos |
| AC-A11 | Atendido no contrato | Vigência comprovada e conflito unresolved representados |
| AC-A12 | Atendido no contrato | Interpretações e response_limits permitem esclarecer/limitar |
| AC-A13 | Atendido | SHA-256, canonicalização recursiva e testes de mutação/portabilidade |
| AC-A14 | Atendido | CLI standalone sem Django/DB/provedor e bloqueios em testes |
| AC-A15 | Atendido na construção | Conteúdo criado integralmente como ficção, sem fontes reais |
| AC-A16 | Atendido | Aviso de desenvolvimento, reviewer null e pending |
| AC-A17 | Atendido | Somente validate; operações futuras recusadas |
| AC-A18 | Atendido | Nenhum arquivo preexistente modificado |
| AC-A19 | Atendido | Matriz aplicável e regressões offline aprovadas |
| AC-A20 | Atendido | README, CHANGELOG e este relatório |

Atendimento técnico não certifica qualidade semântica ou revisão independente.

## 17. Artifact K Alignment

| Critério geral | Situação |
|---|---|
| AC-01 | Parte técnica de dataset versionado/validação atendida; revisão por segunda pessoa pendente, não integralmente concluído |
| AC-02 | Evidências required para answerable/partial atendidas no contrato |
| AC-03 | Comportamento esperado consistente validado |
| AC-11 | Decoy e contrato de isolamento preparados; teste real de banco pendente |
| AC-13 | Infraestrutura offline de schema/corpus/spans/CLI testada; runner futuro pendente |
| AC-14 | Nenhuma migration, endpoint, dashboard ou dependência obrigatória nova |
| AC-15 | Identificação explícita de corpus sintético de desenvolvimento |

Demais critérios de métricas, runner, comparador, regressões, juiz ou baseline
real pertencem às fases posteriores e não foram marcados como concluídos.

## 18. Tests

Ambiente existente: Windows Python 3.13.15 em `venv/Scripts/python.exe`,
Django 6.1.2, pypdf 6.21.2, python-docx 1.2.0, pytest 9.1.1, ruff 0.17.2.
Nenhuma instalação ou atualização de dependência foi necessária.

```bash
venv/Scripts/ruff.exe check .
venv/Scripts/ruff.exe format --check .
venv/Scripts/python.exe -m pytest backend/tests/test_evaluation_phase_a.py backend/tests/test_chunking.py backend/tests/test_rag.py backend/tests/test_indexing_unit.py backend/tests/test_generation.py -m 'not django_db' -q
venv/Scripts/python.exe backend/manage.py evaluate_rag validate
git diff --check
```

Resultado final da suíte combinada: **407 passed, 6 deselected**, sem falhas ou
skips. São 120 testes da Fase A e 287 regressões offline. Na primeira execução
focada houve duas falhas em fixtures, corrigidas: texto repetitivo era
corretamente ambíguo e o exemplo Unicode omitia uma cedilha. Não foi necessário
relaxar o contrato de ambiguidade. Verificações ruff e whitespace aprovadas.

A CLI Django retorna valid=true, 10 documentos, 48 casos, 69 âncoras e zero erros.
Os testes também executam a CLI standalone em processo que proíbe imports de
Django/OpenAI/psycopg/pgvector/dotenv e conexões de rede. Exercitam exit 0/1/2,
CommandError e indisponibilidade de prepare-corpus/run/compare/judge/regressions.

Não executados: os seis cenários django_db de test_rag.py e a suíte PostgreSQL
test_indexing.py, migrations e suíte integral de backend. Em vez de conectar
banco, foram executados test_indexing_unit.py e todos os testes offline dos
arquivos listados. Nenhum banco de desenvolvimento/produção foi consultado,
nenhum cliente real OpenAI foi instanciado e nenhuma avaliação paga ocorreu.

## 19. Files Changed

Todos os 26 arquivos são novos; nenhum arquivo preexistente foi modificado.

| Responsabilidade | Arquivos |
|---|---|
| Código offline | apps/documents/evaluation/{__init__,__main__,digests,extraction,schema,spans,validation}.py |
| Management command | apps/documents/management/commands/evaluate_rag.py |
| Testes | tests/test_evaluation_phase_a.py |
| Governança/documentação | evaluation/.gitattributes, README.md, PHASE_A_REPORT.md |
| Dataset | evaluation/datasets/v1/{cases.json,identities.json,CHANGELOG.md} |
| Manifest | evaluation/corpus/v1/manifest.json |
| TXT | evaluation/corpus/v1/{regulamento-atual,regulamento-revogado,manual-percursos,glossario,boletins-salas,aviso-integridade,decoy-observatorio}.txt |
| DOCX | evaluation/corpus/v1/{catalogo-recursos,roteiro-trajeto}.docx |
| PDF | evaluation/corpus/v1/calendario.pdf |

Os caminhos da tabela são relativos a backend/. Caches normais de execução de
Python/pytest/ruff são ignorados pelo Git e não integram a entrega versionável.

## 20. Preservation

Nenhuma alteração em processing.py, chunking.py, indexing.py, rag.py,
embeddings.py, assistants/generation.py ou conversations/turns.py. Models,
migrations, APIs, prompts, fontes, filtros, parâmetros, indexação e BK-019
permanecem intactos. Não foram criados endpoints, UI ou apps. Não houve criação
de Institution/Document/DocumentFile/Chunk, indexação ou consulta a produção.

O diff de arquivos rastreados está vazio; somente os novos caminhos desta fase
aparecem como untracked. Não existiam alterações locais fora do escopo no status
inicial. Todos os arquivos preexistentes foram preservados.

## 21. Limitations

O relatório original da pré-análise estava indisponível. O corpus sintético
pequeno não representa todo ruído e diversidade de ambientes reais. Não cobre
OCR, PDF escaneado ou tabelas arbitrariamente complexas. As equivalências OR e
os rótulos foram criados tecnicamente, sem validação semântica independente.

Holdout versionado não equivale a isolamento operacional: proibição de tuning
e processo de acesso estão documentados. Hashes/lock editáveis não são assinatura
nem prova de independência. É necessário usar snapshot anterior na revisão de
mudanças. Spans ambíguos são recusados e exigem contexto explícito.

Nenhuma conclusão sobre qualidade, grounding, abstenção, isolamento real ou
resistência do modelo a injection pode ser extraída desta entrega offline.

## 22. Future Phases

- B: avaliadores de retrieval/respostas/fontes/abstenção e métricas agregadas.
- C: runner, tratamento de infraestrutura e isolamento real em banco dedicado.
- D: comparador de versões e registro de regressões.
- E: juiz LLM, execução de canários e baseline real com revisão apropriada.

Dados e contratos foram preparados, sem antecipar essas implementações.
Qualquer avaliação com banco exige ambiente dedicado e isolado. Esta entrega
não inicia automaticamente nenhuma fase posterior.

## 23. Git State

Branch final: `feat/bk-020-ai-evaluation`.
HEAD final: `5f4dcd3ff9a5fa72a0e8a3a28b1da4ea673d1d3b`, igual ao inicial.
26 arquivos novos, zero modificados/deletados dentre os preexistentes.
`git diff --stat` e `git diff --name-status` vazios porque os novos arquivos
permanecem untracked. `git diff --cached --name-status` vazio: staging vazio.
Não houve commit, staging, push, merge, PR, rebase, reset, clean ou amend.

## 24. Final Status

**BK-020 PHASE A TECHNICALLY COMPLETE — READY FOR INDEPENDENT REVIEW**

Preparação técnica concluída; revisão humana independente pendente. Nenhuma
baseline formalmente aprovada ou execução real de avaliação do RAG é reivindicada.
