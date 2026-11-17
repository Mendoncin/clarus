# BK-020 — Fase D: comparação offline e candidatos a regressão

Implementa exclusivamente T09/T10 (Alternativa A). Comparabilidade técnica,
diferença observada, regressão confirmada e severidade são conceitos separados.
O artefato não certifica qualidade, não aprova candidates e não aprova baselines.
Não executa banco, RAG, indexação, extração ou OpenAI.

## Proveniência e situação da revisão D.1

D-15, D-17, D-18, D-19, PD-00–PD-08 e PD-11–PD-14 permanecem aprovadas:
**Decisão de produto aprovada no histórico do projeto; registro técnico consolidado
nesta documentação.** A autoridade deriva da conversa do projeto e do briefing
fornecido pelo proprietário. Não constitui assinatura independente, ata ou
aprovação humana armazenada no repositório, certificação externa ou baseline
revisada. Documentos originais de aprovação não foram localizados/versionados;
não se inventam links, assinaturas, datas ou aprovadores.

A revisão independente da implementação original concluiu **CHANGES REQUIRED**:
F-01 (HIGH), F-02/F-03 (MEDIUM), F-04/F-05 (LOW), F-06 (INFO). O relatório integral
não foi localizado nesta working tree; reproduziram-se os elementos P6b/P1/P13b/X3
descritos no briefing. D.1 trata esses findings sem aprovar retrospectivamente a
Fase D. A nova revisão independente permanece pendente; evidências e resultados
estão em [PHASE_D1_REPORT.md](PHASE_D1_REPORT.md).

PD-09 e PD-10 **não foram aprovadas para a Fase D** e permanecem reservadas à Fase E.
Não há implementação provisória, registry, assinatura, cadastro de autoridade ou
workflow de aprovação. Não se alterou a nomenclatura pública da comparabilidade.

## Situação da revisão D.2

A segunda revisão, conforme o briefing do proprietário, confirmou F-01–F-06
resolvidos e apresentou **CHANGES REQUIRED — F-07 HIGH**, com F-08 (LOW) e F-09
(INFO). O relatório integral não foi localizado; aplicam-se as reproduções e
instruções fornecidas, sem inventar acesso, assinatura ou aprovação independente.
A remediação D.2 e sua verificação estão em [PHASE_D2_REPORT.md](PHASE_D2_REPORT.md).
A nova revisão independente permanece pendente. As decisões ratificadas continuam
vigentes, sem novo threshold, categoria pública ou funcionalidade da Fase E.

## Autoridade e reconciliação

Prevalecem o briefing autorizado e D-15/D-17/D-18/D-19, seguidos das PD-00–08 e
PD-11–14 ratificadas. PD-09/10 não foram aprovadas: pertencem à Fase E.
A busca no repositório, documentação e `.claude` não localizou o relatório integral
da pré-análise específica da Fase D nem o Artefato F integral. Não se afirma
consulta a esses documentos; aplicam-se as decisões fornecidas pelo proprietário.
Não foi encontrado AGENTS.md aplicável. As referências históricas nas Fases B/C
não substituem as decisões atuais.

A inspeção do código efetivo identificou:

| Evidência | Campo real de run/1 | Uso e limite |
|---|---|---|
| Fonte original | `corpus.documents[].document_key/sha256` | Mapa por documento, nunca apenas corpus_digest |
| Texto processado | `corpus.documents[].processed_text_sha256` | Identidade do texto usado, sem copiar o texto |
| Corroboração do índice | `index.files[key].sha256/processed_text_sha256` | Se contradiz o manifest, input recusado |
| Índice | `chunker_digest`, `embedding_model/dimensions`, `chunk_texts_digest`, `document_index_digests_observed` | Mudanças podem constituir o objeto experimental |
| Configuração | `pipeline` | Retrieval, prompt, geração e configurações não classificadas |
| Identidade do caso | `cases[].case_id/case_digest` | Exige ambas para pareamento |
| Seleção | `selection.split/selected_case_ids` | `all` não informa o split de cada resultado |
| Estado | `status`, `operation`, `cases[].outcome` | Complete é necessário; falhas não viram zeros |
| Código | `code.commit/dirty` | Mesmo commit limpo é evidência de identidade de código; commit distinto não prova equivalência |
| Validação | `validation.valid/anchors_verified` | Validade e contagem não são atestados individuais de revalidação |
| Métricas | `cases[].evaluation` | `computed`, N/A, inconclusivo, revisão pendente, inválido |
| Retries e custo | `cases[].attempts[].provider_calls` | Custo operacional da run, nunca novas repetições |
| Isolamento | `cases[].incidents`, `attempts[].incidents`, `operation_error.incident` | Inclusive runs excluídas e preflight sem caso |

O contrato run/1 permanece integralmente inalterado. Não há adapter que acrescente
hashes, atestados ou versões fictícias. Relatórios iniciais legítimos contendo
somente schema/run_id/status são aceitos como checkpoints excluídos.

## D-15, D-17, D-18 e D-19

D-15: runs e comparações ad hoc ficam fora do repositório. Nenhuma aprovação,
publicação, staging ou versionamento automático de baseline existe.

D-17: a identidade da fonte é o mapa `document_key -> sha256`. Mudança confirmada
nesse mapa gera INVALID. Diferença isolada no corpus_digest ou variant_digest não
invalida a fonte. Ausência dos hashes gera UNVERIFIED. Texto processado diferente
sob fontes iguais exige prova individual de revalidação de âncoras nos dois lados.

D-18: somente runs `complete`, da operação `run` e do split selecionado contam.
IDs duplicados contam uma vez. Uma run compartilhada fica excluída do lado
candidate, com motivo explícito; não são duas observações independentes. Retries,
cópias de arquivos e tentativas de provider não aumentam a amostra. Experimentos
`prompt`, `generation`, `end_to_end` e declarações contraditórias exigem 3+3.
Mudança de retrieval consistente exige uma run elegível por lado; não se cria uma
exigência arbitrária de três. Mudanças de índice/ingestão com geração fixa não são
reclassificadas silenciosamente como mudanças de configuração de geração.

D-19 preserva as cinco categorias documentais: **Bloqueante, Relevante, Menor,
Neutra, Inconclusiva**. Elas não são um classificador automático. Um sinal de piora
não confirma regressão. Uma severidade proposta também não equivale à severidade
formalmente atribuída pelo responsável pelo produto. Nesta fase não há mecanismo
para propor/persistir adjudicação: `severity=null`, `reviewer=null`, revisão
`pending`, `confirmed_regression=false`. Regressões materialmente relevantes e
severidades materiais dependem de revisão humana autorizada. Não há thresholds
aprovados; nenhum foi introduzido.

## Decisões de produto

| PD | Aplicação |
|---|---|
| 00 | Decisões anteriores e categorias documentadas; sem severidade material automática |
| 01 | Tipo declarado obrigatório, confronto com manifests, contradições e 3+3 |
| 02 | Recebidas/elegíveis/excluídas, motivos e IDs; retries não são runs |
| 03 | População divergente bloqueia conclusão global; interseção descritiva preservada |
| 04 | Par case_id+case_digest; índice/chunking/embeddings podem variar |
| 05 | LIMITED exige prova individual; contagens e spans aparentes são insuficientes |
| 06 | Valores por run, média/mínimo/máximo e delta; nenhuma inferência estatística |
| 07 | Dimensões independentes; sem score ou compensação |
| 08 | Candidatos pendentes, humano necessário, severidade/revisor nulos |
| 09 | **Adiada**, sem cadastro/aprovação de baselines |
| 10 | **Adiada**, sem assinatura/publicação/versionamento automático |
| 11 | Candidatos no próprio artefato; sem ledger ou persistência separada |
| 12 | comparison/1 fechado, validado, identidade analítica determinística |
| 13 | Dev padrão; holdout explícito com finalidade e aviso |
| 14 | Dirty bloqueia conclusão; commits diferentes exigem evidência do avaliador |

## Arquitetura e API

| Arquivo | Responsabilidade |
|---|---|
| `apps/documents/evaluation/comparison.py` | Validação do run/1 consumido, comparação pura e sanitização por projeção |
| `apps/documents/evaluation/comparison_schema.py` | JSON Schema draft 2020-12 e validador puro dos keywords utilizados |
| `apps/documents/evaluation/comparison_io.py` | Leitura limitada, envelope UTC, validação final e publicação atômica |
| `apps/documents/management/commands/evaluate_rag.py` | Orquestração de compare, antes do import lazy do runner |

`compare_runs(baseline, candidate, change_type=..., split="dev", purpose=None)`
recebe listas de relatórios JSON já carregados. Retorna schema, analysis_digest e
analysis. Não tem imports de Django, modelos, RAG ou providers. Não altera inputs.
O leitor valida novamente a estrutura efetivamente consumida; campos opcionais
ausentes geram lacunas explícitas. Campos desconhecidos não se tornam evidência.

## Interface

Exemplo sintético, com relatórios já existentes em diretório privado:

```bash
python backend/manage.py evaluate_rag compare \
  --baseline /private/eval/base-1.json \
  --candidate /private/eval/candidate-1.json \
  --change-type retrieval \
  --output /private/eval/comparison-1.json \
  --settings=config.settings.test
```

Repita `--baseline` e `--candidate` para cada run independente. Para geração:

```bash
python backend/manage.py evaluate_rag compare \
  --baseline /private/eval/b1.json --baseline /private/eval/b2.json \
  --baseline /private/eval/b3.json \
  --candidate /private/eval/c1.json --candidate /private/eval/c2.json \
  --candidate /private/eval/c3.json \
  --change-type generation --output /private/eval/generation-comparison.json \
  --settings=config.settings.test
```

Os tipos são `ingestion`, `index`, `retrieval`, `prompt`, `generation`,
`end_to_end`. `--report` pode substituir `--output`, mas não ser usado junto.
Sem destino, usa diretório privado temporário `clarus-ai-comparisons` com nome
baseado na identidade analítica. O arquivo deve ser novo: repetição idêntica não
sobrescreve o anterior; escolha outro caminho explícito.

Holdout requer `--split holdout --purpose audit` (ou `release_review`, `research`).
A finalidade é um enum metodológico, não uma aprovação humana. O aviso registra
que cinco casos holdout compartilham evidências obrigatórias com dev; não há
independência completa nem tuning automático. Splits e ground truth não mudam.
`--split all` continua disponível para a Fase C, mas é recusado por compare:
run/1 não permite recuperar o split individual sem buscar um dataset externo.

JSON inválido, chaves duplicadas, tipos errados, NaN/Infinity/overflow, identidades
inconsistentes, schemas incompatíveis, arquivos não regulares, tamanho superior a
32 MiB por input, paths repetidos e conflitos de conteúdo para um mesmo run_id
são recusados. Erros de argumentos/leitura/escrita retornam exit code não zero.
Uma comparação executada com resultado inconclusivo retorna zero e preserva o
artefato honesto; inconclusividade não é falha de execução. Não exige max-tokens,
PostgreSQL disponível, corpus na máquina ou acesso à rede.

`validate`, `prepare-corpus` e `run` preservam seus fluxos anteriores.

## Comparabilidade e lacunas efetivas

| Estado | Condição |
|---|---|
| VALID_CONTROLLED | Exatamente um grupo experimental demonstravelmente alterado, demais verificações suficientes |
| VALID_END_TO_END | Mais de um grupo alterado com verificações suficientes; sem causalidade isolada |
| LIMITED | Reservado exclusivamente à condição PD-05 com prova de revalidação nos dois lados |
| INVALID | Alteração confirmada dos hashes-fonte por documento |
| UNVERIFIED | Evidências ausentes, contradições ou processamento diferente sem prova adequada |

Sem mudança de grupo demonstrada, o comparador registra
`no_experimental_group_change_demonstrated` e UNVERIFIED; não inventa um
experimento controlado. Deltas zero de runs idênticas continuam disponíveis.
A comparabilidade técnica fica separada dos impedimentos de conclusão global.

**LIMITED não é alcançável com a evidência atualmente disponível em run/1.**
`anchors_verified`, spans, diagnósticos de grupos, quantidade de documentos,
`complete` e `validation.valid` não vinculam individualmente a identidade estável
da âncora à validação nos textos processados dos dois lados. Não há campos
contratuais contendo esse atestado. Campos extras como `anchor_revalidation`
inventados pelo operador não são aceitos como prova. A implementação retorna
UNVERIFIED quando o texto muda. Um teste positivo de LIMITED não é executável
sobre run/1 atual sem fabricar evidência; testes negativos cobrem essa lacuna.

**Commits distintos não são INVALID por esse motivo.** A Fase C registra commit
e dirty, mas não versão/digest dos módulos avaliadores nem configuração versionada
das métricas. Chaves iguais não provam semântica igual. Sem identidade verificável
que una commits, retorna UNVERIFIED e deltas descritivos. Metadados extras
`evaluator.compatible=true` não autorizam equivalência. O ramo positivo entre
commits distintos não pode ser comprovado pelo contrato atual. Mesmo commit limpo,
mesmo schema e configurações inspecionadas fornecem a identidade disponível;
nenhuma autenticação criptográfica do relatório é afirmada.

Qualquer run recebida com dirty=true bloqueia conclusão de qualidade, inclusive
quando excluída das repetições. Dirty desconhecido em run elegível também bloqueia.
Configurações divergentes dentro do mesmo lado, configuração não classificada
alterada e modelo observado diferente do configurado são limitações explícitas.

## Populações, métricas e repetições

A população vem dos resultados selecionados da run, não dos 48 casos nominais.
Registra IDs de cada lado, interseção compatível, exclusivos, digests divergentes,
resultados não avaliados e inventário por run. Dataset distinto ou população
variável bloqueia conclusão global, sem usar LIMITED como catch-all.

Cada métrica usa a interseção de casos elegíveis em **todas** as repetições dos
dois lados. Isso evita médias sobre denominadores diferentes. Caso com digest
divergente não entra em nenhum par. N/A, inconclusivo, revisão pendente, ausência,
incidente de contrato e falha de infraestrutura não viram zero semântico. Os
motivos de exclusão por métrica/run/caso permanecem no artefato.

As observações por caso mantêm run_id, lado, status, valor, numerador e denominador
quando fornecidos. Cada run tem macro média dos casos válidos da população fixa
da métrica; cada lado informa esses valores individuais, média entre runs,
mínimo, máximo e quantidade de observações. Delta = candidate - baseline, sem
arredondamento prematuro. Populações distintas por métrica ficam identificadas;
não são somadas em score. Doc-precision com denominadores diferentes é excluída
conservadoramente, mesmo quando cada razão isolada é computada.

Retrieval: Hit@5, MRR@20. Contexto: Required-coverage@ctx, Full-coverage@ctx,
selection loss. Fontes: doc-precision e rastreabilidade/correspondência.
Groundedness: estados semânticos pendentes, checks literais e disponibilidade
contextual por fato; identificadores de fatos/canários são representados por hash,
sem copiar `matches` ou literais. Answerability: sinais determinísticos de
abstenção, contrato canônico, respostas/recusas indevidas e estado semântico.
Operação: latência, tokens estimados, tokens observados e falhas de infraestrutura.

Custos dos attempts são observações **da run**. Tokens observados exigem usage
presente em todos os calls daquela observação; falta não vira zero nem estimativa.
Custo estimado fica em métrica separada. Latência inclui o tempo da run/caso com
retries. Respostas e resultados intermediários dos retries não viram amostras.

Faixas min/max são apenas descritivas: não são intervalos de confiança; sua
sobreposição ou ausência não demonstra significância, regressão ou equivalência.
Não há teste estatístico, ponderação, ranking único, compensação ou threshold.

A regra focalizada vale para **retrieval, index e ingestion**: com 1+1, somente
retrieval/contexto admitem direção favorável/desfavorável conforme as demais
verificações. Groundedness, answerability e as demais dimensões permanecem
`noncausal_observation_only`, preservando números e deltas sem candidatos métricos
de geração ou melhorias interpretadas nessas dimensões. A regra central é
`metric_interpretation_allowed`; em D.2 ela recebe o contexto completo e devolve
allowed, razões e contagens, compartilhados por caso, resumo e criação de
candidatos. Prompt/generation/end_to_end continuam exigindo 3+3 e contradições
continuam inconclusivas mesmo após seis runs. Três repetições são uma condição
necessária quando aprovada, não prova automática de causalidade ou qualidade.
Verificações literais não adjudicam semântica em nenhum tipo de experimento.

Sob **INVALID**, todas as dimensões métricas são exclusivamente descritivas:
valores, deltas e diferenças observadas permanecem, mas não são criados candidatos
métricos nem entradas de improvements. Diferenças não nulas usam `observed_change`.
Incidentes de isolamento/erros operacionais e de contrato continuam visíveis.
INVALID mantém seu significado e sua nomenclatura pública.

## Elegibilidade de interpretação D.2 — F-07/F-08

Registrar um blocker global não autoriza construir uma interpretação da mesma
evidência. A política central recebe tipo declarado, dimensão, comparabilidade
com grupos observados/contradições e identidade do avaliador, contagens das runs
**elegíveis** e limitações de corpus, código, configuração e população já
calculadas. Não usa quantidade de arquivos/attempts como quantidade de runs.

A decisão governa direções por caso e agregadas, observed_changes, melhorias e
candidatos métricos T10. Uma dimensão suprimida conserva valores, estatísticas e
deltas; diferença não nula usa observed_change, igualdade usa unchanged e ausência
usa not_comparable. Não há favorable/unfavorable, melhoria interpretada ou T10
métrico onde a interpretação não é elegível.

| Contexto | Retrieval/contexto | Demais dimensões, incluindo groundedness/answerability |
|---|---|---|
| retrieval/index/ingestion coerentes | 1+1, sujeitas às demais evidências | Descritivas em qualquer número de runs |
| generation/prompt/end_to_end coerentes | Guardas já aprovadas; falta de runs de geração não as bloqueia isoladamente | 3+3 e demais evidências obrigatórias |
| Declaração contraditória | Sem causalidade isolada; dependem das evidências da própria dimensão | Suprimidas mesmo com 3+3 |
| INVALID / avaliador não verificado / dirty / população incompatível / demais lacunas impeditivas | Sem interpretação permitida pela limitação | Sem interpretação permitida pela limitação |

A conclusão global mantém 3+3 e contradições conforme D-18/PD-01. A política por
dimensão não transforma um experimento de geração 1+1 em experimento aprovado de
retrieval, nem reduz o mínimo para geração. Controles válidos 3+3 continuam
permitindo sinais determinísticos/literais pendentes de revisão, sem julgar
semântica ou atribuir severidade. Um ingestion com texto diferente e sem prova de
âncoras continua sem evidência suficiente; os deltas comuns permanecem descritivos.

`interpretation_eligibility` é diagnóstico opcional em metric e case do schema
comparison/1, com allowed, reasons, required_baseline_runs,
required_candidate_runs, actual_baseline_runs, actual_candidate_runs. O produtor
D.2 o fornece; nenhum estado público foi criado ou renomeado. Casos excluídos
mantêm seus motivos nos campos existentes; sem observações válidas, a métrica
registra missing_observation e não inventa unidade comparável.

A serialização reaplica **a mesma política**, usando o contexto da análise, e
recusa direção, melhoria, candidato ou diagnóstico que a contradiga. Não remove
candidatos silenciosamente. Artefatos anteriores sem o atributo opcional mantêm
schema compatível, mas interpretações indevidas não são autorizadas pelo writer
só porque o diagnóstico está ausente. Incidentes continuam no fluxo de auditoria
separado; seu blocker de revisão não é uma nova política de métrica.

O teste F-08 usa seis runs válidas e altera somente dirty em uma delas.
Comparability deve passar de VALID_CONTROLLED a UNVERIFIED, com avaliador
unverified. A mutação neutraliza somente clean em comparability: o teste falha
nesse campo mesmo com o blocker global received_run_has_dirty_code ainda ativo.
Isso evita uma aprovação falsa da cobertura por outra guarda redundante.

## Validação dos domínios D-08 em D.1

A validação pertence ao leitor da Fase D, sem modificar os avaliadores da Fase B.
Quando computed, Hit@5/Full-coverage@ctx exigem bool genuíno, sem aceitar 0/1 ou
strings. Required-coverage@ctx, MRR@20, doc_precision,
precision_on_judged_documents e judgment_coverage exigem números finitos em [0,1],
sem aceitar bool como número. Selection loss exige int genuíno não negativo;
float fracionário, bool, string, negativo e computed sem valor são recusados.

Numeradores/denominadores D-08 presentes devem ser inteiros não negativos;
numerador não pode superar denominador. Computed com denominador zero é inválido
para frações e booleanos. Selection loss é contagem: 0 perdido/0 elegível é
legítimo, permanece computado e entra no pareamento como contagem zero. Quando
fornecido, seu numerador deve corresponder à contagem e a contagem não pode
superar os elegíveis. Não se recalcula nem corrige a métrica recebida.

N/A/inconclusivo continuam sem valor numérico obrigatório, distintos de zero
computado; valor impossível gera ComparisonError e erro CLI identificável pelo
caminho estático da métrica. Não há clamp, preenchimento ou conversão silenciosa.
As fixtures antigas foram corrigidas para usar os tipos reais (bool e contagens);
os testes de faixas fracionárias usam MRR, sem enfraquecer a validação.

Selection loss mantém a direção original: menor é melhor. 1→3 é unfavorable,
3→1 é favorable, 2→2 é unchanged. X3 é exercitado em namespace descartável sobre
fixture VALID_CONTROLLED; a falha detectada é especificamente a inversão de
direção, sem depender de erro de schema, população ou repetição.

## comparison/1 e registro T10

O JSON Schema completo é `comparison_schema.SCHEMA`, fechado em cada objeto.
O validador puro verifica estrutura, tipos, enums, constantes, alternativas,
patterns, números finitos e propriedades; o writer verifica também o digest.
É exportável com `json.dumps(SCHEMA)` sem dependência externa ou referência remota.

Envelope:

- `report_schema`: `clarus.ai-evaluation.comparison/1`.
- `analysis_digest`: SHA-256 canônico de `analysis`.
- `comparison_id`: mesma identidade determinística.
- `created_at`: UTC, fora da identidade analítica.
- `analysis`: declaração/split/finalidade, runs, repetições, comparabilidade,
  populações, métricas, mudanças, melhorias, candidatos, isolamento, conclusão,
  revisão e limitações.

A análise é independente da ordem dos arquivos, chaves JSON e timestamps de
publicação. Arrays de resultados do run original não são reescritos. Paths dos
inputs não entram no artefato. O digest inclui os dados analíticos sanitizados,
não texto bruto ou caminhos locais.

Um candidato identifica caso (null em preflight), dimensão, métrica/contrato,
baseline/candidate, delta, IDs das runs, motivo, compatibilidade e evidência
sanitizada. Sempre permanece `pending`, `requires_human_review=true`,
`severity=null`, `reviewer=null`, `confirmed_regression=false`.
`confirmed_regressions=[]` e `quality_approval=null` são invariantes do schema.
`improvements` também são sinais descritivos, não melhorias confirmadas.

Incidentes reais de isolamento normalmente provocam **aborto seguro do runner**.
Assim, podem estar em runs aborted/incomplete ou ser excluídos pelo split e pela
elegibilidade. **Inventário de incidente não é equivalente a candidato T10.** A
preservação global D.1 não promete que todo incidente será candidato, severidade,
conclusão de qualidade ou alerta causal comparativo.

O inventário de isolamento examina **todas as runs recebidas e validadas**, sem
filtrar split/status/elegibilidade métrica. Inclui complete, incomplete, aborted,
all/holdout excluídos, attempts e preflight. Duplicatas coletadas por múltiplos
caminhos não multiplicam o incidente. Cada registro preserva run_id/lado/status e
acrescenta `declared_split`, `in_selected_population` e `exclusion_reasons`.
Esses três atributos são opcionais no schema comparison/1 para aceitar artefatos
anteriores; o produtor D.1 os fornece. `runs.*.received[].operation_outcome`, também
opcional, preserva o código de erro operacional sem copiar mensagens.

A elegibilidade continua definida por PD-02/03, sem incluir runs excluídas nos
pares, denominadores ou repetições. Incidentes fora da população são diagnósticos
de auditoria, exigem revisão e **não** geram candidatos de regressão da população
pareada. `new_on_candidate` indica ocorrência observada e não confirmação de
regressão; candidatos de isolamento exigem também pertencimento à população.
Sob INVALID, incidentes continuam visíveis e podem exigir revisão, enquanto
candidatos métricos permanecem proibidos. Não se acrescentaram resumos agregados
de incidentes que misturem contagens dentro e fora da população.

Referências/prosa não são copiadas; códigos conhecidos são preservados e códigos
desconhecidos são representados por digest. Falhas de índice não são rotuladas
como isolamento. Nenhum incidente recebe severidade automática. Não há ledger,
tickets ou regressions.json.

## Segurança e privacidade

Projeção explícita de métricas e identidades, sem cópia recursiva dos inputs.
Perguntas, respostas, prompt, chunks, contexto, matches de literais, canários,
headers, credenciais, stack traces e caminhos de corpus não entram na comparação.
O comparador não procura corpus implícito na máquina. IDs e document_keys são
tratados como metadados estáveis; o relatório não autentica a origem dos inputs.

Escrita fora do repositório, MEDIA_ROOT, STATIC_ROOT e componentes públicos
(media/public/static/staticfiles/www/wwwroot/htdocs/html). Recusa symlinks no
caminho do destino, arquivos existentes e destino igual a input. Usa temporário
privado (0600 quando suportado), flush/fsync e publicação via hard link exclusiva
atômica; um destino criado por outro writer não é substituído. Não há arquivo
final parcial. Falhas removem temporários. Em filesystem sem hard links, há erro
controlado e não se degrada para escrita insegura. Permissões/ACLs do diretório
privado devem ser adequadas no sistema operacional, inclusive Windows.

## Validação e dependências futuras

`tests/test_evaluation_phase_d.py` contém matriz D-01–D-40, dez mutações em memória,
testes do JSON Schema/CLI/escrita atômica/privacidade e integração com um relatório
JSON realmente serializado pelo runner da Fase C usando adapters sintéticos.
`tests/test_evaluation_phase_d1.py` acrescenta as reproduções e invariantes D.1,
seis mutações focalizadas (incluindo X3), validação dos domínios e compatibilidade
dos atributos opcionais. Nenhuma chamada paga ou baseline real é executada.
O relatório de implementação
`PHASE_D_REPORT.md` distingue testes executados, evidências documentais e ramos
positivos indisponíveis. A suíte completa com persistência depende de PostgreSQL;
o comparador puro não depende dele.

Continuam pendentes adjudicação semântica, revisão independente do ground truth,
calibração, amostras reais e limites metodológicos do corpus sintético. A Fase E
poderá deliberar contratos de evidência/versionamento de avaliadores, revisão
humana e processo de baselines; nenhum desses mecanismos foi antecipado aqui.


Os testes D.2 em `tests/test_evaluation_phase_d2.py` auditam os consumidores da
política no resultado completo e na CLI real. A matriz usa seis tipos, quatro
contagens, declarações representáveis coerentes/contraditórias, proveniência
válida/INVALID/não verificada e três sentidos de delta, inspecionando seis
dimensões. End-to-end aceita todos os grupos observados no contrato atual; não se
inventa uma contradição impossível nessa categoria. LIMITED positivo continua
indisponível no run/1 atual; testes de fronteira da política não são atestados de
âncoras nem relatórios reais LIMITED. Detalhes e limitações em PHASE_D2_REPORT.md.
