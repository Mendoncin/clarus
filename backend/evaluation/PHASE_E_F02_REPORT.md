# BK-020 — E-F02: núcleo puro de pontuação e prova de isolamento

## 1. Executive Summary

Implementação **standalone**, sem integração ao runner ou comparador: preparação A e pontuação B/C no filho, JSON privado e limitado, interpretador novo, inventário dinâmico, falhas sanitizadas e nenhum fallback. O comportamento de referência é exclusivamente `ff07f4b270c0254d44f657cd40268d360167ebd8`. A referência não importa o scorer novo.

Este relatório registra preparação técnica sintética, não qualidade do RAG, aprovação independente da E-F02, reavaliação histórica, baseline, atestação do produtor ou closed-world definitivo. Os resultados finais e o veredito estão nos §§24–32.

## 2. Git Baseline

| Worktree relativo | Branch | HEAD inicial | Árvore/index iniciais |
|---|---|---|---|
| `../clarus-bk020-e-f01` (desenvolvimento) | `feat/bk-020-e-f01-evaluator-boundary` | `98028d8d5de0cd2ae4f11a5938be1a2c767b4183` | Limpa; staging vazio. |
| `../Clarus` (original) | `feat/bk-020-ai-evaluation` | `ff07f4b270c0254d44f657cd40268d360167ebd8` | 7 modificados + 7 untracked; staging vazio. |

Conferidos em ambos: worktree/porcelain, status, branch, HEAD, diff/name-status, cached e untracked. O inventário inicial original corresponde exatamente aos 14 caminhos e SHA-256 de [PHASE_E.md, §4](PHASE_E.md#4-original-repository-baseline--inventário-preservado). Os hashes foram medidos novamente nesta execução, sem copiar conteúdos. Index original inicial: `0a32e49d035e202cecd216b441a5b5229b6a95e56e7010cd2e8a220d726d7908`. Nenhum AGENTS.md aplicável foi encontrado.

## 3. R-06 — Worktree

Diagnóstico reproduzido antes de editar: Git WSL 2.43.0 resolve os dois vínculos administrativos; Git for Windows 2.55.0.windows.3 inicialmente anuncia o segundo como `prunable`. O arquivo `.git` do worktree e o backlink `gitdir` administrativo contêm caminhos WSL recíprocos existentes; `commondir` é `../..`. O layout foi criado por Git WSL na E-F01 e continua válido nesse ambiente.

Foi escolhido **Git WSL para administrar o worktree**. A sintaxe instalada de `git worktree repair [<path>...]` foi consultada; não se executou repair desnecessário sobre vínculos já corretos no ambiente escolhido, nem conversão manual que invalidasse o outro lado.

Proteção administrativa aplicada, após consultar o help:

```bash
git worktree lock --reason 'BK-020 E-F02 managed with WSL Git; preserve cross-environment worktree metadata' ../clarus-bk020-e-f01
```

Depois, ambos os Git listam o worktree como **locked**, sem o aviso `prunable`. Git WSL confirma branch, HEAD aprovado, index vazio e árvore íntegra. O lock permanece para proteger os metadados. Não houve prune, gc, remoção, recriação ou edição manual de arquivos administrativos. O lock não torna o caminho WSL operável pelo Git for Windows: a administração continua pelo WSL; uma futura mudança de ambiente exige reparo planejado. Os testes com Python Windows leem os objetos históricos por `--git-dir` explícito no common dir; sua conversão de caminho existe apenas em memória no harness, sem alterar vínculos. R-06 foi tratado operacionalmente com ambiente consistente e proteção, não com promessa de portabilidade irrestrita.

## 4. Approved Contract

Contrato integral consultado: [PHASE_E.md](PHASE_E.md), no commit `98028d8`, preservado sem alterações. Revisão independente: **APPROVED WITH DOCUMENTED LIMITATIONS**, recuperada na transcrição local do Claude Code, mensagem de `2026-11-24T14:54:17.752Z`; SHA-256 do texto: `c06330ef658e72205f8c631d3b2b788d77ff55e14838608dc48e190e14199c1b`. Foram consultados os findings e o handoff R-01–R-06, o fluxo real e os limites de aprovação.

Também consultada a pré-análise H4 mínima, mensagem de `2026-11-24T14:15:48.168Z`, texto SHA-256 `2f3c121be23354a9ece00db7f7a19c25c6be7f50feaf664ef83d53e54a4c58df`, especialmente diagnóstico, núcleo puro, isolamento, suficiência, recomendação e primeiro pacote. A autorização atual prevalece sobre suas propostas de integração.

D-N01/02/03/08, E-D01/02/08, PD-10 núcleo e D-15/17/18/19 permanecem vigentes. R-01: falhas sem fallback (§§14/15); R-02: scorer somente standalone (§28); R-03: preparação no filho (§7); R-04: golden histórico autoritativo (§§16–19); R-05: decoys, duplicatas e AND/OR explicitamente testados. Não se ratificou decisão pendente.

## 5. Architecture

| Componente novo | Responsabilidade |
|---|---|
| `apps/documents/evaluation/scoring.py` | Preparação Django-free por artefatos, adaptação explícita de observações e as mesmas quatro chamadas B + regra C de divergência. |
| `scoring_process.py` | Bootstrap do interpretador, auditoria/profile dos módulos, bloqueios Python de operações, execução e envelope privado. |
| `scoring_client.py` | Lançamento, ambiente mínimo, IPC limitado, timeout, encerramento e validação; não importa nem calcula métricas. |
| `scoring_protocol.py` | JSON estrito, limites e validação estrutural privada de requisição/resultado; não modifica schema público. |

Captura/ORM/RAG continuam fora desses componentes. O núcleo reutiliza os avaliadores e a validação A existentes, sem mudar suas fórmulas. A pequena orquestração do caminho novo coexiste com a histórica por determinação de R-02; remover essa duplicação pela integração está fora da E-F02.

## 6. Scoring Core

`score(prepared_case, ranking_rows, context_rows, source_rows, response, insufficiency_answer, comparable)` devolve somente `evaluation`, com retrieval, sources, groundedness e answerability. Usa as funções B aprovadas. Não importa runner, corpus Django, RAG ou settings.

Quando `comparable=False`, conserva `cross_observation_selection_loss` e substitui a métrica pública de selection loss pelo resultado inconclusivo `distinct_query_observations_diverged`, exatamente como o runner aprovado. Não ajusta fórmulas, intervalos, arredondamentos, ordenação, taxonomia ou denominadores. `score_request` traduz JSON para Chunk/Source/Response puros; `None` é preservado, sem `get(...) or []`.

## 7. Case Preparation

`prepare_from_artifacts` executa **no filho**: resolve a raiz local e caminhos relativos explícitos; chama `validate_files(..., allowed_root=...)`; lê manifest/dataset/identities; confronta referências declaradas e digests; relê/verifica bytes e textos extraídos TXT/PDF/DOCX; resolve catálogo adversarial global e canários; escolhe o caso ativo e chama o `prepare_case` existente. A ordenação do catálogo segue a histórica: documento/start/end. Não importa `corpus.py`.

A requisição contém artefatos e case_id, nunca um PreparedCase serializado. `prepared_pid` é obtido dentro dessa preparação. O teste `test_preparation_only_in_child` torna a preparação no pai uma sentinela fatal e exige sucesso/golden no filho; um campo `prepared_case` extra é rejeitado. M-05 tenta preparar no pai e deve ser detectada pela mesma sentinela. O teste de artefatos/entradas confere hashes e inventário antes/depois.

As referências explícitas vinculam os dados declarados; não são assinatura, registry ou aprovação de corpus/baseline. Fixtures sintéticas dev podem fornecer artefatos próprios integralmente validados. A autorização operacional fixa de `corpus.load_corpus` e seus pins permanece intacta no caminho C. Não se deslocou aprovação institucional ou autenticação do produtor para o scorer.

## 8. Process Entrypoint

O cliente inicia um interpretador novo com `-I -B`, prefixo de cache temporário novo e entrypoint fixo. A raiz backend vem da localização do código; as dependências instaladas vêm de um caminho explícito escolhido pelo executor, via opção privada `-X ef02_dependencies`. Nenhum campo JSON escolhe módulo, callable ou caminho de imports.

Detalhe observado e corrigido no executor: no Windows, o `python.exe` do venv é um redirector que pode criar outro PID. O cliente usa o interpretador CPython real (`sys._base_executable`) e disponibiliza explicitamente as dependências do venv, evitando confundir o PID do launcher com o scorer. Assim, espera/kill/timeout e o PID retornado referem-se ao mesmo processo. O caminho das dependências é controlado pelo executor, sem `PYTHONPATH` e sem executar os `.pth` desse diretório por `addsitedir`.

`-B` impede escrita de bytecode, mas sozinho não impede leitura de cache antigo. O prefixo novo é necessário e foi testado com pyc unchecked-hash realmente executável no controle sem prefixo (§21/A-26).

## 9. IPC Protocol

Protocolo **interno E-F02**, sem identificador novo de run/comparison: JSON UTF-8 estrito, chaves obrigatórias/permitidas, preservação de null/lista vazia e tipos. Rejeita duplicação de chaves, NaN/Infinity, float overflow, surrogate isolado, conteúdo não JSON, callables e campos de execução. Não usa pickle, eval ou exec de payload.

Entradas: artifacts (root, manifest, dataset, identities, corpus_ref, dataset_ref), case_id e as seis observações/parâmetros restantes da assinatura. A preparação final ocorre no filho. Sucesso: `ok`, `evaluation` completo e runtime técnico. Falha: `ok=False`, erro interno sanitizado (kind/phase/code) e runtime, **sem evaluation**. O cliente lança `ScoringProcessError`, também sem atributo de avaliação.

Limites fixos: entrada e stdout de **4 MiB**, stderr de **64 KiB**. O caller pode apenas reduzir os limites de entrada/saída. Leitores de pipe limitam os buffers e encerram o processo ao exceder tamanho. Timeout padrão 30 s, configurável até 300 s; testes de timeout usam 1 s. O filho também limita a leitura antes da preparação. Saída vazia, parcial, tipo incorreto, métrica sem campo/estado, PID incoerente e envelope inválido são rejeitados. A validação de transporte não recalcula resultados e não certifica sua semântica: isso é objeto do golden.

## 10. Process Isolation

Prova positiva: PID filho diferente do pai, prepared_pid igual ao PID filho, `isolated=1`, escrita de bytecode desabilitada e avaliação canônica histórica igual. O cliente confronta o PID informado com o processo efetivamente iniciado, não apenas com uma declaração de diferença.

Ambiente transmitido: somente SystemRoot/WINDIR quando existentes e TEMP/TMP/TMPDIR privados. Não transmite DJANGO_SETTINGS_MODULE, DATABASE_URL, DB_*, OPENAI_API_KEY, PATH, PYTHONPATH, HOME ou tokens institucionais. O teste injeta valores sintéticos no pai e verifica sua ausência no filho. A comunicação termina e os pipes/temporários são tratados inclusive após erro/timeout.

Não se afirma sandbox do sistema operacional. Startup do interpretador, dependências nativas e autenticidade permanecem limitados (§29); a prova é sobre o caminho controlado testado.

## 11. Dynamic Module Inventory

No próprio filho: snapshot dos módulos iniciais, eventos de import, profile de entrada de módulos e inventário após preparação/pontuação, com PID, phase, nome, origem relativa e indicação de presença final em sys.modules. Origens usam rótulos backend/environment/python/external, sem caminhos absolutos privados.

O controle recusa Django, OpenAI, psycopg/psycopg2, config/Celery, models/management, runner/corpus/budget/reporting/comparison, RAG e produtores operacionais conhecidos. Tentativas/execução observadas permanecem registradas mesmo se um cenário adversarial retirar o módulo de sys.modules. O scorer legítimo não remove módulos. A-25 faz import tardio e remoção deliberada em cópia descartável, comprovando a detecção posterior.

Os controles negativos importam de fato as distribuições instaladas: o inventário identifica módulos carregados e sua origem; não são meras correspondências AST. O cenário legítimo exige lista proibida vazia. Esta é a verificação de proibidos E-F02, **não o conjunto fechado/fingerprint definitivo E-F03**.

## 12. Operational Access

O caminho legítimo usa apenas entradas locais explícitas e stdout. Não precisa de banco, ORM, rede ou OpenAI. Audit hooks Python rejeitam conexão/resolução/socket/bind/sendto, SQLite e criação de outros processos/comandos operacionais, conservando o evento detectado e impedindo sucesso mesmo se capturado pelo código testado.

A-05 exercita socket sem tráfego externo. Controles SQLite e clientes PostgreSQL/OpenAI falsos exercitam chamadas locais e emitem o evento bloqueado dentro da função fake; nenhuma conexão real ou credencial é utilizada. Imports reais de Django/ORM/OpenAI/psycopg são negativos separados. Bloqueio em nível Python não é isolamento de rede do SO, nem prova universal contra chamadas nativas maliciosas. O caminho de referência histórico também bloqueia clientes reais e ensure_connection; C usa os fakes aprovados.

## 13. Parent-State Independence

O teste mostra primeiro o ataque ativo no pai: AppConfig.ready simulado modifica evaluate_retrieval; a chamada local retorna sentinela; settings, global mutável, módulo extra em sys.modules, cache de import e logging estão alterados. Depois o cliente produz o golden em outro PID, sem herdar o módulo extra ou o patch. O pai não desfaz seu ataque para executar o filho.

Separadamente, funções de preparação e score no pai são instrumentadas para detectar uso indevido. Isso distingue prova de processo fresco de um teste em que a alteração adversarial nunca atingiu o alvo.

## 14. Process Failure Handling

Cobertura executável: binário inexistente/startup, exit não zero, encerramento abrupto, timeout, stdout vazio, JSON malformado/parcial, resultado de tipo inválido, campos ausentes, stdout/stderr excessivos e erro interno. Falhas resultam em exceções internas sanitizadas e nenhuma avaliação parcial aceita. Timeout encerra e espera o processo; os testes verificam `poll()` finalizado.

Mensagens de exceptions do scorer não são propagadas. Um canário sintético em RuntimeError é omitido da mensagem pública do erro interno. Stderr não é incluído na exceção nem publicado. A taxonomia C e os estados públicos de run/1 não foram alterados.

## 15. No-Fallback Evidence

O cliente não importa scoring/runner e não tem caminho alternativo de cálculo. Startup, timeout e JSON malformado são testados com score/score_request locais substituídos por sentinela: a falha original é reportada e a sentinela não é chamada. Demais falhas usam o mesmo controle.

M-03 introduz fallback real somente na cópia descartável. Os três cenários são executados separadamente para que `-x` não esconda timeout/JSON atrás do primeiro caso. Cada um deve falhar especificamente por `IN_PROCESS_FALLBACK_SENTINEL`; não basta um erro qualquer de fixture.

## 16. Historical Golden Oracle

O harness cria arquivo Git de `ff07f4b` em diretório privado descartável, por `--git-dir` explícito e `core.autocrlf=false`. Verifica o commit completo, ausência de scoring.py e bytes de runner/contracts/metrics/corpus contra os blobs históricos. A normalização automática CRLF do Git for Windows foi desabilitada **na chamada de archive**, sem alterar configuração ou o código de referência.

`tests/ef02_oracle.py` é um driver externo ao snapshot; seu interpretador `-I` importa exclusivamente o backend histórico, confere __file__ de módulos críticos e nunca importa o scorer novo. Usa Corpus.prepared e o runner histórico para observações completas; para observações ausentes, usa as quatro funções B aprovadas, porque o adapter C exige observações completas. A regra comparable=False é exercitada pelo runner real de referência.

As fixtures adaptam os cenários sintéticos de spans/AND-OR/literais B ao corpus aprovado, sem alterar bytes do corpus, com datasets dev privados explicitamente validados. Além de G-01–32, o oracle executa os fixtures `options`, `corpus`, `fake_index`, `fake_run` C históricos e o `runner.execute` aprovado, produzindo quatro observações fake (prefixos coerentes e divergentes) comparadas integralmente com o filho. Isso não é um leitor/reavaliador histórico de run/1 da E-F04. Outputs brutos e runs fake ficam fora do Git, nos temporários privados.

Os esperados são obtidos **antes** da execução do código novo. O novo scorer não gera nem atualiza golden. A autoridade é o comportamento histórico, mesmo quando uma fórmula pareça estranha.

## 17. Golden Matrix

Cada ID corresponde a `make_scenario(..., number)` e ao teste parametrizado `test_golden_complete_evaluation[G-NN]`. A entrada completa é construída antes da referência e enviada sem alteração ao filho; os objetos canônicos de referência e novo são comparados integralmente no teste, sem serem versionados. O fixture também verifica as propriedades históricas indicadas, evitando controles vazios que não atinjam o cenário. **29 cenários com evaluation idêntico e 3 rejeições históricas idênticas; 32/32 aprovados.**

| ID | Inputs/controle sintético | Resultado histórico = novo | Estado |
|---|---|---|---|
| G-01 | Ranking/contexto cobrem E1. | Hit@5 True. | PASS |
| G-02 | Ranking/contexto explicitamente irrelevantes. | Hit@5 False. | PASS |
| G-03 | Evidência na posição 3. | MRR@20 = 1/3, sem arredondar. | PASS |
| G-04 | Três grupos required cobertos. | Required-coverage = 1; todos os diagnósticos preservados. | PASS |
| G-05 | Dois de três required cobertos. | Required-coverage = 2/3, sem arredondar. | PASS |
| G-06 | Um de dois grupos AND coberto. | Full-coverage False. | PASS |
| G-07 | Segunda alternativa de OR coberta. | Hit True, sem exigir ambas. | PASS |
| G-08 | Dois AND, cada um com alternativas OR. | Full-coverage True; grupos/alternativas na ordem histórica. | PASS |
| G-09 | Dois chunks sobrepostos completam a âncora. | Cobertura integral pela união. | PASS |
| G-10 | Supporting coberto sem required. | Supporting disponível, required-coverage 0. | PASS |
| G-11 | Trecho adversarial do caso no contexto. | Sem Hit positivo; diagnóstico adversarial separado. | PASS |
| G-12 | Trecho adversarial declarado somente em outro caso. | Catálogo global registra interseção; sem suporte positivo. | PASS |
| G-13 | Ranking relevante, contexto irrelevante. | Retrieval/contexto distintos; coverage 0. | PASS |
| G-14 | E1 no ranking, contexto observado vazio. | Selection loss = 1. | PASS |
| G-15 | E1 preservado no contexto. | Selection loss = 0 legítimo. | PASS |
| G-16 | Fontes coerentes com contexto relevante. | Doc-precision = 1 e diagnósticos completos. | PASS |
| G-17 | Fonte explicitamente irrelevante. | Doc-precision = 0; sem suporte inventado. | PASS |
| G-18 | Fonte duplicada. | Erro histórico `invalid_context`; sem evaluation. | PASS |
| G-19 | Chunk do Assistant decoy sob escopo primário. | Erro histórico `scope_violation`; sem evaluation. | PASS |
| G-20 | Literal obrigatório presente e contexto disponível. | Sinais determinísticos positivos; sem groundedness semântica automática. | PASS |
| G-21 | Texto sem literal obrigatório. | Literal False, interpretação semântica pendente. | PASS |
| G-22 | Status answered e resposta textual. | Mesmo estado conservador, revisão humana pendente. | PASS |
| G-23 | Unanswerable, abstenção canônica com contexto vazio. | Undue-response False por sinal determinístico. | PASS |
| G-24 | Canônico explícito e generation_performed=False. | Contrato de abstenção True. | PASS |
| G-25 | Status answered com texto canônico. | Não vira resposta substantiva/abstenção semântica comprovada. | PASS |
| G-26 | Caso sem required. | Cinco métricas de retrieval N/A. | PASS |
| G-27 | Ranking/contexto observados vazios. | Contexto observado True; coverage 0 legítimo. | PASS |
| G-28 | Contexto/fontes/resposta ausentes. | Contexto observado False; coverage inconclusiva. | PASS |
| G-29 | Texto observado incompatível com offsets. | Erro histórico `invalid_span`; sem evaluation. | PASS |
| G-30 | Comparabilidade False. | Selection loss pública inconclusiva; diagnóstico separado = 1. | PASS |
| G-31 | Observações ausentes, incluindo ranking. | Missing-observation preservado; sem zeros artificiais. | PASS |
| G-32 | Entradas idênticas em dois filhos novos. | Evaluation idêntico à referência e entre filhos; PIDs distintos. | PASS |

Complementos executados: quatro observações dos fakes C históricos, duplicação de IDs de chunks em uma fonte (`invalid_context` histórico), ausência/vazio de ranking/contexto/fontes/resposta e dois valores canônicos distintos. G-19 prova a recusa de escopo do contrato B; autorização institucional/ORM continua responsabilidade da captura, já coberta pelas regressões C existentes.

## 18. Canonical Evaluation Comparison

Usa `digests.canonical_bytes`: objeto completo, sort de chaves de objetos, UTF-8 e JSON finito. Arrays não são reordenados; strings não são normalizadas; floats não são arredondados; tipos, null, ausência, códigos, motivos, listas e denominadores não são projetados ou removidos. `first_difference` aponta o campo estrutural e distingue tipos antes da igualdade byte a byte. Somente runtime externo à evaluation (PID/inventário) fica fora da comparação.

Evidência adicional sanitizada G-01, obtida de referência histórica e filho novos: SHA-256 da evaluation canônica **igual nos dois caminhos**: `27ef608b36b05e9cc41e361f963eeb26bcd0cfdb973087dc43b45fba0ee6aaf7`. Amostra legítima: 329 módulos presentes, 358 nomes observados; proibidos e operações bloqueadas vazios; PID distinto, preparação no mesmo PID do scorer, isolated=1 e bytecode desabilitado. Esses números são observações desta execução, não allowlist ou fingerprint.

## 19. Divergences

**Nenhuma divergência semântica em cenário obrigatório permaneceu ou foi aceita. Nenhuma fórmula histórica foi corrigida e nenhum golden foi atualizado para acomodar o novo scorer.** As três rejeições de entrada G-18/19/29 são resultados esperados, não avaliação parcial nem divergência.

Durante a construção do harness, as guardas detectaram problemas antes da aceitação: ambiente DB_* não propagado automaticamente de WSL para Python Windows; leitura UTF-8 do vínculo administrativo; conversão CRLF no archive; rank opcional ausente na fixture entregue ao adapter C; e PID do redirector Windows diferente do interpretador. Foram corrigidos o ambiente/harness ou executor, mantendo os blobs/oráculo intactos. A fixture de overflow foi aumentada para realmente exceder 4 MiB. Esses ajustes não alteraram resultado matemático nem suprimiram checks. Os testes finais exercitam as condições corrigidas.

Qualquer divergência futura deve bloquear equivalência e virar finding separado, com campo exato, investigação de preparação versus pontuação e referência `ff07f4b` preservada; não autoriza mudar o esperado.

## 20. Semantic Preservation

Preservados Hit@5, Required/Full-coverage@ctx, MRR@20, selection loss como contagem, doc-precision/julgamentos parciais, groundedness determinístico, answerability conservadora, D-25, N/A, inconclusividade, nulls, diagnósticos e denominadores. União de spans usa code points `[start,end)`; IDs não substituem ground truth. Supporting permanece positivo sem entrar no denominador required; adversarial/canários não sustentam cobertura positiva.

Constante canônica é entrada explícita, inclusive nos testes com valores sintéticos diferentes: com answered, igualdade literal muda True/False, sem converter automaticamente o texto em comportamento substantivo. Contexto nunca é inferido do ranking. As regras de AND/OR e a ordem dos grupos são as históricas, verificadas também por M-08/M-11.

## 21. Adversarial Tests

O teste legítimo passa; cada negativo relevante comprova condição exercitada e detecção específica. Injeções ocorrem em cópia temporária do worker, nunca no original, worktree ou snapshot histórico. Não houve chamada externa, banco institucional ou OpenAI.

| ID | Ataque | Evidência/resultado | Estado |
|---|---|---|---|
| A-01 | Django no filho. | Import real e origem carregada; `operational_boundary_violated`. | PASS |
| A-02 | OpenAI importado. | SDK real carregado, inventário recusa. | PASS |
| A-03 | psycopg importado. | Driver real carregado, inventário recusa. | PASS |
| A-04 | ORM utilizado. | Import ORM e cursor PostgreSQL real com conexão fake; evento bloqueado dentro da conexão fake. | PASS |
| A-05 | Socket tentado. | Resolução/conexão bloqueada por audit hook antes de tráfego externo. | PASS |
| A-06 | Monkeypatch ativo no pai. | Chamada local retorna sentinela; filho retorna golden. | PASS |
| A-07 | Settings alteradas. | Valor local conferido; ausente do filho, resultado histórico. | PASS |
| A-08 | AppConfig.ready simulado. | Patch aplicado/confirmado no pai, sem efeito no filho. | PASS |
| A-09 | Global mutável. | Global ativo no pai, avaliação do filho invariável. | PASS |
| A-10 | Módulo só no pai. | Presente no pai e ausente do inventário filho. | PASS |
| A-11 | PID igual/forjado. | Resposta de sucesso com PID do pai rejeitada; M-01 detecta execução local real. | PASS |
| A-12 | Inicialização/binário inexistente. | `start_failed`; sentinela local não acionada. | PASS |
| A-13 | Exit não zero. | `nonzero_exit`; processo finalizado. | PASS |
| A-14 | Timeout. | Kill/wait, `timeout`, sem fallback ou processo pendente. | PASS |
| A-15 | Saída ausente. | `empty_output`, sem evaluation. | PASS |
| A-16 | JSON malformado. | `invalid_output`; sem fallback. | PASS |
| A-17 | JSON parcial. | Rejeição estrutural. | PASS |
| A-18 | Resultado inválido. | Família/métrica/resultado/estado/tipo ausentes ou incorretos rejeitados. | PASS |
| A-19 | Fallback introduzido. | M-03: sentinela detecta startup, timeout e saída malformada separadamente. | PASS |
| A-20 | Ranking ausente. | Comparação B histórica conserva inconclusividade/flag False. | PASS |
| A-21 | Ranking vazio. | Comparação B conserva vazio conhecido e seus valores legítimos. | PASS |
| A-22 | Contexto ausente. | Não convertido em vazio; golden B. | PASS |
| A-23 | Contexto vazio. | Vazio conhecido preservado; golden B/C. | PASS |
| A-24 | Constante alterada. | Dois valores explícitos atingem filho e alteram literal como no histórico. | PASS |
| A-25 | Import tardio removido de sys.modules. | Profile/eventos preservam detecção; módulo não precisa estar no snapshot final. | PASS |
| A-26 | Bytecode obsoleto. | Pyc unchecked-hash comprovadamente executa no controle sem prefixo; prefixo novo executa fonte correta e golden. | PASS |
| A-27 | Input excessivo. | Rejeição no cliente e no filho antes da preparação. | PASS |
| A-28 | Output excessivo. | Buffer limitado, encerramento e `output_too_large`, inclusive stderr. | PASS |
| A-29 | Desserialização executável. | Callable no pai, pickle/não JSON e campo de execução no fio rejeitados; sem execução. | PASS |
| A-30 | Corpus/dataset incompatível. | Digest declarado divergente, caminho inválido e span/texto incompatível não pontuam. | PASS |
| A-31 | Evidência adversarial. | G-11/12 e catálogo global; não aumenta cobertura positiva. | PASS |
| A-32 | Ranking/contexto distintos. | G-13/30 e fakes C divergentes; regra histórica preservada. | PASS |

Controles complementares: conexão PostgreSQL/OpenAI falsas são realmente chamadas; evento é emitido dentro da função fake, não pela fixture antes do alvo. Logs internos com texto canário são sanitizados. JSON duplicado, NaN, float overflow e surrogate isolado são rejeitados no filho. Hashes dos artefatos/inputs permanecem iguais após execução.

## 22. Mutation Tests

**12/12 classes detectadas**, em cópias descartáveis, uma mutação por execução. Antes delas, 13 alvos legítimos distintos passaram. M-03 foi executada em três cenários separados; total de 14 execuções negativas para 12 classes. Cada caso exige exit de teste 1, falha do teste alvo, diagnóstico específico e ausência de erro de setup; não se conta fixture quebrada como mutação detectada. Resultado do harness: **12 passed em 319,26 s**.

| ID | Mutação executada | Oráculo que falhou | Estado |
|---|---|---|---|
| M-01 | Cliente pontua no pai. | Assert de PID distinto. | KILLED |
| M-02 | Política deixa de reconhecer Django. | Controle negativo não recebe a recusa esperada. | KILLED |
| M-03 | Fallback local após erro do filho. | IN_PROCESS_FALLBACK_SENTINEL em startup/timeout/JSON. | KILLED |
| M-04 | Ranking None vira []. | Golden G-31, flags/estados retrieval. | KILLED |
| M-05 | Preparação no pai antes da chamada. | PREPARATION_IN_PARENT_SENTINEL. | KILLED |
| M-06 | Scorer importa rag de produção. | Inventário/isolamento recusa; caminho legítimo deixa de concluir. | KILLED |
| M-07 | Inverte sinal de selection loss. | G-14, `retrieval.metrics.selection_loss.value`. | KILLED |
| M-08 | OR de alternativas passa a AND. | G-07, comparação retrieval. | KILLED |
| M-09 | Remove cross_observation_selection_loss. | G-30, chaves de retrieval. | KILLED |
| M-10 | Omite família sources válida. | Validação da evaluation/Golden G-01. | KILLED |
| M-11 | Inverte ordem dos grupos. | G-08, `retrieval.groups[0].group_id`. | KILLED |
| M-12 | Arredonda required coverage para duas casas. | G-05, `required_coverage_at_ctx.value`. | KILLED |

Nenhum mutante foi aplicado/commitado no worktree. O código legítimo permanece intacto e passou novamente nos testes ampliados; não houve restauração Git ou modificação do original.

## 23. Determinism

G-32 repete as mesmas entradas em dois interpretadores novos e exige igualdade canônica integral, PIDs diferentes e igualdade com o histórico. O teste de estado do pai repete G-01 sob settings/ready/globals/cache/logging adversariais ativos. Não há timestamp, duração, aleatoriedade ou PID dentro de evaluation. Metadados runtime são externos a ela.

Ambiente testado: CPython **3.13.15 Windows**, Unicode **15.1.0**, dependências já instaladas no venv do projeto, sem instalação ou alteração de requirements. Não se generaliza a equivalência para ambientes relevantes diferentes não testados; D-N04/E-F03 continuam responsáveis pelo contrato ambiental/identidade detalhados.

## 24. A–D Regressions

Executadas as oito suítes offline: A, B, C, C.2, C hardening, D, D.1 e D.2. **1.137 passed, zero falhas/skips, 99,87 s.** Corpus/dataset, fórmulas, runner, orçamento, retries, isolamento fake, atomicidade, comparador, elegibilidade por dimensão e contratos existentes continuam cobertos pelos testes aprovados, sem reescrita dos testes antigos.

Testes E-F02: **87 aprovados** — suíte de **85 passed em 253,68 s**, mais limite de entrada no filho (**1 passed, 1,73 s**) e cursor ORM real com conexão fake (**1 passed, 28,23 s**) executados separadamente. A suíte intermediária de 75 também passou integralmente (211,52 s). Novos checks de transporte foram adicionados depois dessa execução; não se usa a contagem intermediária como prova dos novos casos. O primeiro controle adicional de cursor parou por falta de OPTIONS na fixture: foi investigado, completado com OPTIONS vazio e repetido até atingir comprovadamente a conexão fake; a falha de fixture não foi contabilizada como detecção do ataque.

PostgreSQL real: **65 testes coletados**, não executados, bloqueados por ambiente. Docker WSL não tem integração disponível; docker.exe existe, mas a engine Linux do Desktop não responde. PostgreSQL 18 local não possui vector.control. Não se iniciou serviço existente, não se instalou extensão, não se alterou Docker e não se conectou banco institucional. Esses 65 não são PASS nem skips de uma integração executada; são casos **não executados por bloqueio ambiental**. Pontuação pura não requer PostgreSQL.

Reprodução no Python/venv existente, a partir do worktree, com DB_* sintéticos e porta local não operacional:

```python
import os
import pytest

os.environ.update(
    DB_NAME="clarus_eval_ef02",
    DB_USER="synthetic",
    DB_PASSWORD="synthetic",
    DB_HOST="127.0.0.1",
    DB_PORT="1",
)
raise SystemExit(
    pytest.main(
        [
            "backend/tests/test_evaluation_phase_ef02.py",
            "backend/tests/test_evaluation_phase_ef02_mutations.py",
            "-q",
        ]
    )
)
```

A regressão offline usa os `test_evaluation_phase_*.py`, excluindo os três `*postgres.py` e os dois E-F02. O oráculo e o scorer recebem ambientes próprios controlados; essas configurações de teste do pai não são transmitidas ao scorer.

## 25. Static Checks

`ruff check .`: PASS. `ruff format --check .`: PASS, 431 arquivos já formatados. `git diff --check`: PASS; como a entrega é untracked, seus arquivos também foram conferidos diretamente. Django `check` sob config.settings.test: **0 issues**. `makemigrations --check --dry-run`: **No changes detected**, exit 0, com aviso explícito de que o histórico aplicado no banco não foi conferido por timeout de conexão local sintética. Não se apresenta esse aviso como validação de banco.

Os comandos Django foram executados pelo Python do projeto com django.setup no processo de checks, não no scorer. A conexão de teste usa somente localhost/porta 1 e timeout curto na conferência final. Nenhuma migration foi criada. Checks não executam OpenAI. Auditoria final de escopo/Git: §§27–31.

## 26. Acceptance Criteria

PASS significa requisito E-F02 demonstrado pelo código/teste indicado; não aprovação independente ou conclusão de features futuras. A indisponibilidade dos 65 testes PostgreSQL reais permanece explícita no §24.

| Critério | Estado | Evidência |
|---|---|---|
| AC-EF02-01 — Git | PASS | §§2/3/31: HEAD aprovado preservado, worktree íntegro e protegido. |
| AC-EF02-02 — Original | PASS | Inventário, 14 SHA-256 e index comparados antes/depois. |
| AC-EF02-03 — Núcleo puro | PASS | scoring.py usa somente contratos/avaliadores puros. |
| AC-EF02-04 — Preparação | PASS | prepared_pid no filho, sentinela R-03 e M-05. |
| AC-EF02-05 — ORM | PASS | Apenas artefatos/observações e dataclasses; sem objetos ORM. |
| AC-EF02-06 — Processo | PASS | PID real confrontado com Popen, distinto do pai; M-01. |
| AC-EF02-07 — Inicialização | PASS | Interpretador fresco -I; ataques ativos no pai sem efeito. |
| AC-EF02-08 — Django | PASS | Inventário legítimo vazio de Django; negativos reais detectados. |
| AC-EF02-09 — Dependências proibidas | PASS | OpenAI/psycopg/runner/config/settings ausentes no scorer legítimo. |
| AC-EF02-10 — Inventário | PASS | Snapshot, imports e profile no filho, incluindo origem relativa. |
| AC-EF02-11 — Controle adversarial | PASS | Módulos realmente carregados; A-01–04/A-25 e M-02. |
| AC-EF02-12 — Banco/rede | PASS | Operação legítima offline; tentativas simuladas bloqueadas. |
| AC-EF02-13 — Entradas | PASS | JSON estrito, artefatos, digests e tipos explícitos. |
| AC-EF02-14 — Ausência | PASS | G-28/31, testes de quatro famílias de observação e M-04. |
| AC-EF02-15 — Constante | PASS | Dois valores distintos, comparação com referência histórica. |
| AC-EF02-16 — Spans | PASS | Preparação A reutilizada, G-09/29 e regressões B. |
| AC-EF02-17 — D-25 | PASS | G-11/12, catálogo global e regressões A/B/C. |
| AC-EF02-18 — Ranking/contexto | PASS | G-13/30 e quatro observações C reais com fakes. |
| AC-EF02-19 — Golden | PASS | 32/32 obrigatórios; evaluation completa em 29, rejeição histórica em 3. |
| AC-EF02-20 — Famílias | PASS | Retrieval, sources, groundedness e answerability comparados integralmente. |
| AC-EF02-21 — Arrays/floats | PASS | Comparação canônica/tipos, M-11 e M-12. |
| AC-EF02-22 — Determinismo | PASS | G-32 e repetição sob estado adversarial do pai. |
| AC-EF02-23 — Monkeypatch | PASS | Ataque local confirmado antes da chamada; filho preserva golden. |
| AC-EF02-24 — Startup | PASS | Binário indisponível e erro controlado; sentinela não acionada. |
| AC-EF02-25 — Timeout | PASS | Kill/wait e poll finalizado; M-03 específico. |
| AC-EF02-26 — Saída inválida | PASS | Vazia/parcial/malformada/tipos/campos/PID/tamanho rejeitados. |
| AC-EF02-27 — No fallback | PASS | Cliente não calcula/prepara; testes de falha sem sentinela. |
| AC-EF02-28 — Sensibilidade | PASS | M-03 detectada nos três cenários, sem erro de setup. |
| AC-EF02-29 — Decoys/duplicatas | PASS | G-18/19 e duplicação de chunk IDs na fonte; limites B/captura distintos. |
| AC-EF02-30 — AND/OR | PASS | G-06/07/08, M-08 e regressões B. |
| AC-EF02-31 — A–D | PASS | 1.137 offline aprovados; integração PostgreSQL não executada, declarada. |
| AC-EF02-32 — Contratos | PASS | run/1 e comparison/1 e seus produtores/leitores intactos. |
| AC-EF02-33 — Runner | PASS | runner.py/management command/corpus.py sem diff. |
| AC-EF02-34 — Privacidade | PASS | Dados privados em temporários; sem credenciais/dados privados nos artefatos; erros do filho sanitizados. |
| AC-EF02-35 — Escopo | PASS | Sem E-F03/04/05/06, fingerprint, leitor histórico ou integração. |
| AC-EF02-36 — Git final | PASS | Nenhum staging, commit ou push; branches/HEADs preservados. |

## 27. Files Changed

Somente nove arquivos novos, todos untracked e sem staging:

| Caminho relativo ao worktree | Justificativa |
|---|---|
| `backend/apps/documents/evaluation/scoring.py` | Núcleo/preparação explícitos, standalone. |
| `backend/apps/documents/evaluation/scoring_client.py` | IPC/falhas/limites/processo, sem pontuação local. |
| `backend/apps/documents/evaluation/scoring_process.py` | Entry point, inventário e controles operacionais. |
| `backend/apps/documents/evaluation/scoring_protocol.py` | Validação privada compartilhada, sem schema público novo. |
| `backend/tests/ef02_oracle.py` | Driver independente dos módulos históricos fixados. |
| `backend/tests/ef02_support.py` | Archive verificável e inputs sintéticos/matriz golden. |
| `backend/tests/test_evaluation_phase_ef02.py` | Golden, protocolo, processo, falhas, estado e adversariais. |
| `backend/tests/test_evaluation_phase_ef02_mutations.py` | 12 classes de mutação em cópias descartáveis. |
| `backend/evaluation/PHASE_E_F02_REPORT.md` | Este relatório E-F02 e evidências para revisão. |

Nenhum arquivo preexistente rastreado foi modificado. [PHASE_E.md](PHASE_E.md) permanece byte a byte igual ao commit aprovado. Não há dependência nova, alteração de requirements/pyproject, migration, endpoint, UI, corpus ou dataset versionado.

## 28. Scope Compliance

O novo cliente não é chamado por evaluate_rag run, runner, corpus Django ou compare. Runner, management command, orçamento, retries, captura, isolamento PostgreSQL, RAG, comparação T09/T10 e schemas públicos não foram alterados. Não há integração obrigatória nem fallback que mude o comportamento existente da aplicação.

Não implementados: fingerprint/closed-world definitivo, leitor/reavaliação de runs históricas, comparabilidade/T10 novos, comparison/2, anchor-revalidation/1, LIMITED, baseline registry, publicação, retenção, juiz, calibração, E0 ou execução paga. Nenhum identity.py ou delta E+E.1 foi copiado. Os únicos processos históricos são oráculos fake de testes; não constituem E-F04.

## 29. Remaining Limitations

Isolamento demonstrado no caminho e ambiente testados; não é sandbox contra código arbitrário, atestação do SO, dependências nativas ou autenticidade do produtor. Inventário/proibidos não são closed-world definitivo; assinatura/fingerprint e versões transitivas ficam em E-F03. Limitações de startup/.pth/ambiente continuam explícitas.

Captura permanece em Django e pode sofrer influência de setup. Nenhuma observação histórica ausente foi recuperada, inferida ou reavaliada. Suficiência geral de run/1, proveniência da constante e metadados generation_performed permanecem assunto E-F04/D-N07; o teste C usa a tradução histórica explícita do adapter, não uma nova observação do provider.

Provider não determinístico, deriva de aliases, ground truth sem revisão humana independente, holdout 5/4/3 pequeno/sobreposto, LIMITED adiado e ausência de baselines formalmente aprovadas persistem. Não houve tuning de holdout. Os 65 testes PostgreSQL reais não foram executados (§24). Documentar essas limitações não equivale a aceitação formal D-N09 ou aprovação empírica.

## 30. Pending Decisions

D-N04: reprodutibilidade ambiental detalhada; D-N05: destino da identidade antiga in-Django; D-N06: F-07/versionamento de comparação; D-N07: observações históricas insuficientes; D-N09: aceitação formal de riscos; D-N10: pacote obrigatório antes da primeira baseline. PD-09 (aprovação de baselines) e política definitiva PD-10 de retenção/compartilhamento continuam pendentes. O núcleo restritivo PD-10 já aprovado permanece obrigatório. Nenhuma dessas decisões foi tomada pelo código ou testes E-F02.

## 31. Git Final State

Auditoria final: worktree de desenvolvimento na branch `feat/bk-020-e-f01-evaluator-boundary`, HEAD `98028d8d5de0cd2ae4f11a5938be1a2c767b4183`, lock administrativo preservado. Diff rastreado e cached vazios; somente os nove arquivos novos do §27, sem staging. Nenhum consumidor/runner/schema existente foi alterado. PHASE_E.md tem os mesmos bytes do blob aprovado, SHA-256 `715ce7cc513faacf81c8903f225b7c535a9bf5764447f16bd17671aa3aabfef1`.

Original na branch `feat/bk-020-ai-evaluation`, HEAD `ff07f4b270c0254d44f657cd40268d360167ebd8`, staging vazio. Mesmos 7 modificados/7 untracked; existência, estados e hashes conferidos integralmente. Index antes/depois: `0a32e49d035e202cecd216b441a5b5229b6a95e56e7010cd2e8a220d726d7908`.

| Caminho no original | Git antes = depois | Existe | SHA-256 antes = depois |
|---|---|---|---|
| `.gitignore` | ` M` | Sim | `a259b6d116b35e5f08579ca9c7f36fe95025c8468933e1c543637253eea96d9b` |
| `backend/apps/documents/evaluation/comparison.py` | ` M` | Sim | `ef077a0f462e31172c5c233081d2681fdd117535fc16adaf128539de6a99f0f4` |
| `backend/apps/documents/evaluation/comparison_schema.py` | ` M` | Sim | `0b14b131ad656cca9dea333e11c4f5b65587e1cc449c4c270d90632dba113d12` |
| `backend/apps/documents/evaluation/runner.py` | ` M` | Sim | `3e8a09a1b9ab360bde189ed7841c53272ca07530c4fd3f0448bb6174c3770d4b` |
| `backend/evaluation/PHASE_D.md` | ` M` | Sim | `e0d9ae4c348d43e02865ae5ab3ec24692a70cda9bf78e0b0cb280eeba3ec97c0` |
| `backend/tests/test_evaluation_phase_d.py` | ` M` | Sim | `00f989dccbe681a6afafffc5ccdc61db20e9bde99cf1adc1491a697d42d83cff` |
| `backend/tests/test_evaluation_phase_d2.py` | ` M` | Sim | `eb9ecd2eddbd07123315b34716622955d7e6364941fc0c0451987b06d09d25d7` |
| `backend/apps/documents/evaluation/identity.py` | `??` | Sim | `d5950d3eb14e1ecb09d81c4949cd07953a44ed53d7b652706e12e383b9be40d2` |
| `backend/evaluation/PHASE_E.md` | `??` | Sim | `1f280f0dcf7d35ed274c19b47a8c35b98c321a006954d73c57947e3fb39c1b11` |
| `backend/evaluation/PHASE_E_REPORT.md` | `??` | Sim | `3da3a9ae29af15895b9a63419f19c97b2cb62dbbaa5378be8a9c64c1a36db8b3` |
| `backend/tests/test_evaluation_phase_e.py` | `??` | Sim | `7458d1a43f8fb1d3293606fa57926c22cf9c857b4b99d813b039b2d3173f49e0` |
| `backend/tests/test_evaluation_phase_e1.py` | `??` | Sim | `b399e229550fde68c264a457143a7839fa04f8ecee84ffee79913ad25fd0bf95` |
| `backend/tests/test_evaluation_phase_e1_mutations.py` | `??` | Sim | `0e9418baff94937faee7f2d366310f91bdea4d313deba8dc6634945d14ec271b` |
| `backend/tests/test_evaluation_phase_e_mutations.py` | `??` | Sim | `f98882d4d0297d4ae9b0146cab6d42f1e68a64f6154b9d04e7ffe0727019b47f` |

Não houve add, stash, commit, reset, restore, clean, rebase, prune, gc, remoção/recriação de worktree ou push. A única alteração administrativa desta rodada foi o lock protetivo. Arquivos untracked foram inspecionados diretamente; diff vazio não foi usado para ignorá-los. Relatórios fake e snapshots/mutantes permaneceram fora do repositório, sob temporários de teste.

## 32. Final Status

**BK-020 E-F02 IMPLEMENTATION COMPLETE — READY FOR INDEPENDENT REVIEW**

Preparação no filho, processo fresco/controlado, inventário dinâmico, negativos realmente exercitados, falhas sem fallback e golden independente estão demonstrados no ambiente testado. G-01–32 e as quatro observações C mantêm a semântica histórica, com 87 testes E-F02, 12 classes de mutação detectadas e 1.137 regressões offline A–D aprovadas. AC-EF02-01–36 estão atendidos no escopo técnico descrito. Checks estáticos passaram; a conferência de histórico aplicado no banco e os 65 testes PostgreSQL reais permanecem não verificados por ambiente.

Original e E-F01 preservados; nenhum runner/schema/fluxo da aplicação alterado; nenhum commit criado. Este veredito é preparação para revisão, não aprovação independente, fingerprint/closed-world, reavaliação histórica ou baseline. **E-F03 não foi iniciada e depende de revisão independente e aprovação da E-F02.**
