# BK-020 — E-F06: compatibilidade e guardas de contratos (S3)

## 1. Executive Summary

E-F06 implementada exclusivamente como **EF06-S = S3**: formalização da política vigente e testes contra regressões. **A E-F06 acrescenta garantias contra regressões. Não acrescenta capacidades de comparação.**

O delta contém este documento, três suítes de testes e um helper restrito a testes. Nenhum arquivo de produção preexistente foi modificado. `clarus.ai-evaluation.comparison/1`, G10, D-17/D-18/D-19 e componentes H4 anteriores permanecem intactos. Não há comparação de diferentes versões de implementação do RAG, integração H4/T09/T10 nem novo contrato público.

As guardas verificam 41 fontes relevantes no conjunto finito de três produtores, imports efetivamente exercitados do comparador, recusa de promoção por H4/E+E.1, contrato fechado e consumidores existentes. Mutações são executadas em namespaces independentes ou cópias temporárias; nunca no código aprovado em disco. Resultados e estado de revisão estão nos §§15–17/26.

## 2. Git Baseline

Git WSL: `/usr/bin/git`, versão 2.43.0. Origem confirmada limpa em `feat/bk-020-e-f05-evaluator-uniformity`, HEAD completo `0be3f136b0b98b80e68d7ff3a82f4d3c8910a88d`. Branch proposta inexistente e diretório disponível antes da criação. Inspecionados `worktree list --porcelain`, `status --short`, `branch --show-current`, `rev-parse HEAD`, `diff --name-status`, `diff --cached --name-status` e untracked. Nenhum `AGENTS.md` aplicável encontrado.

| Worktree protegido | Branch | HEAD | Estado inicial |
|---|---|---|---|
| `Clarus` | `feat/bk-020-ai-evaluation` | `ff07f4b270c0254d44f657cd40268d360167ebd8` | 7 modificados + 7 untracked; staging vazio |
| `clarus-bk020-e-f01` | `feat/bk-020-e-f01-evaluator-boundary` | `b77ce5d86525e84bf30841b7a3eb6ace68bdd048` | limpo, lock protetivo presente |
| `clarus-bk020-e-f04` | `feat/bk-020-e-f04-offline-reevaluation` | `6b86603fc7e6ab1786535ca6a882cfc5503fec2a` | limpo |
| `clarus-bk020-e-f05` | `feat/bk-020-e-f05-evaluator-uniformity` | `0be3f136b0b98b80e68d7ff3a82f4d3c8910a88d` | limpo |

Snapshot privado `/tmp/ef06-preservation-before.json`: HEAD, branch, status com delimitador NUL, SHA-256 dos 14 arquivos do original e dos quatro índices. As leituras de preservação usam `--no-optional-locks`. A inspeção inicial da origem e a criação foram comandos Git normais; não se pressupõe que consultas sem essa opção sejam incapazes de atualizar caches administrativos. A conferência final compara os hashes binários e o estado lógico, sem restaurar metadados.

## 3. Worktree Creation

Executado com Git WSL na origem E-F05:

```bash
git worktree add -b feat/bk-020-e-f06-report-compatibility ../clarus-bk020-e-f06 0be3f13
```

Novo diretório: `/mnt/c/Users/gabri_fe0vgg3/OneDrive/Documentos/Portfólio/clarus-bk020-e-f06`. Branch: `feat/bk-020-e-f06-report-compatibility`. Base e HEAD: `0be3f136b0b98b80e68d7ff3a82f4d3c8910a88d`. Nenhum worktree recriado ou sobrescrito. Lock E-F01 preservado com o texto `BK-020 E-F02 managed with WSL Git; preserve cross-environment worktree metadata`.

## 4. Approved Decisions

A autoridade é a instrução formal de implementação desta sessão, seguida pelo repositório e pelas análises/contratos aprovados. A pré-análise não substitui a decisão posterior S3.

| Decisão | Política vinculante nesta entrega |
|---|---|
| EF06-S | Alternativa **S3** aprovada: apenas política, preservação, guardas, regressões e documentação. Integração futura sem feature definida; não herdada automaticamente da E-F05. |
| D-N06-A | Preservar integralmente identificador, estrutura, campos, enums, estados, semântica, validadores, leitores, writer, CLI, gates e interpretação de métricas de `comparison/1`. |
| D-N06-B | `comparison/2` adiado: sem consumidor comprovado que justifique o contrato; sem schema paralelo, migração, negociação ou antecipação de campos/estados. |
| D-N06-C | Nova semântica exigirá decisão arquitetural específica, contrato apropriadamente versionado, evidências, análise de consumidores e compatibilidade retroativa. **Nunca reutilizar `verified_same_clean_commit` para commits diferentes.** Nenhum desenho futuro de `/2` está pré-aprovado. |
| EF06-G | Guardas de identidade estática do SUT registrado, independência H4, G10, D-N05 e integridade de `/1`. São proteções de desenvolvimento, sem gate operacional novo. |

Fontes efetivamente consultadas: briefing aprovado; `PHASE_E.md`, relatórios E-F03/E-F04/E-F05; `PHASE_D.md` e relatórios/testes D/D.1/D.2; `comparison.py`, `comparison_schema.py`, `comparison_io.py`, CLI; `reevaluation.py` (`PRODUCERS`, `PRODUCER_FILES`, `verify_producer`); código de captura/SUT inventariado no §7. As análises independentes foram recuperadas por leitura das transcrições locais e mantidas somente em `/tmp`:

| Fonte | Sessão Claude / linha JSONL | SHA-256 do texto UTF-8 |
|---|---|---|
| Pré-análise E-F04 | `a65efcf1-c71c-4fab-b8ad-613cffb7f2d8` / 402 | `1f388d78a9003877b5204611d175043d7538f54345a64651de6d80399fb57ffb` |
| Revisão final independente E-F05 | `1f7dd7a6-7e42-4a9c-8249-362280e60f46` / 748 | `6729045ff4d5858febf61e17ec161b1e60982c35cc10c8ff77a48a3ef4b58dac` |
| Pré-análise E-F06 | `308cb0b1-8647-49be-980f-78e3db708b6f` / 322 | `a87763533f50ca6a1d0fb687961da0b6ee31ab2f0aa2f70a14ca5623c85fbd18` |

## 5. Scope

Implementadas T01–T04 conservadoras. Não foi necessário corrigir código de produção para preservar as propriedades existentes.

Ficam adiados: orquestrador, integração H4/T09/T10, `parse_run_bytes`, identidade operacional do SUT, ampliação de produtores, `comparison/2`, novos consumidores, baselines, publicação, endpoints, comandos, migrations e dependências. Não houve OpenAI, holdout ou avaliação paga. Nenhuma nova execução de scorer foi necessária às guardas.

## 6. T01 — Compatibility Contract

O backlog original (`PHASE_E.md` §§20.1/21) atribuía a integração metodológica à E-F05 e a compatibilidade/versionamento à E-F06, condicionada a D-N06. Posteriormente EF05-D01–D05 restringiram a E-F05 a **A1**, predicado/controlador em memória. A revisão a encerrou como **APPROVED WITH DOCUMENTED LIMITATIONS**, quatro commits locais, HEAD `0be3f13`. O relatório E-F05 anterior conserva seu histórico, inclusive estado documental desatualizado; não foi reescrito nesta feature.

A pré-análise E-F06 revelou a lacuna de responsabilidade da integração. A autorização posterior **EF06-S/S3** resolveu apenas o escopo desta entrega: guardas e preservação. Não aprovou a recomendação de integração nem os exemplos de desenho futuro da pré-análise.

`uniform_reproduction_established` atesta uniformidade da reprodução do scorer nas condições controladas da E-F05; sua saída conserva `methodological_comparability=not_assessed`. Não autentica a captura histórica, não prova identidade dinâmica do SUT e não satisfaz D-17/D-18/D-19. A comparação legada continua usando exclusivamente sua evidência vigente: um commit declarado único e limpo para `verified_same_clean_commit`.

Evolução futura precisa de decisão própria, representação versionada adequada quando a semântica mudar, vínculo suficiente de evidências às entradas, análise dos consumidores e testes retroativos. Não se escolhe aqui o formato, enum, assinatura ou arquitetura de eventual `/2`. Nenhum consumidor comprovado exige esse novo contrato hoje. A responsabilidade por integrar H4/T10 será atribuída explicitamente em feature posterior.

## 7. T02 — SUT Guard

### Delimitação técnica

Raízes inspecionadas: `evaluation/runner.py`, `management/commands/evaluate_rag.py` e `config/settings/evaluation.py`. O inventário segue imports locais Python absolutos/relativos, inclusive imports em funções, e inicializadores ancestrais existentes. Inclui `settings/base.py` integralmente: defaults de retrieval, geração, embeddings e infraestrutura; não apenas os valores expostos por `pipeline_identity`.

Caminhos confirmados por leitura:

- CLI → runner → corpus/validação/extração/preparação, adapters e reporting/budget.
- `corpus._prepare_corpus` → processamento real → extração/normalização TXT/PDF/DOCX; indexação explícita → chunking → embeddings.
- `runner._execute_case` → busca diagnóstica e RAG → `indexing.search_chunks`, `_select_context`, `_build_input`, fontes e geração `assistants/generation.py`.
- Modelos e validadores compartilhados de Assistant/Document/Chunk/Institution; tasks e política de retry referenciadas estaticamente.
- Avaliador histórico B chamado pelo runner: contratos, spans, métricas, grounding, answerability e sources. Protegido conservadoramente junto da captura; não é identidade operacional combinada.

Não se inclui automaticamente todo Django: carregamento por `INSTALLED_APPS`, signals, `AppConfig.ready`, migrations, estado do banco, provider, pacotes externos, código nativo, ambiente e imports dinâmicos arbitrários ficam fora da propriedade demonstrada. Esses limites não são exclusões ajustáveis do helper. Mudanças em imports/código dos arquivos protegidos já falham pelos blobs; nova dependência local estática também falha pelo confronto do grafo com inventário congelado. Uma adição fora desse caminho não é declarada relevante apenas por existir.

### Objetos e expectativas independentes

`ef06_support.git_sources` usa Git WSL de leitura (`rev-parse`, `ls-tree -r`, `cat-file --batch`) em objetos reais dos commits completos. Confere tipo, tamanho e Git SHA-1 de cada blob recuperado; usa SHA-256 do conteúdo no inventário. A execução Windows chama `/usr/bin/git` via `wsl.exe --exec`, sem reescrever `.git` ou `commondir`. Objetos históricos precisam estar disponíveis; não se faz download nem admissão implícita de novos produtores.

As 40 expectativas SHA-256 abaixo e as duas versões conhecidas do comando foram congeladas após inspeção. Não são calculadas de `PRODUCER_FILES` nem atualizadas durante os testes. Um hash independente da política de raízes/inventário/blobs do comando (`89cb18c36465abc51770e95de5de1609043b21fc00c6a646fd59e763c90f328a`) detecta alteração unilateral das expectativas. Atualizar os dois lados de qualquer teste continua exigindo revisão humana; isto não é um sistema antitamper.

| Fonte protegida (relativa ao repositório) | SHA-256 do blob, igual nos três produtores |
|---|---|
| `backend/apps/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `backend/apps/assistants/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `backend/apps/assistants/generation.py` | `de76f603ca88b135669397237a3fbe8fbdc482ad1d3c0ddfbef89b1a33aecbac` |
| `backend/apps/assistants/models.py` | `0e1de2a54c38af7ad471a88b68efa8d5ad7ba1c04a40386fd1aa0d27b392d78c` |
| `backend/apps/assistants/widget_config.py` | `a17d0efb16158342fa739fa0ca1fab663d51f1187a0088a0d8a695b98cf692b4` |
| `backend/apps/documents/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `backend/apps/documents/chunking.py` | `415144a03aa902b39d214a238657ed6ef0b84da598d8e8fff2834088ec07c5e3` |
| `backend/apps/documents/embeddings.py` | `311e98ef9fa54d08533e00f2210385ff28c08c36ca4f66ea28e82fa06dc5fd2a` |
| `backend/apps/documents/evaluation/__init__.py` | `2d26579979699f5c58cab2b9f4c746a60dabb024245125a5bb9a008fab3af388` |
| `backend/apps/documents/evaluation/__main__.py` | `c6dbe8986103bf47840edb131314920687256c17d6d5641a8c2107d08dcf7060` |
| `backend/apps/documents/evaluation/adapters.py` | `f42aa1b5e617074530ab7569f5a9eb8d3ef675f04b0cc3cde4c4472d3d9ecfe9` |
| `backend/apps/documents/evaluation/answerability.py` | `ed7cb660b4085d83455a26b8cdf9e2ea35576776eeff9e810205c5dbd34eee3b` |
| `backend/apps/documents/evaluation/budget.py` | `4d9957971f83781c60ae47a2a1100703b85e8b34f1de4f1086bd9efb957ab241` |
| `backend/apps/documents/evaluation/contracts.py` | `25828e51dcc567506b37865f1c051291b0ffd3c005470cf8b4b1ab8b769fa8d8` |
| `backend/apps/documents/evaluation/corpus.py` | `df4b314a7cacecf0ab6fb6a202372a3e18e8cb1fb57749d06d5a8ed7ce3ce8c9` |
| `backend/apps/documents/evaluation/digests.py` | `fbfa060982c4668ee3a2d46de6b75faf6e0ca0903df1c5f9a1e4864a893bbbe2` |
| `backend/apps/documents/evaluation/extraction.py` | `536b3ba5d0eae674c65c51ee8c0319dc13ed52d4100bd10677054a3f0962ccf2` |
| `backend/apps/documents/evaluation/grounding.py` | `6eb82fcf73ef77f1a5452ab2b255e7ac342eb1978552e22c512d0f5516f9c42b` |
| `backend/apps/documents/evaluation/metrics.py` | `248727cea1d1616e0d97095a51e55fb7391bc1b08c2d804b3ef29a5793762983` |
| `backend/apps/documents/evaluation/reporting.py` | `e1e820b1e8f48904350c0cc2680de0f4cab403b7ee9546e737f539a1fa55de76` |
| `backend/apps/documents/evaluation/runner.py` | `9b1314be645c424941b21f881001ccc661bc31ef1379978193892a590f2730f1` |
| `backend/apps/documents/evaluation/schema.py` | `8678d25e9bd3ec0a3a4d6768c88540fd9f64a37e76e418e0f2af08d3f803ce2e` |
| `backend/apps/documents/evaluation/sources.py` | `5b1c906072e8bb69d62064c9afe957336b3b25d18d6c1616586c151421ff4b11` |
| `backend/apps/documents/evaluation/spans.py` | `f2c307e4965fae69813a1b254975157107247853a3ae9b431e330b7e38afae53` |
| `backend/apps/documents/evaluation/validation.py` | `cd7787a908affb3e5ae41b33c0e7bd64628e8e396d1da5cdc395e5ff305ba209` |
| `backend/apps/documents/indexing.py` | `90289cd90f4014955caa530861fc33f3fe361ba52bd3e0ce7edcad203b6e9700` |
| `backend/apps/documents/management/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `backend/apps/documents/management/commands/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `backend/apps/documents/models.py` | `60ffb6169d0a9346ed19a759267e11de8c937ea3b9439fcd7211217f4b61cbbb` |
| `backend/apps/documents/processing.py` | `1766b0ce200f8c657514ff3618839a10324fdb9686b5e20be3030e66cb95e70d` |
| `backend/apps/documents/rag.py` | `00999edf540ab606523d464babf49d624686c4cded451aaabdf84c19dd30107e` |
| `backend/apps/documents/tasks.py` | `957ecb74cef69e1f59ba8600cd6a73cd7c1c8fd38e2261d3c6c3fdd26c9dad04` |
| `backend/apps/institutions/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `backend/apps/institutions/models.py` | `321b43720a5ce98d804c77ab03b43dc32326f449999959c0745fab7cefb218f1` |
| `backend/config/__init__.py` | `8974a9c493587f508e73f358876ade4f3ab0369012b29ffb14280dbe30f721ce` |
| `backend/config/celery.py` | `6806f905757ccce03b3aca1851779d0f9cabf5fb83954654473b15471880d00a` |
| `backend/config/jobs.py` | `06575fb4709ed2cdc6c32ef5a2ff700d806a1790933157dc63a6a214387fab2d` |
| `backend/config/settings/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `backend/config/settings/base.py` | `10612f401da6176846f93c3d15c6aca2649e075d40754ecb79077e6944559090` |
| `backend/config/settings/evaluation.py` | `2a867c1eb65311029e031d010f9f5d61ef7040f4c5602fb94f19d38d8f96ec1b` |
| `backend/apps/documents/management/commands/evaluate_rag.py` | Duas versões completas pinadas; captura AST equivalente, abaixo. |

### Arquivo misto e exclusões

`evaluate_rag.py` tem SHA-256 `5aa2d5c385c1fdfe409c415da7bfcf21a23fbb31848f4f5a402d40e4032db516` em `44881d0` e `761d434ffd2c4687453dfd8d9127b4e5a75f70f98762bf8582905a0499751aea` em `ff07f4b`/`b77ce5d`. O diff Git mostra somente: opção `compare` na lista de operações, import/argumentos exclusivos de comparação e ramo `handle` exclusivo de `compare`.

O helper verifica primeiro os bytes completos contra essas duas versões. Para comparar a captura entre produtores, remove somente essas três adições da árvore AST e compara o restante, inclusive setup/validação/despacho de run e todos os argumentos de captura. Nem o ramo retirado da projeção pode mudar livremente: o blob completo permanece fixado. Um teste muda esse ramo para alcançar `run` e exige falha. Nenhum arquivo misto é excluído integralmente.

`comparison*.py` e módulos H4 adicionados não pertencem ao caminho projetado de captura. A independência do comparador recebe guarda própria (§9). **Não há lista aberta de exclusões de fontes**: `exclusions` não vazio é recusado; redução do conjunto e mudança da política são testadas.

### Controles de completude

G1-P1: identidade dos 40 blobs e igualdade da projeção de captura nos três produtores; registro de produção exatamente igual ao conjunto independente. O checkout atual também é confrontado com o inventário e blobs, normalizando apenas CRLF→LF; a prova histórica compara bytes Git sem essa normalização.

G1-N1: alteração em sete componentes representativos, incluindo compartilhado/configuração/comando. G1-N2: remoção individual de **cada um dos 41 arquivos**. G1-N3: novo módulo importado por indexing é descoberto; o teste também atualiza temporariamente só o pin do importador, e a completude ainda falha pelo novo nó. G1-N4: exclusão, redução do conjunto e tentativa de esconder captura no ramo compare falham. G1-N5: E-F04, E-F05 e SHA desconhecido são recusados como produtores.

## 8. Registered Producers

| Commit completo | Registro vigente | Evidência estática |
|---|---|---|
| `44881d0cd1deae8f382f0dd19012086bdc2fc113` | `phase-c-hardened` | 40 blobs iguais + projeção de captura equivalente |
| `ff07f4b270c0254d44f657cd40268d360167ebd8` | `phase-c-hardened`, referência E-F04 | idem |
| `b77ce5d86525e84bf30841b7a3eb6ace68bdd048` | `phase-c-hardened` | idem |

Os seis `PRODUCER_FILES` são subconjunto próprio dos 41 arquivos inspecionados. Não se alterou esse contrato de produção nem o registro. Os commits E-F04/E-F05 continuam inelegíveis por `unknown_producer`, mesmo sendo descendentes. A guarda adicional existe apenas nos testes de desenvolvimento; **não foi incorporada à API E-F04** nem à decisão do comparador.

Esta é uma verificação estática das fontes Git declaradas, **não atestação do processo histórico**. A identidade declarada na run não prova que esses arquivos foram efetivamente executados. Igualdade desses blobs não demonstra equivalência de configurações efetivas, dependências instaladas, banco ou provider.

## 9. G2 — Comparator Independence

Imports locais inspecionados: `comparison → digests`; `comparison_schema → comparison`; `comparison_io → comparison + comparison_schema`. A CLI importa comparação apenas no ramo `compare`; a validação importada no topo é o caminho histórico A e não importa H4.

A guarda executa num processo Python novo `-I -B`, com cópia temporária dos quatro módulos e inicializadores vazios do caminho puro inspecionado. Observa chamadas reais de `__import__` e bloqueia qualquer módulo da avaliação fora desses quatro; não depende de busca textual. Exercita `compare_runs`, envelope, validação estrutural/semântica e writer com I/O temporário, exigindo os quatro módulos observados e saída válida.

Controles adversariais introduzem imports H4 reais em cópia descartável: direto em comparison, transitivo em digests e lazy no caminho de elegibilidade. Os três precisam falhar especificamente com `H4_IMPORT_BLOCKED`, antes de produzir o relatório. A CLI legítima é exercitada separadamente pelo teste de consumidores e pela regressão D/D.2.

Alcance: ausência de acoplamento nos módulos/caminhos inspecionados e executados; não prova universal sobre todo import dinâmico possível, setup Django arbitrário ou caminhos não exercitados. Nenhuma H4 é importada/invocada pelo comparador legítimo.

## 10. G3 — G10

Fixtures reutilizam construtores sintéticos históricos D/D.1/D.2, com oráculos explícitos independentes: três runs completas por lado, seis IDs distintos, `run/1` estruturalmente válido, `dirty=False`, split dev, dataset/população/case_digest idênticos, fontes e textos processados iguais, configuração consistente por lado e exatamente um grupo de geração alterado. Há deltas desfavoráveis observáveis; 3+3 permite candidatos no controle positivo.

Positivo: mesmo commit limpo → `verified_same_clean_commit`, `VALID_CONTROLLED`, nenhum blocker, métricas de geração interpretáveis e candidatos pendentes de humano.

Negativo decisivo: commits registrados distintos → `unverified`, `different_commits=True`, `UNVERIFIED`; **único blocker técnico e global = `evaluator_compatibility_unverified`**. Nenhum candidato/melhoria; todas as métricas sem interpretação permitida. Os testes exigem esses fatos e falham se houver blocker anterior não relacionado.

H4 positiva estruturada em metadado adicional tolerado de run/1, ou fingerprint H4 igual com identidade `VERIFIED`, não altera o resultado analítico completo. Não se adiciona campo a comparison/1 nem se chama scorer. Uniformidade sintética aqui é um controle adversarial de não consumo, não uma alegação de reprodução real.

M06-01 e M06-08 alteram somente a atribuição local `same_code` em uma cópia compilada; as mesmas asserções devem detectar a promoção de G10. Não se modifica `compare_runs` legítimo nem se relaxam outros gates para matar o mutante.

## 11. G4 — D-N05

A antiga E+E.1 foi inspecionada somente por leitura no worktree original protegido. Fixtures data-only representam `evaluator` com contrato `evaluator-identity/1`, file_set_id, files, constants, dependencies, provenance e fingerprint, e `system_under_test` com contrato `sut-identity/1`/grupos. Não executam nem reutilizam sua arquitetura rejeitada de fingerprint. Os valores são sintéticos; sua autenticidade ou validade naquele sistema rejeitado não é afirmada.

Distinção essencial: **o validador de entrada `run/1` tolera metadados desconhecidos**. A fixture alcança `load_run` → `validate_run` → comparador real e continua analiticamente idêntica ao caso sem esses metadados. Isto prova não interpretação positiva sem depender de rejeição estrutural anterior. Entre commits distintos G10 permanece como único blocker. Mesmo commit limpo não perde seu comportamento legado.

Já os objetos de **saída comparison/1 são fechados**: inserir campos H4/E+E.1 é recusado pelo schema e validador existentes. M06-06 simula uso indevido de igualdade de fingerprint legado como evidência positiva e é detectado pelo oráculo G10/T10. Sem promoção de `evaluator_compatibility`, comparability, elegibilidade de métricas ou novos candidatos.

## 12. T03 — comparison/1

Contrato congelado: **`clarus.ai-evaluation.comparison/1`**. Hash canônico SHA-256 de todo `comparison_schema.SCHEMA`: `fe82e48e6db4c013a4833d8a4f97fea7d8236d4d6f916ecb5afed01318ad9b0f`.

Envelope exigido: `report_schema`, `analysis_digest`, `analysis`, `comparison_id`, `created_at`. Estados: `VALID_CONTROLLED`, `VALID_END_TO_END`, `LIMITED`, `INVALID`, `UNVERIFIED`. Compatibilidade do avaliador: apenas `verified_same_clean_commit`, `unverified`. Tipos de mudança: ingestion/index/retrieval/prompt/generation/end_to_end. Nenhuma alteração de ordem, valor ou significado.

A guarda do schema inteiro protege campos exigidos/opcionais, enums, consts, objetos fechados e contratos aninhados. Controles comportamentais recusam `/2`, campo obrigatório ausente, tipo de mudança/estado/direção/compatibilidade desconhecidos e campos inesperados no envelope/comparability. A validação semântica permanece exercitada junto da estrutural. M06-05 remove a checagem de enum em cópia compilada e o controle detecta aceitação indevida.

Os opcionais atuais continuam opcionais: metadados D.1 de incidentes/runs e `interpretation_eligibility` D.2 em métricas e pares. Os testes históricos de compatibilidade sem esses diagnósticos são executados na camada 2. Nenhum schema foi adaptado para acomodar fixtures.

### Auditoria explícita dos 22 pontos

| # | Pergunta | Resposta e evidência |
|---|---|---|
| 1 | Identificador comparison/1 mudou? | Não; fonte e digest preservados. |
| 2 | Campo adicionado/removido? | Não. |
| 3 | Enum mudou? | Não. |
| 4 | Estado público mudou? | Não. |
| 5 | Validador ficou mais permissivo? | Não; rejeições e M06-05. |
| 6 | Consumidor alterado? | Não; §13. |
| 7 | Writer produz mesmo contrato? | Sim; round-trip e CLI, sem mudança na fonte. |
| 8 | CLI compatível? | Sim; mesmas entradas/saída e regressões executadas. |
| 9 | G10 relaxado? | Não; negativo isolado e M06-01. |
| 10 | verified_same_clean_commit aceita commits diferentes? | Não. |
| 11 | Comparador consome uniformidade H4? | Não; G2 e igualdade analítica com/sem metadados. |
| 12 | E+E.1 gera compatibilidade positiva? | Não; §11/M06-06. |
| 13 | Produtores ampliados? | Não; conjunto independente e recusa de descendentes. |
| 14 | Guarda ignora arquivo relevante do inventário? | Não; 41 obrigatórios, sem exclusão livre. Limite estático no §7. |
| 15 | Exclusões ocultam mudança relevante? | Não no conjunto protegido; comando tem blob completo fixado. |
| 16 | D-17 aplicado? | Sim; fonte divergente continua INVALID. |
| 17 | D-18 aplicado? | Sim; 2+3 bloqueia geração, retrieval/contexto conservam política própria. |
| 18 | D-19 aplicado? | Sim; candidatos sem confirmação/severidade automática. |
| 19 | LIMITED desbloqueado? | Não; sem atestação individual continua indisponível. |
| 20 | Candidatos novos por evidência H4? | Não; análise inteira idêntica. |
| 21 | Produção antiga modificada? | Não; diff versionado vazio. |
| 22 | Decisão pendente antecipada? | Não; §22. |

## 13. Consumers

Inspeção por referências de imports, chamadas e campos no backend identificou:

| Consumidor efetivo | Contrato exercitado |
|---|---|
| `comparison.validate_run` | Estrutura consumida run/1; desconhecidos não são evidência. |
| `comparison_io.load_run/load_sides` | Leitura JSON limitada, duplicatas e entradas, validação. |
| `comparison_schema.validate` / `SCHEMA` | Schema exportável fechado comparison/1. |
| `comparison_io.validate_comparison` | Schema, identidade analítica, política de métricas e invariantes humanos. |
| `comparison_io.envelope/write_comparison` | Envelope vigente e escrita privada exclusiva/atômica. |
| `evaluate_rag compare` | Leitor de runs, comparador, envelope/writer; resumo `comparison_id`, `comparability`, `conclusion`, `report`. |
| Testes D/D.1/D.2 | Leitura persistida via `json.loads` e validação, estados/campos, CLI, writer e compatibilidade de opcionais. |

**Não foi identificado leitor de produção específico para comparison/1 persistido.** O padrão efetivo encontrado é desserialização JSON + `validate_comparison`, exercitado com bytes escritos e lidos de arquivos temporários. Não se inventou um reader novo para preencher essa ausência.

Um controle recupera o writer/validador/schema/comparador/digests de `ff07f4b` por blobs Git, executa-os em processo puro e produz comparison/1 com runs sintéticas. O validador atual lê esse resultado sem reescrevê-lo. Não é um relatório de experimento real histórico nem comprova compatibilidade universal. Os relatórios históricos versionados não foram modificados ou reserializados.

**Nenhum consumidor externo foi comprovado pela inspeção disponível.** Isso não demonstra que não existam consumidores externos.

## 14. Historical Regression

**668 passed**, nenhum failed/skipped, **18,05 s** pytest (**19,55 s** incluindo inicialização do harness), exit 0. Execução única dos três arquivos D/D.1/D.2, log `/tmp/ef06-layer2.log`.

Cobertura diretamente afetada inclui: contratos D-01–D-40; writer/CLI e proteção de destinos; fonte documental, LIMITED, commits/dirty, população/dataset, suficiência de evidência, elegibilidade por dimensão; correções D.1 e matriz D.2, contradições, independência/retries/duplicatas, candidatos/revisão humana, metadados opcionais e validação de saídas contraditórias. Os IDs de testes históricos D17/D18/D19 não são confundidos com os identificadores das decisões arquiteturais D-17/D-18/D-19.

## 15. Adversarial Tests

Todos os casos abaixo são controles efetivamente presentes; a proteção Git EF06-27 é auditoria da sessão, não teste pytest que modifica worktrees.

| ID | Cenário | Controle/oráculo |
|---|---|---|
| EF06-01 | Blobs invariantes | `test_registered_source_invariance` e pins independentes. |
| EF06-02 | Blob alterado | `test_relevant_blob_mutation_detected`, sete componentes. |
| EF06-03 | Arquivo ausente | `test_missing_protected_file_detected`, 41 remoções. |
| EF06-04 | Dependência nova | `test_new_dependency_cannot_be_silently_omitted`, inclusive pin do importador atualizado isoladamente. |
| EF06-05 | Exclusão indevida | `test_unjustified_exclusion_detected` e política congelada. |
| EF06-06 | Produtor desconhecido | `test_unknown_producer_not_admitted` e M06-04. |
| EF06-07 | Independência H4 | Probe legítimo em processo novo. |
| EF06-08 | Acoplamento H4 | Imports direto, indireto e lazy reais em cópia temporária. |
| EF06-09 | Mesmo commit limpo | `test_same_clean_commit_positive_legacy`, sem blockers. |
| EF06-10 | Commits diferentes | `test_g10_different_registered_commits_even_with_evidence`, único blocker G10. |
| EF06-11 | H4 positiva | Mesmo negativo isolado com H4 estruturada e fingerprint igual. |
| EF06-12 | Relaxamento G10 | M06-01, falha específica de promoção. |
| EF06-13 | Metadados E+E.1 | Reader real tolera; análise completa inalterada. |
| EF06-14 | Promoção E+E.1 | M06-06 detectado. |
| EF06-15 | comparison/1 válido | Validação estrutural/semântica e round-trip. |
| EF06-16 | comparison/2 | `invalid_report('version')` recusado. |
| EF06-17 | Enum desconhecido | Enum/state/direction/compatibility recusados. |
| EF06-18 | Campo indevido | Envelope e comparability fechados. |
| EF06-19 | Corpus incompatível | INVALID, sem candidatos e nenhuma métrica interpretável. |
| EF06-20 | Repetições insuficientes | 2+3: geração suprimida, retrieval/contexto preservados. |
| EF06-21 | Candidato indevido | G10/INVALID/D-18 não emitem candidatos métricos proibidos; D-19 exige humano. |
| EF06-22 | LIMITED sem atestação | Continua UNVERIFIED e `limited_available=False`. |
| EF06-23 | CLI | Saída persistida e stdout comparados com oráculo explícito. |
| EF06-24 | Writer | JSON persistido idêntico ao envelope válido. |
| EF06-25 | Reader histórico | Saída do writer Git histórico aceita, bytes preservados; opcionais históricos na camada 2. |
| EF06-26 | H4 sem efeito | Igualdade analítica integral com/sem H4; corpus, repetições, contradições, LIMITED, população, dataset e dirty conservados. |
| EF06-27 | Git | Quatro worktrees/14 arquivos/índices/lock conferidos, §25. |

## 16. Mutation Tests

Uma mutação por execução de controle; compilação de cópia de fonte em namespace próprio ou cópia temporária com processo novo. O oráculo passa no legítimo, falha no mutante pela propriedade e passa novamente no legítimo. Sem mudanças permanentes, staging ou commits.

| ID | Mutação | Oráculo esperado |
|---|---|---|
| M06-01 | `same_code` deixa de exigir commit único | Asserção `G10 must not promote different commits`, 3+3/único blocker. |
| M06-02 | Helper `verify_blobs` ignora conteúdo | Blob indexing alterado é indevidamente aceito; obrigação de hash detecta. |
| M06-03 | Helper `verify_blobs` pula arquivo ausente | Remoção indexing indevidamente aceita; obrigação de presença detecta. |
| M06-04 | Registro finito substituído por admissão de descendente Git | Descendente real E-F04, ancestralidade e blobs reais; oráculo exige `unknown_producer`. |
| M06-05 | Schema ignora enum | Tipo de mudança desconhecido aceito; controle contratual detecta. |
| M06-06 | Fingerprint E+E.1 igual promove `same_code` | Oráculo G10/T10 detecta promoção sem blocker anterior. |
| M06-07 | Elegibilidade ignora mínimo D-18 | Geração com 2+3 emite candidato indevido; controle falha por candidato de geração. |
| M06-08 | Uniformidade H4 promove `same_code` | Oráculo G10/T10 detecta promoção entre commits distintos. |

**8/8 mutantes M06 detectados**, zero sobreviventes, zero equivalentes e zero não executados nessa matriz. Os três controles adicionais de acoplamento H4 também foram detectados. Execução final dos 101 testes: exit 0, sem falha de setup mascarando detecção; log `/tmp/ef06-layer1-vfinal.log`.

M06-02/03 são controles da obrigação de conteúdo/presença no helper de testes, adicionalmente à guarda integrada dos 41 arquivos; não fingem medir mutações em código de produção inexistente. M06-04 usa o transporte de blobs fornecido apenas no namespace mutante, com bytes Git reais, para não depender da resolução de paths administrativos pelo Git Windows. Mutações de imports são três controles adicionais (§9), além das oito M06.

## 17. Test Layers

Ambiente existente: CPython 3.13.15 Windows AMD64, pytest 9.1.1, Django 6.1.2, executáveis `../Clarus/venv/Scripts/python.exe` e `ruff.exe`, chamados pelo WSL. Nenhuma instalação ou mudança de dependência.

Harness privado `/tmp/ef06-run.py`: settings `config.settings.test`; DB sintético `clarus_ef06_offline`, host `127.0.0.1:1`, usuário/senha sintéticos; chave OpenAI vazia. Bloqueia conexão de socket, construção de clientes OpenAI e `BaseDatabaseWrapper.ensure_connection` no processo de testes. Fixtures aprovadas continuam usando seus fakes. Filhos dos probes puros importam apenas código de comparação; não executam provider/DB. Os subprocessos WSL usados pela guarda só leem Git.

Comando reproduzível das suítes, com o harness descrito:

```bash
../Clarus/venv/Scripts/python.exe -u -c "import sys; exec(sys.stdin.read())" \
  backend/tests/test_evaluation_phase_ef06.py \
  backend/tests/test_evaluation_phase_ef06_sut.py \
  backend/tests/test_evaluation_phase_ef06_mutations.py -q --tb=short \
  < /tmp/ef06-run.py
```

A camada 2 troca os três paths pelos arquivos `test_evaluation_phase_d.py`, `test_evaluation_phase_d1.py`, `test_evaluation_phase_d2.py`. Nenhuma suíte pesada foi lançada simultaneamente a outra.

| Camada/check | Resultado | Duração registrada | Log privado |
|---|---|---|---|
| 1 — E-F06 final, pós-refinamento M06-04 | **101 passed**, 0 failed/skipped; inclui G1/G10/D-N05/schema, consumidores e mutações | **32,16 s** pytest; **33,40 s** harness | `/tmp/ef06-layer1-vfinal.log` |
| 2 — D + D.1 + D.2 completas | **668 passed**, 0 failed/skipped | **18,05 s** pytest; **19,55 s** harness | `/tmp/ef06-layer2.log` |
| Ruff `check .` | All checks passed, exit 0 | **0,60 s** | `/tmp/ef06-ruff-check.log` |
| Ruff `format --check .` | **454 files already formatted**, exit 0 | **0,52 s** | `/tmp/ef06-ruff-format.log` |
| `python manage.py check`, via entrypoint real e settings test/guardas offline | **System check identified no issues (0 silenced)**, exit 0 | **4,42 s** | `/tmp/ef06-django-check.log` |
| `git diff --check` e whitespace dos cinco novos arquivos | Sem erros | Sem medição separada | Conferência final |

**769 testes distintos aprovados** nas duas camadas finais; rodadas intermediárias não são somadas. A rodada pré-refinamento de 101 testes levou 49,63 s (50,81 s harness), log `/tmp/ef06-layer1-final.log`; a anterior de 97 levou 26,28 s (27,35 s harness), log `/tmp/ef06-layer1-v3.log`. Duração variável do host não altera limites/asserts. As duas suítes finais emitiram um warning de pytest/anyio já descrito no §18.

Migrations não aplicáveis ao delta: nenhum modelo/migration/configuração de produção mudou. Nenhuma migration foi gerada/aplicada; o check Django não afirma verificação de histórico de migrations PostgreSQL.

Camada 3 (E-F04/E-F05 completas, A–C e E-F02/E-F03) **não executada**: zero delta de produção/dependência compartilhada; nenhuma guarda exige scorer real; nenhum teste focal indicou regressão. Inspeção de registro e teste de recusa de produtor não equivalem a executar uma reavaliação H4. Não se atribui passe às suítes omitidas. Não há alegação de aprovação E-F06 por esses resultados.

## 18. Legacy Failures

A fragilidade E-F02 `test_prohibited_module_is_detected[openai]` é documentada na revisão independente: passa no host ocioso e falha por margem de tempo sob carga, inclusive na base. Não foi executada nesta E-F06, por ausência de gatilho da camada 3. Nenhum timeout/asserção foi alterado. Não se apresenta esse teste como passe nem se repete a atribuição incorreta de execução ociosa do relatório E-F05.

Falhas de desenvolvimento do novo harness: primeira rodada parou em digest de schema ainda placeholder (16 passaram); segunda parou na leitura do path administrativo com encoding padrão Windows (27 passaram). Corrigidos somente nos arquivos novos: digest congelado e leitura explícita UTF-8. Rodada seguinte: 97 passaram. A ampliação focal seguinte passou 101; resultados finais pós-refinamento da mutação de ancestralidade estão no §17. Não houve falha nova comprovada de produção. Warning pytest de reescrita de `anyio` previamente importado pelo harness não é falha de teste.

## 19. E-F05-C01

Permanece fora do escopo. F-01 LOW (relatório E-F05 desatualizado/atribuição da carga) e F-02 LOW (cleanup de snapshots com todas as runs inelegíveis oculta `snapshot_failed` em `not_applicable`) não foram corrigidos. Não se alterou controlador, predicado ou relatório E-F05. Os dois estados desse finding continuam não positivos. O tratamento pertence à C01 separada, especialmente antes de integração que exponha essa distinção.

## 20. Preservation

Fases A–D e E-F01–E-F05 preservadas por ausência de delta nos arquivos preexistentes; regressões D/D.1/D.2 executadas, demais suítes explicitamente não executadas. Nenhum comparador, schema, scorer, identidade E-F03, reavaliação E-F04 ou predicado/controlador E-F05 alterado. Não se ampliou `PRODUCERS`/`PRODUCER_FILES` nem se adicionou módulo de produção E-F06.

Nenhum artefato operacional novo, baseline real ou relatório ad hoc foi versionado. JSONs das fixtures/CLI e cópias mutantes usam somente diretórios temporários pytest. Não se lançou operação real de captura ou H4. Não houve staging, commit, push, PR, merge, rebase, amend, reset, clean, gc, prune, remoção de lock ou alteração de identidade Git.

## 21. Limitations

1. Fontes Git corroboram identidade estática de um conjunto finito; não autenticam produtor nem o processo histórico. `commit`/`dirty` são autodeclarados nas runs.
2. A guarda não atesta Django inteiro, módulos inicializados por mecanismos dinâmicos, estado em memória/monkeypatch, DB, bibliotecas externas/nativas, sistema operacional, configuração efetivamente aplicada ou comportamento do provider.
3. O inventário é conservador e exige revisão quando uma dependência legítima mudar. Seus pins não são uma nova identidade operacional ou permissão para comparar commits.
4. G2 cobre imports/caminhos efetivamente inspecionados e exercitados, sem prova universal de importação dinâmica.
5. H4 continua limitada ao host controlado, evidências contemporâneas, verificações amostrais/TOCTOU e limites de proveniência já documentados. Nenhum desses riscos foi resolvido pela E-F06.
6. Sem runs reais aprovadas, experimentos pagos, holdout, baselines ou consumidores externos demonstrados. Fixtures são sintéticas e dev; exemplos históricos são produzidos de código Git sobre essas fixtures.
7. Plataforma testada: Windows Python com objetos lidos pelo Git WSL. Não se promete execução nativa POSIX de todo pytest ou compatibilidade cross-host não verificada. Testes dependem da disponibilidade local dos objetos Git registrados.
8. Testes protegem regressões revisáveis; alteração coordenada de código de teste e oráculos não é impedida criptograficamente.

## 22. Pending Decisions

D-N06-A/B/C têm o alcance conservador aprovado aqui. Uma **D-N06 futura**, específica à nova semântica, ainda será necessária se houver evolução; não se interpreta D-N06-C como sua aprovação. Integração H4/T10 continua sem feature definida e depende de atribuição explícita e revisão própria.

Permanecem D-N09 (aceitação de riscos), D-N10 (pacote pré-baseline), PD-09 (baselines), forma definitiva PD-10 (retenção/compartilhamento), LIMITED/atestação individual, novos produtores/código SUT diferente, cross-host, política de provider, baselines reais e publicação. Não se antecipa desenho de `/2` ou refatoração de reader.

## 23. Acceptance Criteria

| AC | Resultado | Evidência |
|---|---|---|
| AC-01 | Atendido | EF06-S/S3, §§4–6. |
| AC-02 | Atendido | D-N06-A/B/C com limites, §§4/6/22. |
| AC-03 | Atendido | Nenhum novo contrato público; delta somente testes/documentação. |
| AC-04 | Atendido | Schema/semântica/fontes intactos, §§12–14. |
| AC-05 | Atendido no escopo estático comprovado | 41 fontes dos três produtores, §§7–8. |
| AC-06 | Atendido | Alterações e 41 ausências, completude e pins. |
| AC-07 | Atendido | Registro finito e M06-04. |
| AC-08 | Atendido | G10 isolado, M06-01. |
| AC-09 | Atendido | H4 sem efeito analítico, M06-08. |
| AC-10 | Atendido | D-N05 alcança lógica real e M06-06. |
| AC-11 | Atendido | D-17/18/19, testes focais e D/D.1/D.2. |
| AC-12 | Atendido | Consumidores reais, §13; ausência de reader específico explicitada. |
| AC-13 | Atendido | Matriz e oito mutações críticas, §§15–17. |
| AC-14 | Atendido | H4 preexistente sem delta. |
| AC-15 | Atendido | Nenhum novo artefato operacional persistente; somente fixtures temporárias. |
| AC-16 | Atendido | Proveniência autodeclarada preservada, §§8/21. |
| AC-17 | Atendido | Nenhuma integração T10. |
| AC-18 | Atendido | Nenhuma comparação de versões arbitrárias do RAG. |
| AC-19 | Atendido | Nenhum holdout ou chamada paga; fakes e guardas offline. |
| AC-20 | Atendido | Preservação dos quatro worktrees, §25. |
| AC-21 | Atendido | Staging vazio, HEAD sem alteração e sem push. |
| AC-22 | Atendido | Relatório de 26 seções, auditoria explícita, resultados/limites. |

## 24. Files Changed

Somente cinco arquivos novos, sem arquivos preexistentes modificados:

| Arquivo | Justificativa |
|---|---|
| `backend/evaluation/PHASE_E_F06_REPORT.md` | Contrato S3, decisões, inventário, auditoria e resultados. |
| `backend/tests/ef06_support.py` | Pins independentes, leitura Git real, projeção de captura, inventário de imports e compilação isolada de mutações. Restrito a testes. |
| `backend/tests/test_evaluation_phase_ef06_sut.py` | G1, completude/ausências/exclusões, registro finito e M06-02/03/04. |
| `backend/tests/test_evaluation_phase_ef06.py` | G10/D-N05/H4, schema/semântica D, writer/reader efetivo/CLI e saída do código histórico. |
| `backend/tests/test_evaluation_phase_ef06_mutations.py` | M06-01/05/06/07/08 e imports H4 adversariais em cópia descartável. |

Arquivos novos inspecionados separadamente, pois `git diff` não os mostra. Nenhum manifesto operacional, relatório antigo ou golden foi atualizado.

## 25. Git Final State

Branch E-F06 `feat/bk-020-e-f06-report-compatibility`, HEAD `0be3f136b0b98b80e68d7ff3a82f4d3c8910a88d`. `git status --short`: exatamente os cinco arquivos novos listados no §24, todos `??`. `git diff --stat`, `git diff --name-status` e `git diff --cached --name-status`: vazios. Untracked inspecionados por conteúdo; nenhum outro arquivo de entrega. Não há staging nem commit novo.

`git worktree list --porcelain` contém os quatro anteriores mais E-F06; HEADs, branches e lock E-F01 iguais ao baseline. `/tmp/ef06-preservation-after.json` é idêntico ao snapshot inicial em todos os campos: conteúdo dos 14 arquivos do original, quatro status, HEADs, branches e **quatro hashes binários dos índices**. Nenhuma divergência ou procedimento de restauração.

| Worktree | HEAD final | Working tree / staging |
|---|---|---|
| `Clarus` | `ff07f4b` | mesmos 7 modificados + 7 untracked, bytes idênticos; staging vazio |
| `clarus-bk020-e-f01` | `b77ce5d` | limpo, lock intacto; staging vazio |
| `clarus-bk020-e-f04` | `6b86603` | limpo; staging vazio |
| `clarus-bk020-e-f05` | `0be3f13` | limpo; staging vazio |
| `clarus-bk020-e-f06` | `0be3f13` | somente os cinco untracked desta entrega; staging vazio |

Confirmado: produção/schema/comparador/scorer e registro de produtores sem alterações; nenhum relatório operacional no delta, nenhuma nova versão pública, nenhuma integração T10. Nenhum staging, commit ou push realizado. Locks administrativos não foram editados/removidos.

## 26. Final Status

**READY FOR INDEPENDENT REVIEW**

Esse estado significa somente prontidão para revisão independente posterior do Claude Code. Não significa aprovação técnica independente da E-F06, aceitação de riscos, autorização de integração, baseline, publicação ou produção.
