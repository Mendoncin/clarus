# BK-020 — Fase E: Contrato Arquitetural da Fronteira do Avaliador (E-F01)

## 1. Executive Summary — finalidade, autoridade e estado

Esta entrega executa exclusivamente a E-F01: contrato documental da arquitetura-alvo **H4 mínima — núcleo de pontuação Django-free em processo isolado, seguido de reavaliação offline uniforme de observações congeladas**. A aplicação uniforme depende de comprovação futura da suficiência das observações e da reprodução fiel dos resultados. Este documento reúne contrato e relatório de execução; não descreve H4 como funcionalidade implementada.

A autoridade para D-N01, D-N02, D-N03 e D-N08 é a autorização E-F01 do proprietário nesta rodada. A pré-análise independente fundamenta o diagnóstico, mas suas recomendações restantes não são decisões de produto. A revisão independente deste contrato ainda não ocorreu. Aprovação documental não significa isolamento, identidade, reavaliação, equivalência golden, validação empírica ou baseline aprovados.

**Avaliador identificado** significa exclusivamente o núcleo que determina a pontuação a partir de entradas explícitas. **SUT** significa o sistema observado: ingestão/processamento, índice, retrieval e geração RAG, com configurações e proveniência próprias. Captura e comparação são responsabilidades distintas do núcleo. O critério de sucesso futuro é demonstrar a mesma semântica de avaliação sob entradas equivalentes e ambiente contratado, sem exigir equivalência de tudo que `django.setup()` possa carregar.

Escopo desta execução: leitura de fontes, inventário Git com SHA-256, criação de branch/worktree independente a partir de `ff07f4b`, escrita deste Markdown e auditoria documental. Não há código, novos testes executáveis, dependências, infraestrutura, execução OpenAI, baseline, staging, stash, restauração, commit ou push. E-F02 só poderá começar após revisão independente e aprovação da E-F01.

## 2. Approved Decisions — quadro de autoridade

| Decisão | Estado e obrigação contratual |
|---|---|
| D-N01 | Aprovada nesta rodada: avaliador identificado é o núcleo de pontuação, não o runtime Django completo. |
| D-N02 | Aprovada nesta rodada: arquitetura-alvo aplica o mesmo núcleo aos dois lados offline; execução uniforme condicionada à prova de suficiência e equivalência. |
| D-N03 | Aprovada nesta rodada: isolamento efetivo em processo separado; separação apenas de módulos não atende. |
| D-N08 | Aprovada nesta rodada: preservar integralmente E+E.1 no original e desenvolver em worktree independente de `ff07f4b`, sem commit de preservação. |
| E-D01 | Anteriormente aprovada, reinterpretada sob D-N01: identidade verificável do núcleo e do SUT, separadas; arquivos relevantes, constantes explícitas, versões e fecho efetivo do núcleo. |
| E-D02 | Anteriormente aprovada: LIMITED adiado; sem `anchor-revalidation/1` ou atestação parcial. |
| E-D08 | Anteriormente aprovada: dataset/splits preservados, política restritiva de holdout e limitações metodológicas explícitas (§17). |
| PD-10 núcleo | Anteriormente aprovado: privacidade restritiva; runs brutas privadas, derivados somente após sanitização e revisão; retenção/compartilhamento definitivos pendentes. |
| D-15/17/18/19 | Anteriormente aprovadas: artefatos privados, identidade por hashes-fonte, repetições independentes, interpretação e severidade humana (§17). |
| PD-00–08 e PD-11–14 | Ratificadas na Fase D; permanecem vigentes, inclusive elegibilidade por dimensão e consumidores de relatórios. |

D-N04/05/06/07/09/10, PD-09 e PD-10 definitivo permanecem pendentes (§18). O texto histórico de `PHASE_D.md` no commit-base antecede as aprovações E; a autorização atual determina o estado vigente, sem editar retrospectivamente esse documento ou atribuir aprovação a Claude/Codex.

## 3. Sources Consulted — fontes efetivamente inspecionadas

| Fonte | Consulta e uso nesta E-F01 |
|---|---|
| Autorização E-F01 do proprietário | Missão completa, decisões, critérios AC-EF01-01–25 e condições de parada; fonte normativa prioritária. |
| Claude Code, **BK-020 Fase E: pré-análise arquitetural da identidade do avaliador** | Recuperada somente para leitura na transcrição local da sessão `6fcb45e1-7eea-4fcf-977b-1b554644d339`, mensagem assistant na linha 253, bloco 0, timestamp `2026-11-24T14:15:48.168Z`. SHA-256 do texto UTF-8 extraído: `2f3c121be23354a9ece00db7f7a19c25c6be7f50feaf664ef83d53e54a4c58df`. Inspecionados §§1, 4, 8, 9, 11, 12, 14–19 e 21–26. §8 trata do diagnóstico estrutural; as definições de confiança estão no §9 desta fonte. |
| `backend/evaluation/PHASE_E_REPORT.md` do **original** | Inspecionados introdução/§§1–6 e E.1.1–E.1.8/E.1.19: resultados e remediações históricos E+E.1, limitações AST e incompatibilidade F-07. Contagens históricas não foram reexecutadas nem tratadas como aprovação independente. |
| `backend/evaluation/PHASE_E.md` do **original** | Inspecionados trechos de decisões, E-D02/E-D08/PD-10, riscos e F-07 como evidência histórica. Nenhum conteúdo ou implementação foi copiado automaticamente. Este contrato foi redigido para a arquitetura aprovada atual. |
| Documentação A–D em `ff07f4b` | Inspecionados contratos relevantes de `README.md`, `PHASE_B.md`, `PHASE_C.md`, `PHASE_D.md`, `PHASE_D2_REPORT.md` e `datasets/v1/CHANGELOG.md` em `backend/evaluation/`: métricas, validação, D-21/22/25, compatibilidade e políticas D. |
| Código e testes aprovados em `ff07f4b` | Leitura de `runner.evaluate_observation`, persistência por caso, `corpus.Corpus.prepared/load_corpus`, `contracts.prepare_case` e tipos, `adapters.ObservationAdapter` e extração pura em `apps/documents/evaluation/`; leitura de testes fake relevantes C e inventário dos oráculos B. Somente inspeção, sem execução nesta rodada. |
| Git e filesystem | Comandos de status, branch, HEAD, diff, cached, untracked, worktree, disponibilidade do commit e dos destinos; hashes dos 14 arquivos/index. Nenhum `AGENTS.md` aplicável encontrado no repositório, ancestrais ou novo worktree. |

A transcrição integral e os relatórios históricos não foram adicionados ao novo worktree. Caminhos absolutos privados não são publicados aqui. A fonte propunha commit de preservação e `comparison/2`; a autorização atual substitui a primeira proposta por preservação sem commit e mantém a segunda pendente. Qualquer passo intermediário de separação de módulos não dispensa D-N03 na E-F02. Nenhuma recomendação de código reutilizável em §18 autoriza transportar o delta E+E.1.

## 4. Original Repository Baseline — inventário preservado

Original: diretório irmão `Clarus`; branch `feat/bk-020-ai-evaluation`; HEAD completo `ff07f4b270c0254d44f657cd40268d360167ebd8`. Estado inicial: **7 modificados + 7 untracked; nenhum staged**. O commit informado corresponde ao objeto commit disponível. Não houve divergência do inventário esperado.

Foram executados no original os comandos de leitura `git status --short`, `git branch --show-current`, `git rev-parse HEAD`, `git diff --name-status`, `git diff --cached --name-status`, `git ls-files --others --exclude-standard` e `git worktree list`. Os hashes abaixo são dos bytes efetivos de cada arquivo, sem normalização de EOL; não são fingerprints de avaliador. ` M` indica modificação só na árvore de trabalho; `??` indica untracked. Todos os 14 caminhos existem como arquivos.

| Caminho relativo ao original | Git inicial/final | Existe antes/depois | SHA-256 antes = depois |
|---|---|---|---|
| `.gitignore` | ` M` / ` M` | Sim / Sim | `a259b6d116b35e5f08579ca9c7f36fe95025c8468933e1c543637253eea96d9b` |
| `backend/apps/documents/evaluation/comparison.py` | ` M` / ` M` | Sim / Sim | `ef077a0f462e31172c5c233081d2681fdd117535fc16adaf128539de6a99f0f4` |
| `backend/apps/documents/evaluation/comparison_schema.py` | ` M` / ` M` | Sim / Sim | `0b14b131ad656cca9dea333e11c4f5b65587e1cc449c4c270d90632dba113d12` |
| `backend/apps/documents/evaluation/runner.py` | ` M` / ` M` | Sim / Sim | `3e8a09a1b9ab360bde189ed7841c53272ca07530c4fd3f0448bb6174c3770d4b` |
| `backend/evaluation/PHASE_D.md` | ` M` / ` M` | Sim / Sim | `e0d9ae4c348d43e02865ae5ab3ec24692a70cda9bf78e0b0cb280eeba3ec97c0` |
| `backend/tests/test_evaluation_phase_d.py` | ` M` / ` M` | Sim / Sim | `00f989dccbe681a6afafffc5ccdc61db20e9bde99cf1adc1491a697d42d83cff` |
| `backend/tests/test_evaluation_phase_d2.py` | ` M` / ` M` | Sim / Sim | `eb9ecd2eddbd07123315b34716622955d7e6364941fc0c0451987b06d09d25d7` |
| `backend/apps/documents/evaluation/identity.py` | `??` / `??` | Sim / Sim | `d5950d3eb14e1ecb09d81c4949cd07953a44ed53d7b652706e12e383b9be40d2` |
| `backend/evaluation/PHASE_E.md` | `??` / `??` | Sim / Sim | `1f280f0dcf7d35ed274c19b47a8c35b98c321a006954d73c57947e3fb39c1b11` |
| `backend/evaluation/PHASE_E_REPORT.md` | `??` / `??` | Sim / Sim | `3da3a9ae29af15895b9a63419f19c97b2cb62dbbaa5378be8a9c64c1a36db8b3` |
| `backend/tests/test_evaluation_phase_e.py` | `??` / `??` | Sim / Sim | `7458d1a43f8fb1d3293606fa57926c22cf9c857b4b99d813b039b2d3173f49e0` |
| `backend/tests/test_evaluation_phase_e1.py` | `??` / `??` | Sim / Sim | `b399e229550fde68c264a457143a7839fa04f8ecee84ffee79913ad25fd0bf95` |
| `backend/tests/test_evaluation_phase_e1_mutations.py` | `??` / `??` | Sim / Sim | `0e9418baff94937faee7f2d366310f91bdea4d313deba8dc6634945d14ec271b` |
| `backend/tests/test_evaluation_phase_e_mutations.py` | `??` / `??` | Sim / Sim | `f98882d4d0297d4ae9b0146cab6d42f1e68a64f6154b9d04e7ffe0727019b47f` |

O index inicial não contém delta staged. Seu SHA-256 de preservação é `0a32e49d035e202cecd216b441a5b5229b6a95e56e7010cd2e8a220d726d7908`. O relatório registra somente caminhos relativos, estados, existência e hashes, sem conteúdo dos arquivos.

## 5. Worktree Creation — D-N08

Antes da criação foram verificados: branch inexistente, destino irmão inexistente e sem symlink, nenhum worktree registrado nesse destino, commit-base disponível e HEAD original correto. Nenhum trabalho existente foi sobrescrito ou reutilizado.

Comando efetivamente utilizado a partir do original:

```bash
git worktree add -b feat/bk-020-e-f01-evaluator-boundary ../clarus-bk020-e-f01 ff07f4b
```

Destino: `../clarus-bk020-e-f01`, irmão de `Clarus`; branch `feat/bk-020-e-f01-evaluator-boundary`; base `ff07f4b270c0254d44f657cd40268d360167ebd8`. A verificação de branch/HEAD/status confirmou árvore inicialmente limpa. `backend/evaluation/PHASE_E.md` não existia no commit-base nem no novo worktree antes desta entrega. O delta E+E.1 não foi incorporado.

A única alteração administrativa compartilhada foi a criação dos metadados Git da branch/worktree. O checkout da base ocorreu apenas no novo worktree. No original não houve add, stash, reset, clean, restore ou checkout de arquivos; tampouco houve commit ou cópia de seu delta.

## 6. Original Preservation — verificações antes/depois

A verificação após criar o worktree e antes de escrever confirmou a mesma branch, HEAD, lista/status dos 14 caminhos, existência, hashes e staging vazio. O index permaneceu byte a byte idêntico ao hash do §4. Após uma interrupção do servidor, as mesmas propriedades foram novamente conferidas antes de continuar, sem repetir a criação.

**Verificação final: preservação confirmada.** Foram comparados os bytes finais dos 14 arquivos com os hashes do inventário inicial do §4, além de branch, HEAD, status completo, existência e staging. Todos coincidem; 7 modificados e 7 untracked, nenhum staged. O SHA-256 do index também coincide integralmente. Não houve divergência nem procedimento de restauração. Os hashes não foram recalculados como um novo baseline para esconder alterações.

## 7. Architectural Choice — por que H4 mínima

O diagnóstico é estrutural: no processo Django, inicializadores, logging, `AppConfig.ready()`, signals, settings e código importado anteriormente podem modificar módulos em memória. O fecho estático a partir de uma lista de arquivos não representa todos esses canais. Acrescentar mais arestas AST não prova identidade da implementação efetivamente executada nesse processo.

| Alternativa analisada | Motivo para não fundamentar a garantia aprovada |
|---|---|
| Auditoria ampliada de imports in-Django | Pode apoiar diagnóstico conservador, mas não fecha a influência do estado compartilhado; não é prova completa da pontuação. |
| Módulo puro chamado in-process | Facilita extração, mas continua sujeito a monkeypatch/setup do capturador; insuficiente para D-N03. |
| Reavaliação sem isolamento | Uniformidade do nome/função não impede influência do runtime hospedeiro. |
| Ambiente reproduzível completo, isoladamente | Não separa captura e pontuação; infraestrutura ampla não foi autorizada. |
| H4 mínima | Torna a fronteira da pontuação finita e verificável em processo próprio; usa ambiente mínimo declarado e reavaliação uniforme sob prova, sem alegar atestação integral do SUT. |

H4 mínima exige identificar e controlar o ambiente relevante (§§10/13); o nível detalhado de reprodução ambiental ainda depende de D-N04. Não autoriza container, lockfile, dependências ou infraestrutura nesta E-F01. A escolha aprovada também não constitui aceitação formal de todos os riscos (D-N09).

## 8. Trust Boundary — quatro responsabilidades e invariantes

```mermaid
flowchart LR
    A["A: Captura Django / SUT"] --> B["B: Observações congeladas privadas"]
    B --> C["C: Pontuação em processo separado"]
    G["Corpus, dataset e entradas explícitas validados"] --> C
    C --> D["D: Comparabilidade, políticas D e T10"]
```

Diagrama da arquitetura-alvo; nenhuma seta implica integração já implementada. Os dois lados da comparação percorrem o mesmo núcleo C. A entrada em C é uma fronteira de dados, não passagem de objetos vivos ou memória do capturador.

| Fronteira | Responsabilidade e término da responsabilidade |
|---|---|
| **A — Captura Django/SUT** | Prepara ambiente, Institution/Assistants sintéticos, processamento/indexação, retrieval e geração; usa banco/provider; aplica autorização e isolamento institucional; observa ranking, contexto efetivo, fontes, resposta/status; registra configurações e proveniência. Termina ao entregar observações explícitas com correspondência a corpus/dataset. A validação de posse com ORM é captura, não pontuação. |
| **B — Observações congeladas** | Preserva o que foi observado: ranking diagnóstico, contexto efetivo, fontes, resposta/status, identidades documentais, spans, metadados e evidência de vínculo a corpus/dataset. São entradas, não métricas. Não regenera dados silenciosamente; não chama RAG para preencher lacunas nem inventa ranking/resposta/contexto. |
| **C — Pontuação isolada** | Começa ao receber dados explícitos, preparar/validar contratos puramente necessários e aplicar as métricas aprovadas. É Django-free, determinística no ambiente contratado, sem banco, rede, OpenAI, settings de produção, captura ou efeitos no SUT. Sua saída é avaliação, não aprovação de comparação. |
| **D — Comparabilidade** | Orquestra aplicação do mesmo núcleo identificado sobre baseline/candidate congelados; analisa diferenças; aplica D-17/18/19 e políticas de elegibilidade D; conserva inconclusividade; produz diagnósticos e candidatos T10 somente quando autorizados. Consumir métricas não torna o comparador parte do núcleo. |

**Invariantes exigidos:** mudanças em A podem mudar observações e exigem rastreabilidade/comparabilidade próprias; não mudam automaticamente a identidade de C. B nunca substitui uma observação por execução nova. C não chama A ou D para obter informação implícita. D não elimina gates porque C é uniforme. Identidade do avaliador aplicado e identidade do SUT são conceitos separados, sem fingerprint combinado.

## 9. Scoring Interface — contrato conceitual, não API implementada

```python
score(
    prepared_case,
    ranking_rows,
    context_rows,
    source_rows,
    response,
    insufficiency_answer,
    comparable,
) -> evaluation
```

Esta é uma assinatura conceitual independente da implementação. E-F02 poderá concretizar nomes/tipos minimamente, sem perder dados, explicitude ou semântica. Não existe `score` implementado nesta rodada. Preparação offline e adaptação de dados pertencem à fronteira contratada quando determinam a pontuação; não podem importar a captura para obter objetos.

| Entrada | Conteúdo, validação e limite |
|---|---|
| `prepared_case` | Caso preparado a partir de dataset/corpus validados, textos processados, evidências/grupos required/supporting/adversarial, spans e comportamento esperado. Conserva identidade/digests e catálogo global adversarial. Instanciar estrutura manualmente não substitui validação completa (§11). |
| `ranking_rows` | Retrieval diagnóstico ordenado: documento estável, offsets, texto e IDs/ranks quando observados. Não é automaticamente o contexto do modelo; não ordenar corretivamente nem completar posições ausentes. |
| `context_rows` | Chunks efetivamente selecionados para contexto, com documento/span/texto observados. Não reconstruir a partir do ranking. |
| `source_rows` | Fontes efetivamente reportadas pelo RAG, traduzidas para chaves estáveis e escopo explícito. Presença não demonstra citação, uso ou sustentação da resposta. |
| `response` | Resposta observada: status e texto necessário aos checks determinísticos; metadados de geração/erro somente quando contratados e comprovados. Não tratar `answered` como resposta substantiva. |
| `insufficiency_answer` | Valor efetivo canônico explícito, com proveniência; não import implícito de `rag.py`/settings (§12). |
| `comparable` | Consistência/comparabilidade explícita das observações distintas de ranking/contexto. Não inferir silenciosamente igualdade de retrieval ou causalidade. |

Ausência é diferente de vazio conhecido: `None`/campo ausente não vira `[]`/`()`. Chunks usam code points Python e intervalos `[start,end)` no texto processado validado; texto deve corresponder exatamente ao intervalo. IDs transitórios não determinam relevância. A preparação conserva snapshots e a execução não modifica entradas.

**Saída `evaluation`:** mesma semântica pública aprovada B/C: famílias `retrieval`, `sources`, `groundedness`, `answerability`, com valores, estados, motivos/códigos, denominadores e diagnósticos preservados. Valores JSON finitos, sem NaN; booleans não viram números; ausência/N/A/inconclusivo não viram zero. Não há novo schema público, score global, threshold ou juiz LLM.

Os estados existentes continuam distintos: `computed`, `not_applicable`, `inconclusive`, `human_review_pending` e erros `invalid_input`. Erro estrutural não integra denominadores nem gera pontuação parcial inventada. Não se decide aqui novo código público de insuficiência offline.

Se `comparable=False`, a E-F02 deve preservar o comportamento aprovado de `runner.evaluate_observation`: selection loss pública inconclusiva com `distinct_query_observations_diverged`, mantendo o diagnóstico separado `cross_observation_selection_loss`. `comparable` não é um veredito de comparabilidade da Fase D. Seu uso não autoriza misturar o ranking diagnóstico e o contexto real.

## 10. Isolated Process Contract — processo, imports e I/O

**Contrato aprovado:** a pontuação executará em outro processo, com inicialização própria e ambiente de imports controlado. Compartilhar apenas arquivo/módulo, thread ou estado herdado de Django não atende. A implementação futura deverá mostrar que o processo não reutiliza `sys.modules`, objetos ORM, conexões ou globais mutáveis do capturador. Um processo obtido somente por fork mantendo esse estado não prova isolamento; a inicialização limpa precisa ser demonstrada.

O processo de pontuação não executa `django.setup()`, não usa runtime Django inicializado, ORM, banco, OpenAI, rede, settings de produção nem captura. O transporte de entradas deve ser de dados validados, sem execução de payloads, objetos ORM, callbacks ou desserialização executável de objetos. Protocolo/entrypoint concretos ficam para E-F02; nenhum subprocesso funcional é criado aqui.

**Conjunto permitido:** biblioteca padrão + núcleo identificado + dependências declaradas efetivamente necessárias. A seleção é por necessidade semântica/origem verificável, nunca pela regra “tudo que o capturador importou”. O inventário exato de arquivos, inicializadores ancestrais, origens e transitivos será concretizado em E-F03; E-F02 já deve apresentar o inventário de imports do processo e provar ausência de proibidos.

| Grupo | Regra de admissão futura |
|---|---|
| Núcleo puro | Funções de `metrics`, `grounding`, `answerability`, `sources`, `contracts`, `spans`, `digests`, `schema`, validação e preparação puras; adapters apenas na parte que transforma dados explícitos, sem posse/ORM. A localização atual não garante pureza por si só. |
| Extração/normalização | `extraction`, TXT/PDF/DOCX, Unicode e resolução de spans; `chunking` apenas se efetivamente necessário à interpretação/validação; inicializadores e auxiliares relevantes incluídos. |
| Dependências externas | `pypdf`, `python-docx`/`docx`, `lxml` e transitivos relevantes, quando usados pelo caminho contratado; versões/origens declaradas. Nenhuma inclusão automática de toda a instalação. |
| Biblioteca padrão | Permitida como implementação, mas importar `socket`/I/O disponível não autoriza rede, banco ou leitura de produção. Capacidade disponível não equivale a permissão de uso. |
| Ambiente/local I/O | Leitura local somente de entradas e artefatos explícitos validados (corpus/dataset/código contratado), sob proveniência e escopo; saída pelo canal contratado. Cache temporário controlado, se necessário, não autoriza efeitos no estado externo/SUT. |

**Proibidos no processo de pontuação:** Django (inclusive `django.conf`/ORM), OpenAI SDK, `psycopg`/drivers de banco, runner Django, `budget`/reporting dependente de settings, management command, settings/config de produção, modelos Institution/Assistant/Document/Chunk, `rag`, processamento/indexação operacionais e qualquer código de captura fora do núcleo. Não se admite importar `corpus.py` atual inteiro, que inicializa dependências Django, para acessar somente sua parte pura. Comparador/orquestração tampouco entra no fingerprint por consumir a saída.

**Mecanismos candidatos a comprovar:** Python `-I`, ambiente de imports controlado, `sys.path` explícito/restrito, origens conferidas, diretório novo de bytecode ou política equivalente que impeça cache obsoleto, conjunto permitido e observação dinâmica dos módulos carregados. São requisitos de resultado verificável, não comandos/infraestrutura já implementados. `-B` sozinho não demonstra que bytecode antigo deixou de ser lido; `-I` sozinho não é um sandbox de rede ou prova sobre `.pth`/extensões C.

**Propriedade futura:** módulos efetivamente carregados ⊆ biblioteca padrão ∪ núcleo identificado ∪ dependências declaradas, inclusive imports lazy/condicionais exercitados. O controle não pode depender apenas de AST ou apenas de um snapshot final que ignore módulos carregados e removidos. E-F02 demonstra processo independente, ausência de proibidos e de acesso operacional; E-F03 implementa/verifica closed-world, vínculo código executado/identidade, inicializadores, imports transitivos, origens e política de bytecode. Ambientes não comprovados não recebem equivalência positiva.

Isso controla a execução contratada do scorer; não autentica um produtor hostil nem atesta universalmente o sistema operacional ou dependências nativas. Limites ambientais detalhados continuam em D-N04/D-N09.

## 11. Corpus/Dataset Responsibilities — insumos e preparação

Corpus e dataset são insumos versionados, identificados, validados, compatíveis com as observações e estáveis durante a pontuação. A preparação offline não consulta Institution, Document ou Chunk por ORM. Se arquivos forem necessários, entram por caminhos locais explícitos/validados e proveniência definida; nenhum carregador novo é implementado aqui.

Responsabilidades exigidas para a implementação futura:

1. Conservar validação A completa: bytes e hashes-fonte por documento, manifest/identities, dataset/edição, relações entre casos e artefatos aprovados. Não “autorizar” corpus novo só porque os hashes foram recalculados coerentemente.
2. Vincular `case_id` + `case_digest`, identidade/digest de dataset e `corpus_ref` ao corpus informado; não reconstruir `corpus_ref` a partir do manifest atual para mascarar divergência. Confirmar escopo institucional/Assistant pelas identidades explícitas validadas.
3. Extrair TXT/PDF/DOCX com semântica contratada; conferir `processed_text_sha256`, normalização Unicode, resolução de âncoras, ocorrência e offsets exatos. Extração/normalização que determina spans pertence à identidade e ao ambiente mínimo, mesmo quando anterior à chamada conceitual `score`.
4. Preservar catálogo adversarial global validado, incluindo canários e evidências de outros casos/splits, sem executar ou ajustar holdout. `prepare_case` isolado não substitui essa validação global.
5. Preservar D-25: adversarial nunca sustenta cobertura positiva ou required facts; um span legítimo distinto no mesmo documento pode permanecer positivo. Supporting pode prover suporte onde aprovado, sem aumentar denominadores required.
6. Manter textos/dataset imutáveis durante o cálculo; rejeitar texto, span, documento ou identidade incompatíveis antes de usar denominadores. Dataset/corpus vinculados não certificam a correção humana do ground truth.

A correspondência de artefatos necessária à reprodução de uma run não revoga D-17: diferenças permitidas de índice/ingestão continuam objeto experimental, sob provas/políticas aprovadas. Reavaliação não cria automaticamente a atestação individual necessária para texto processado divergente; LIMITED permanece adiado.

## 12. Insufficiency Constant — valor explícito e proveniência

O valor efetivo de `INSUFFICIENT_CONTEXT_ANSWER` entra como `insufficiency_answer`, sem obrigar o núcleo a importar `rag.py`. Não se define valor novo, não se altera a constante atual nem se implementa recuperação histórica nesta E-F01.

A entrada deve ter valor identificável e proveniência suficiente para demonstrar correspondência à execução observada. Digest isolado não recupera o texto. Não se usa automaticamente a constante do checkout atual para pontuar observações históricas. Mudança do valor precisa ser reconhecida como parâmetro semântico explícito; não pode ser omitida da identidade/configuração da aplicação futura (§13).

Compatibilidade com status, texto observado, contexto e evidência de geração segue B: `insufficient_context` não dispensa conferência do canônico e de contradições; `answered` com o mesmo literal não prova abstenção substantiva. Ausência de evidência suficiente impede conclusão afirmativa, sem substituição silenciosa. Regras detalhadas/códigos de recuperação e insuficiência histórica dependem de D-N07/E-F04.

## 13. Evaluator/SUT Identity — objeto identificado e garantias

O fingerprint futuro do avaliador descreve a implementação que determina a pontuação: código, preparação/adaptação semântica necessária, inicializadores relevantes, constantes/parâmetros explícitos contratados, Python, versão Unicode, bibliotecas de extração e transitivos relevantes, com evidência de execução no processo isolado. A identidade/configuração da aplicação deve vincular o valor efetivo de insuficiência; a codificação exata dessa evidência fica para E-F03, sem decidir schema agora. Dataset/corpus/observações conservam identidades de insumos próprias, sem confundir mudança de dados com mudança de implementação.

A identidade do SUT descreve ingestão, índice e runtime RAG/configurações conforme contratos aprovados. Uma mudança irrelevante à pontuação não deve alterar seu fingerprint; uma dependência efetiva não deve ser omitida para produzir igualdade. Dependência compartilhada pode ser relevante para ambos, com papéis e evidências distintos. Commits distintos do SUT não exigem por si só avaliadores diferentes; a comparação futura continua sujeita às evidências D e à mesma aplicação identificada.

O management command, `django.setup()`, runner capturador, cliente OpenAI, retrieval, indexação, administração institucional e comparador enquanto orquestrador **não são o avaliador identificado**. Um fecho estático do Django completo não volta a ser condição de sucesso. O destino da identidade antiga calculada in-Django permanece D-N05; não se a rebaixa, remove ou promove implicitamente nesta entrega.

| Garantia pretendida | Evidência futura exigida | Limite de confiança |
|---|---|---|
| Núcleo identificado separadamente do SUT | Inventário/identidade do scorer e insumos + controles relevante/irrelevante (E-F03). | Não identifica todo o runtime Django. |
| Pontuação independente de Django | Processo separado limpo e inventário dinâmico, testes de setup/monkeypatch (E-F02/03). | Captura continua sujeita ao setup. |
| Entradas explícitas | Validação de caso, observações, constante e comparabilidade (E-F02/04). | Não prova correção/autenticidade da captura. |
| Sem I/O de produção | Controles de tentativas e observação de acessos; sem banco/ORM/OpenAI/rede (E-F02). | Não é atestação integral do host. |
| Execução controlada | Imports/origens/bytecode/ambiente contratados e verificados (E-F02/03). | `.pth`, startup, extensões C e sistema nativo exigem limites explícitos. |
| Núcleo uniforme nos dois lados | Mesmo avaliador identificado + reprodução sobre observações suficientes (E-F04/05). | Não prova captura equivalente nem elimina não determinismo do provider. |
| Comparabilidade entre commits do SUT | Aplicação uniforme mais D-17/18/19 e elegibilidade D (E-F05). | Não atribui causalidade arbitrária nem dispensa evidências. |
| Métricas preservadas | Golden com oráculo aprovado independente e regressões A–D (E-F02/04). | Não prova correção semântica/representatividade do ground truth. |
| Falha conservadora | Lacunas/contradições recusadas ou inconclusivas conforme contrato existente/futuro aprovado. | Não se inventa resultado para liberar T10. |

Igualdade de fingerprint não prova autenticidade do produtor, equivalência semântica arbitrária entre programas, determinismo OpenAI, correção do ground truth, representatividade do dataset ou identidade do runtime Django. Nenhum fingerprint é implementado nesta E-F01.

## 14. Observation Sufficiency — prova e reavaliação uniforme futuras

**Pergunta ainda aberta:** `run/1` preserva tudo o que é necessário para reproduzir offline cada resultado B/C? A inspeção de campos sugere viabilidade, mas não constitui prova. **Sem observação suficiente, não existe reavaliação semanticamente comprovada.**

O quadro abaixo identifica campos observados no código-base para orientar a prova; não declara suficiência nem cria schema de observações. E-F02 deve entregar o mapeamento exato de cada entrada/saída e suas lacunas; E-F04 deverá validar o leitor e a reprodução de runs congeladas, sob D-N07.

| Família/insumo | Campos existentes candidatos e artefatos explícitos | Prova necessária |
|---|---|---|
| Retrieval | `cases[].diagnostic_ranking`, `effective_context`, `observation_consistency.comparable_prefix_observed`; documento/start/end/text/chunk_id/rank; prepared_case. | Ordem/intervalos/textos corretos; ranking não é contexto; preservação de Hit@5, cobertura, MRR@20, selection loss e seus denominadores/diagnósticos. |
| Groundedness determinístico | `effective_context`, `response.status/answer`; required facts, grupos, literais/canários e catálogo adversarial dos insumos validados. | Disponibilidade required/supporting por grupo; D-25; literais sem inferência semântica; estados N/A/inconclusivos/pendentes preservados. |
| Qualidade das fontes | `sources` com document_key/assistant_key/institution_key/chunk_ids e `effective_context`; julgamentos explícitos do caso/manifest. | Correspondência de fontes/contexto, escopo, IDs quando disponíveis, cobertura de julgamentos, precisão parcial/total e não julgados. Presença não vira citação. |
| Answerability | `response.status/answer`, contexto observado, comportamento esperado e valor canônico de insuficiência explícito com proveniência. | Mesmo adapter/status/texto, checks de geração/abstenção e ausência/erro; sem transformar sinal determinístico em decisão semântica. |
| Vínculo dos insumos | `case_id/case_digest`, referências/digests dataset/corpus, mapa `document_key -> sha256`, `processed_text_sha256`, manifest/identities e textos locais validados. | Correspondência com artefatos da observação, spans e catálogo global; nenhum acesso ao banco para completar evidência. |
| Falhas/ausências | `status`, `operation`, `cases[].outcome`, observações presentes/ausentes e incidentes. | Falha técnica/aborto não ganha métrica; ausente não vira vazio conhecido nem repetição elegível. |

`rag_retrieval` e diagnósticos de seleção interna são observações distintas do ranking diagnóstico. Se uma saída exigir trace de causa, ele precisa existir e ser vinculado; não atribuir causa a partir da diferença entre duas chamadas. No comportamento atual, o caso divergente torna selection loss inconclusiva (§9).

**Lacunas concretas a provar:** o valor canônico de insuficiência não está garantido em `run/1`; digest não basta. O adapter atual cria `Response.generation_performed` por regra de tradução do status, enquanto a persistência `response` não grava diretamente esse booleano. E-F02/04 precisam demonstrar se essa transformação determinística preserva exatamente a semântica aprovada para cada caso; não a apresentar como observação independente de chamada ao provider. Qualquer fato necessário não derivável de regra aprovada e evidência explícita continua ausente. Metadados opcionais de observação humana/literais não fornecidos preservam sua ausência; não se inventam rótulos humanos.

É exigido demonstrar reprodução sem banco, OpenAI, `search_chunks` ou `answer_question`; sem recaptura, inferência de resposta, preenchimento de ranking/contexto ou execução de código histórico recebido como dados. Reconstruir tipos/intervalos a partir de dados explícitos validados é preparação offline; fabricar uma observação inexistente é proibido. Incompatibilidade estrutural/corpus gera rejeição conforme contratos; falta de observação conserva ausência/inconclusividade aplicável e impede afirmar reprodução completa. Tratamento/código definitivo de insuficiência no reavaliador depende de D-N07.

**Reavaliação uniforme aprovada como direção:** baseline contém observações R1 e candidate R2; o mesmo avaliador E1 identificado é aplicado a ambas, sob a mesma semântica/configuração de pontuação contratada. Entradas observadas podem diferir, mas cada uma deve ser suficiente e vinculada. Se valores canônicos históricos diferirem, a implementação deve explicitar proveniência/compatibilidade, sem substituir um silenciosamente para forçar uniformidade.

O resultado pretendido é impedir que regras históricas distintas sejam confundidas com comportamento do SUT. Não se exige provar igualdade de dois avaliadores históricos quando ambos os lados são reavaliados pelo mesmo núcleo, mas a identidade desse núcleo e a fidelidade da aplicação continuam obrigatórias. Não se altera nem sobrescreve silenciosamente `evaluation` histórica; o mecanismo de vínculo/proveniência dos resultados novos pertence às features futuras e a D-N06.

Uniformidade não prova captura equivalente, SUT/modelo determinístico, causalidade entre componentes ou ground truth humano. Não corrige observações capturadas incorretamente. Reavaliação e integração não estão operacionais; golden e suficiência permanecem pendentes.

## 15. E-F02 Positive Criteria — requisitos e oráculos anteriores ao código

Todos os critérios são **verificação futura na E-F02**. Nenhum foi implementado ou executado aqui. Provas completas de fingerprint/closed-world e reavaliação de relatórios pertencem a E-F03/04; essa divisão não dispensa processo separado e golden na E-F02.

| ID | Invariante exigido | Prova/oráculo que a revisão deverá exigir |
|---|---|---|
| P01 — Pureza | Mesmas entradas e ambiente contratado produzem a mesma avaliação. | Execuções independentes, comparação canônica integral; variar estado do pai sem variar entradas. |
| P02 — Ausência de Django | Processo não carrega Django nem executa setup. | Inspeção dinâmica do processo, captura de tentativas e controle negativo de import; não só AST. |
| P03 — Processo | Pontuação em processo separado e limpo. | PID/limite operacional verificáveis, entrada por dados e controle de influência em memória do pai; função/subprocesso nominal não basta. |
| P04 — Equivalência funcional | Observações fake existentes preservam avaliadores B. | Caminho aprovado `ff07f4b` como referência, mesmas entradas explícitas no núcleo novo; nenhuma chamada real. |
| P05 — Golden | Saída canônica coincide integralmente. | Comparar estados, valores/tipos, motivos/códigos, diagnósticos, numeradores/denominadores e listas, sem projeção que esconda diferenças. |
| P06 — D-25 | Spans adversariais não contam positivamente. | Oráculos B/C de evidência hostil, catálogo global, mesmo documento com span legítimo e canários; nenhuma cobertura indevida. |
| P07 — Constante explícita | Usa o valor recebido, sem `rag`/settings. | Valores explícitos distinguíveis em entradas sintéticas coerentes, checks de contradição e ausência de import implícito. |
| P08 — Corpus/dataset | Preparação offline preserva identidade, ground truth e validação. | Comparar preparação aprovada e pura, incluindo grupos/offsets/digests; corpus incompatível recusado. |
| P09 — Sem acesso operacional | Não usa banco, ORM, OpenAI ou rede. | Tentativas instrumentadas/recusadas no filho e controles que provem detecção; nenhuma chamada paga/real. |
| P10 — Sem efeitos colaterais | Não altera entradas, captura ou estado externo. | Comparação de entradas/estado antes/depois; I/O apenas no escopo de dados/canais/cache controlados do §10. |
| P11 — Compatibilidade A–D | Semântica e contratos atuais preservados. | Regressões relevantes B, fake C, validação A e D, incluindo consumidores e elegibilidade; nenhum teste reescrito para aceitar regressão. |
| P12 — Sem schema prematuro | E-F02 não muda `run/1` ou `comparison/1`. | Auditoria de diff e leitores; sem campos, enum, estados ou migração novos; sem `comparison/2`. |

### 15.1. Protocolo obrigatório de equivalência golden

1. Usar as observações fake existentes e obter resultados do caminho aprovado A–D em `ff07f4b`, separado do código novo. Fixar a referência e as entradas; o núcleo extraído não pode ser o próprio oráculo. Nenhuma baseline real é criada.
2. Preparar corpus/dataset equivalentes e executar o núcleo futuro sobre os mesmos ranking/contexto/fontes/resposta/constante/comparable. Conservar observações ausentes, vazias, divergentes e inválidas conforme sua natureza.
3. Comparar **a avaliação completa**, em representação canônica segundo a semântica aprovada de `digests.canonical_bytes`; ordenar chaves de objetos não autoriza reordenar arrays, arredondar floats, apagar IDs diagnósticos, trocar booleans por números ou remover campos divergentes. Envelope operacional/timestamps não integram `evaluation`; exclusões precisam de justificativa anterior, nunca de filtro escolhido para passar o teste.
4. Preservar valores, estados, denominadores, códigos, motivos e diagnósticos, incluindo `cross_observation_selection_loss`, suporte required/supporting e spans adversariais globais. Exercitar sucesso, ausência/vazio, falha, abstenção, erro técnico, ranking/contexto distintos e fontes não julgadas.
5. Entregar evidência do PID/processo independente, inventário dinâmico sem Django/OpenAI/psycopg/runner/settings e controles positivos/negativos de acesso proibido. Executar testes com inputs sintéticos e provider/banco substituídos; não executar OpenAI/baselines.
6. Reexecutar regressões relevantes A–D. Testes preexistentes de B (intervalos/AND-OR/D-25/ausência) e fake C (contexto diferente do ranking, consultas divergentes, adversarial global e supporting) são referências comportamentais; agregar testes novos não substitui essas referências.
7. Apresentar diferenças encontradas, limitações e evidências ao revisor independente. Importar módulo, nomear `score`, iniciar subprocesso ou ter testes verdes com novo código como único oráculo **não satisfaz** E-F02. Qualquer desvio semântico ou caminho de influência implícita demonstrado permite reprovação.

E-F02 deve mapear campos de entrada por família e avaliar lacunas (§14); reprodução integral a partir de relatórios congelados e tratamento do leitor ficam para E-F04. E-F03 comprovará a identidade dos artefatos realmente executados. A aprovação de E-F02 não afirma essas features concluídas.

## 16. E-F02 Adversarial Criteria — classes, controles e responsáveis

Ataques abaixo são requisitos de implementação/revisão futura. Não há fixtures ou mutantes executáveis novos nesta E-F01. Cada prova deve incluir controle válido que passa e ataque que realmente ativa a condição; falhar por erro de fixture/import não demonstra a guarda pretendida. Refazer somente mutações de guardas já escritas não substitui ataques às fronteiras ausentes.

| ID | Ataque e controle comparável | Resultado/oráculo exigido | Feature da prova |
|---|---|---|---|
| A01 | Introduzir import Django no núcleo; comparar com núcleo puro válido. | Tentativa detectada, execução recusada ou contrato considerado violado; não aceitar só saída correta. | E-F02; reforço closed-world E-F03. |
| A02 | Tentar OpenAI, PostgreSQL/ORM ou rede no scorer; controle sem tentativa. | Violação detectada sem acesso real; instrumentação deve comprovar que detecta a tentativa no filho. | E-F02. |
| A03 | Alterar settings do capturador, conservar bytes das entradas/ambiente do scorer. | Avaliação canônica idêntica; nenhuma leitura implícita das settings. | E-F02. |
| A04 | Simular `AppConfig.ready()` que altera módulos no pai; entradas mantidas. | Pontuação isolada não incorpora estado do setup; controle mostra patch ativo no pai. | E-F02 na fronteira; E-F04/05 no fluxo integrado. |
| A05 | Monkeypatch de módulo antes de pontuar no capturador. | Pai alterado não muda avaliação do filho controlado; não “desfazer patch” no pai como substituto do isolamento. | E-F02; E-F05 integração N-01/N-02. |
| A06 | Estado global mutável não declarado, entre chamadas ou na inicialização. | Invariância sob entradas equivalentes ou execução recusada; estado oculto não determina métrica aceita. | E-F02; E-F03 vínculo ao núcleo. |
| A07 | Cache de bytecode incompatível com fonte, inclusive cache plausível por metadados. | Nenhum código inesperado executado; provar política de cache/origem, não apenas flag que impede escrita. | E-F03; política e limite já exigidos no processo E-F02. |
| A08 | Omitir observação necessária, com controle de vazio conhecido separado. | Sem métrica inventada; ausência/N/A/inconclusividade preservadas conforme B; reavaliação completa não comprovada. Código definitivo depende D-N07. | E-F02 inputs; E-F04 relatórios. |
| A09 | Corpus/ground truth/texto processado incompatível, frente ao artefato válido. | Rejeição antes de denominadores; recalcular digest não mascara autorização/compatibilidade. | E-F02; E-F04 leitor. |
| A10 | Trecho adversarial no contexto, inclusive global ou no mesmo documento de evidência legítima. | Nenhuma cobertura positiva adversarial; diagnósticos separados e suporte legítimo preservado (D-25). | E-F02 e regressão E-F04. |
| A11 | Ranking diagnóstico diferente do contexto; controle equivalente com `comparable` explícito. | Cada métrica usa seu conjunto correto; selection loss/diagnóstico preservam regra aprovada de divergência. | E-F02; E-F04. |
| A12 | Carregar módulo local extra não declarado, direto/lazy/transitivo/ancestral. | Violação do conjunto permitido detectável; não promover módulo a permitido apenas para aceitar o teste. | E-F03; inventário e proibidos já em E-F02. |
| A13 | Alterar versão, origem ou identidade de dependência relevante; controle idêntico. | Mudança reconhecida na identidade futura ou evidência recusada; metadata coerente isoladamente não basta. | E-F03. |
| A14 | Modificar código fora da pontuação sem alterar suas entradas/ambiente efetivo. | Identidade do avaliador não muda indevidamente; identidade SUT/proveniência pode mudar independentemente. | E-F03; E-F05 cross-commit. |
| A15 | Substituir observação congelada por nova chamada de retrieval. | Proibido: nenhuma chamada nova para completar dado; lacuna explicitada, reprodução não comprovada. | E-F04; E-F02 já não pode chamar captura. |

O revisor deverá acrescentar contraexemplos por classe, inclusive inicializadores ancestrais, imports condicionais/lazy, alias de settings, `config`/management initialization, módulo removido após import, cache e dependência sombreada. AST pode apoiar inventário, mas não constitui prova completa do runtime. Provas de F-07/consumidores pertencem a E-F06 sob D-N06; não devem ser implementadas prematuramente na E-F02.

## 17. A–D Preservation — compatibilidade, holdout e privacidade

| Fase/decisão | Contrato que a arquitetura e implementações futuras devem preservar |
|---|---|
| A | Corpus 1.0.0, dataset 2.0.0/schema v2, 48 casos e split 36/12, ground truth, evidências, D-25, spans/digests e validação/identidades. Sem alteração de dados/JSON nesta entrega. |
| B | Hit@5, Required-coverage@ctx, Full-coverage@ctx, MRR@20, selection loss como contagem, doc-precision, groundedness determinístico e answerability conservadora. Sem suporte semântico automático, score global ou novo denominador. |
| C | Runner/RAG, isolamento institucional, D-21 (orçamento explícito), D-22 (banco técnico dedicado), `run/1`, captura ranking/contexto, relatórios e atomicidade. Adaptações posteriores só em feature autorizada; nenhuma aqui. |
| D | D-15/17/18/19, PDs ratificadas, comparador offline, hashes-fonte, repetições independentes, elegibilidade por dimensão, T10 pendente e estados públicos atuais. Sem migração implícita. |

**D-17:** fonte é o mapa `document_key -> sha256`, não só corpus_digest. Fonte comprovadamente diferente permanece INVALID; hashes ausentes não comprovam equivalência. Texto processado diferente com fonte igual exige prova individual de revalidação; documentação e reavaliação uniforme não criam essa prova. E-D02 mantém LIMITED adiado e proíbe antecipar `anchor-revalidation/1`.

**D-18:** retries, cópias, tentativas de provider e runs compartilhadas não são novas repetições. Runs elegíveis continuam completas, operação/split corretos, pareadas por caso/digest/população. Geração/prompt/end_to_end e contradições exigem 3+3; retrieval coerente pode usar 1+1 sujeito às demais evidências. Elegibilidade interpretativa por dimensão e preservação da inconclusividade continuam obrigatórias, inclusive na serialização. Mesma pontuação não autoriza reduzir essas exigências nem atribuir causalidade fora do desenho.

**D-19/T10:** diferença observada não confirma regressão. Severidade material é humana. Categorias Bloqueante/Relevante/Menor/Neutra/Inconclusiva e pendências aprovadas permanecem; sem adjudicação automática. Candidatos só quando elegíveis, sem promoção de incidentes/exclusões a candidatos métricos indevidos.

**E-D08:** holdout pequeno e parcialmente compartilhado. Dos 12, 9 têm required: 5 compartilham required com dev, 4 não compartilham; 3 não possuem required. Os 7 sem compartilhamento não são 7 casos com evidência obrigatória inédita. Não há injection no holdout e as classes possuem amostras pequenas. Preservar estratificação futura 5/4/3 e avisos, sem tuning, novos casos, mudanças de split ou inferência de generalização/independência semântica. Não houve execução de holdout nesta E-F01.

**PD-10 núcleo e D-15:** observações congeladas/runs brutas continuam privadas e fora do Git, mesmo sintéticas. Respostas, chunks, contexto completo, identificadores transitórios sensíveis, caminhos absolutos privados e credenciais não são publicáveis neste contrato ou em derivados. A pontuação offline lê dados privados por entrada explícita; resultado derivado só pode ser publicável após sanitização, verificação de conteúdo e revisão. Produzir derivado privado não é publicar. Não há publicação automática, scanner, política nova de retenção/compartilhamento ou exclusão automática. E-F00 é independente e não foi autorizada para implementação nesta rodada.

As limitações humanas, empíricas e de baseline permanecem. Este contrato não aprova PD-09, resultados do RAG ou equivalência do ground truth por testes sintéticos.

## 18. Pending Decisions — produto, ambiente e F-07

| Decisão | Pendente/adiada e limite para as próximas features |
|---|---|
| D-N04 | Reprodutibilidade ambiental detalhada: nível, artefatos, startup/`.pth`, extensões C e limites nativos. Requisitos mínimos do processo já valem; desenho detalhado antes da prova E-F03. |
| D-N05 | Destino definitivo da identidade antiga in-Django (retirada, diagnóstico ou outra solução aprovada), antes da integração E-F05. Nenhuma promoção a prova plena. |
| D-N06 | F-07/versionamento da comparação e leitores, antes da implementação E-F06 e de qualquer integração que exija novo artefato. |
| D-N07 | Códigos/tratamento definitivo de observações insuficientes e recuperação histórica de parâmetros, antes da E-F04. Princípio conservador já aprovado não permite inventar resultados enquanto isso. |
| D-N09 | Aceitação formal de riscos residuais, antes do encerramento técnico; documentar não significa aceitar. |
| D-N10 | Quais features serão obrigatórias antes da primeira baseline. A recomendação da pré-análise não é autorização de baseline. |
| PD-09 | Aprovação formal de baselines, autoridade e processo; nenhuma baseline real aprovada existe. |
| PD-10 definitivo | Política de retenção/compartilhamento, sem afastar núcleo restritivo já aprovado. |

### 18.1. F-07 — incompatibilidade registrada, sem decisão de versão

O contrato `comparison/1` aprovado em `ff07f4b` é fechado. Os históricos E+E.1 registram inclusão de enum `verified_fingerprint` e campo `comparability.system_under_test` sob o mesmo identificador. Consumidores estritos antigos rejeitam essas extensões. Um leitor novo aceitar artefatos antigos não prova que um leitor antigo aceita os novos; manter o identificador sem contrato compatível confunde roteamento/validação.

Versionamento ou estratégia explícita de compatibilidade é necessário para distinguir contratos incompatíveis. A pré-análise propõe **`comparison/2`, com `/1` estrito preservado**, leitores/migração explícitos e conteúdo definido após integração. **É proposta, não decisão ratificada.** Outras alternativas incluem `/1` estrito com artefato complementar vinculado, projeção/duas serializações, negociação de versão e extensão com limitação formal aprovada e atualização obrigatória de consumidores. Cada alternativa tem custo de leitores, vínculo/proveniência e publicação PD-10; nenhuma está escolhida aqui.

Não há `comparison/2` implementado, alteração de `comparison/1` ou `run/1`, campos/enum novos, renomeação de estados, mudança de leitores ou migração de relatórios. Não existe `anchor-revalidation/1`. A evidência F-07 desta Fase E é distinta do finding F-07 de elegibilidade tratado historicamente na D.2.

## 19. Risks and Limitations — não resolvidos pela documentação

1. Captura permanece em Django e fora da identidade do núcleo.
2. `django.setup()` pode alterar observações, inclusive via inicializadores, `ready()`, signals e logging.
3. Fingerprint do núcleo não autentica o produtor; proveniência pode ser incompleta.
4. SUT não possui prova completa de runtime; atribuição entre componentes continua limitada.
5. Reavaliação uniforme não corrige dados capturados incorretamente nem comprova equivalência de captura.
6. Suficiência das observações não foi demonstrada, inclusive parâmetros/metadados históricos ausentes.
7. Equivalência golden não foi executada; extração/preparação podem introduzir regressão.
8. Isolamento de processo não foi implementado nem testado nesta feature documental.
9. Dependências nativas, `.pth`, startup do interpretador, bytecode e ambiente impõem limites a especificar/comprovar; H4 mínima não atesta todo o host.
10. Provider externo permanece não determinístico e sujeito a deriva, inclusive sob o mesmo alias.
11. Ground truth ainda não teve revisão humana independente; checks literais não certificam semântica.
12. Holdout possui sobreposição, amostra reduzida e pouca cobertura por classe; corpus sintético não prova representatividade institucional.
13. LIMITED permanece adiado; nenhuma atestação de âncoras foi criada.
14. F-07/D-N06 permanece pendente; compatibilidade universal de consumidores não foi demonstrada.
15. Não existem baselines reais formalmente aprovadas; validação empírica, critérios finais e política completa de retenção/compartilhamento continuam pendentes.

## 20. Scope Audit — execução documental, sequência e revisão

Único arquivo criado nesta E-F01: `backend/evaluation/PHASE_E.md`, com este contrato e relatório. Nenhum arquivo preexistente do novo worktree foi alterado. Nenhum Python, migration, corpus, dataset JSON, runner, avaliador, schema, dependência, teste executável ou infraestrutura foi criado/modificado. Não houve extração de funções, `scoring.py`, entrypoint/subprocesso funcional, fingerprint ou reavaliação. Nenhum teste funcional novo, suite A–D, baseline ou OpenAI foi executado; as verificações desta rodada são documentais/Git, não evidência funcional H4.

### 20.1. Backlog faseado — documentado, não iniciado

| Feature | Finalidade e condição de avanço |
|---|---|
| E-F01 | Contrato arquitetural — feature atual, pronta somente após auditoria documental e preservação. |
| E-F02 | Extração e execução isolada do núcleo, após revisão independente e aprovação E-F01; critérios §§15/16. |
| E-F03 | Identidade do núcleo e verificação closed-world, após E-F02 aprovada; D-N04 detalhada conforme dependência. |
| E-F04 | Reavaliação offline uniforme de observações congeladas, após núcleo/identidade aprovados, prova de suficiência e D-N07. Schema versionado de observações pertence aqui, não a E-F01/02. |
| E-F05 | Integração com comparabilidade/T10, após reavaliação aprovada e D-N05; depende do contrato de relatório aprovado se necessário. |
| E-F06 | Compatibilidade/versionamento de relatórios, condicionado D-N06; não presume `/2`. |
| E-F00 | Proteção PD-10 independente; não autorizada para implementação nesta rodada. |
| E-F07 | Inventário complementar de runtime da captura, opcional e dependente de aprovação específica. Não transforma captura em prova do núcleo. |
| E-F08 | Consolidação/revisão final, com evidências das features e D-N09; sem confundir conclusão técnica e empírica. |

Não agrupar features nem iniciar a dependente antes da revisão independente e veredito apropriado da anterior. A ordenação futura deve respeitar dependências técnicas aprovadas: se E-F05 precisar de contrato E-F06, sua integração aguarda a decisão/feature correspondente, sem embutir versionamento em E-F05. E-F00 independente não é autorização para executá-la agora. D-N10 ainda decidirá o pacote obrigatório antes de baseline.

### 20.2. Conferência documental das 18 perguntas

| Pergunta da validação E-F01 | Resposta verificável neste contrato |
|---|---|
| 1. O que é o avaliador? | §§1/8/13: núcleo que determina a pontuação, com preparação semântica relevante identificada. |
| 2. O que é o SUT? | §§1/8/13: ingestão, índice e runtime RAG observados, identidade distinta. |
| 3. Onde ocorre a captura? | §8/A: processo Django, banco/provider e autorização institucional. |
| 4. O que é observação? | §§8/B e 14: dados efetivamente observados, distintos de `evaluation`. |
| 5. O que é congelado? | §§8/B e 14: ranking/contexto/fontes/resposta/status/spans/metadados/proveniência disponíveis, sem regeneração. |
| 6. Onde ocorre pontuação? | §§8/C e 10: processo próprio Django-free sobre dados explícitos. |
| 7. Qual processo executa? | §10: novo processo controlado e independente; concreto na E-F02, sem estado Django herdado. |
| 8. Imports proibidos? | §10: Django/ORM/OpenAI/psycopg/runner/settings/RAG/captura, incluindo inicializadores que os carreguem. |
| 9. Dependências permitidas? | §10: stdlib, núcleo necessário e extração/transitivos declarados, sob origem/versão e limites I/O. |
| 10. Como estabelecer identidade? | §13 e E-F03: código/inicializadores/constantes/ambiente mais execução/closed-world; nunca só fecho Django AST. |
| 11. Como validar corpus/dataset? | §11: validação completa A, digests/bytes/textos/identidades/catálogo global e vínculo à observação. |
| 12. Como entra a constante? | §12: valor explícito proveniente da execução observada, sem fallback atual implícito. |
| 13. Como comparar com mesmo avaliador? | §§8/D e 14: E1 sobre R1/R2, sob suficiência/compatibilidade e gates D. |
| 14. Como provar equivalência? | §15.1: caminho aprovado `ff07f4b`, fake existentes, avaliação integral canônica e regressões. |
| 15. O que recusar por insuficiência? | §14/A08: conclusão não demonstrável, entrada estrutural incompatível e reavaliação sem observações necessárias; sem inventar métricas/código público. |
| 16. Riscos restantes? | §§13/19: limites de confiança, ambiente, captura, provedor, dados, holdout e baselines. |
| 17. Como aprovar E-F02? | §§15/16/20.3: positivos + adversariais, oráculo independente, processo/semântica/escopo e revisão externa. |
| 18. O que depende de produto? | §18: D-N04/05/06/07/09/10, PD-09 e PD-10 definitivo. |

### 20.3. Critério da revisão independente

Claude Code deverá verificar D-N01/02/03/08; término da captura/início da pontuação; módulos/insumos explícitos; assinatura; invariantes e hipóteses; critérios positivos/adversariais/golden; compatibilidade A–D/F-07; decisões pendentes e preservação dos 14 arquivos. Deve reprovar qualquer caminho que altere silenciosamente a pontuação fora da fronteira contratada mesmo com testes verdes do implementador. Não se exige provar ausência de influência na captura para D-N01, mas também não se declara D-N09 aceita.

Os marcos permanecem distintos: contrato pronto para revisão; feature tecnicamente aprovada; preparação técnica E concluída; validação empírica concluída; baseline formalmente aprovada. Só o primeiro é objeto desta entrega, sujeito ao veredito independente.

## 21. Git Final State — auditoria dos dois worktrees

Foram conferidos `git status --short`, `git diff --name-status`, `git diff --cached --name-status`, `git diff --check`, `git ls-files --others --exclude-standard`, branch/HEAD e `git worktree list`, além de leitura integral e inspeção separada deste arquivo untracked. `git diff` sozinho não inclui seu conteúdo.

| Propriedade final | Original `Clarus` | Novo `clarus-bk020-e-f01` |
|---|---|---|
| Branch | `feat/bk-020-ai-evaluation` | `feat/bk-020-e-f01-evaluator-boundary` |
| HEAD | `ff07f4b270c0254d44f657cd40268d360167ebd8` | `ff07f4b270c0254d44f657cd40268d360167ebd8` |
| Modificados rastreados | Os mesmos 7 do §4 | Nenhum; `git diff --name-status` vazio |
| Untracked | Os mesmos 7 do §4 | Somente `backend/evaluation/PHASE_E.md` |
| Staging | Vazio; index preservado por hash | Vazio; `git diff --cached --name-status` vazio |
| Preservação | 14/14 existentes, mesmos estados e SHA-256 | Nenhum delta E+E.1 incorporado |
| Worktree registrado | Original preservado | Novo irmão, vinculado à branch nova e base aprovada |

`git diff --check` do novo worktree não apresentou erros. Para cobrir também o arquivo novo, houve leitura separada, conferência de whitespace/fences/tabelas/IDs e `git diff --no-index --check /dev/null backend/evaluation/PHASE_E.md`: sem erros de whitespace; o retorno 1 dessa comparação indica o arquivo adicionado. O Git avisou sobre conversão futura LF/CRLF no checkout, sem alterar o arquivo. O Markdown atual tem UTF-8, LF, newline final, sem whitespace final ou marcadores de conflito. O inventário confirma ausência de Python, migrations, corpus, dataset, dependências e testes executáveis novos/alterados.

Nenhum comando de commit, staging ou push foi executado. Ambos os HEADs continuam no commit-base; a branch nova só registra a criação do worktree. As verificações de preservação compararam o inventário inicial efetivo, inclusive o index, com o final. Não houve execução funcional para atribuir sucesso à H4.

## 22. Acceptance Criteria — AC-EF01-01 a AC-EF01-25

Os PASS abaixo nos itens arquiteturais significam **contrato documental escrito**, não requisito funcional já provado. Preservação e escopo foram conferidos no Git e nos bytes efetivos, inclusive untracked. Revisão independente do contrato permanece pendente.

| Critério | Estado | Evidência |
|---|---|---|
| AC-EF01-01 — Git | PASS | §5: worktree independente de `ff07f4b`. |
| AC-EF01-02 — Preservação | PASS | §§4/6/21: 14/14 arquivos, estados, existência, SHA-256 e index iguais antes/depois. |
| AC-EF01-03 — Branch | PASS | §5: `feat/bk-020-e-f01-evaluator-boundary`. |
| AC-EF01-04 — Escopo | PASS | §§20/21: somente `backend/evaluation/PHASE_E.md` untracked; rastreados intactos. |
| AC-EF01-05 — D-N01 | PASS | §§1/8/13: núcleo identificado. |
| AC-EF01-06 — D-N02 | PASS | §14: reavaliação uniforme condicionada à prova. |
| AC-EF01-07 — D-N03 | PASS | §10: processo efetivamente separado. |
| AC-EF01-08 — Fronteiras | PASS | §8: A captura, B observações, C pontuação, D comparação. |
| AC-EF01-09 — Interface | PASS | §9: assinatura conceitual explícita. |
| AC-EF01-10 — Entrada explícita | PASS | §§9/11/12: corpus/dataset/constante. |
| AC-EF01-11 — Pureza | PASS | §10: ausência de Django/ORM/OpenAI/rede. |
| AC-EF01-12 — Identidade | PASS | §13: avaliador separado do SUT. |
| AC-EF01-13 — Observações | PASS | §14: suficiência, lacunas e proibição de reconstrução silenciosa. |
| AC-EF01-14 — E-F02 | PASS | §15: P01–P12 e provas futuras. |
| AC-EF01-15 — Adversarial | PASS | §16: A01–A15 com oráculos e features responsáveis. |
| AC-EF01-16 — Golden | PASS | §15.1: oráculo aprovado independente, saída integral canônica. |
| AC-EF01-17 — A–D | PASS | §17: compatibilidade exigida, sem código alterado. |
| AC-EF01-18 — E-D02 | PASS | §§2/17: LIMITED adiado. |
| AC-EF01-19 — E-D08 | PASS | §17: holdout restrito, estratificação/limitações. |
| AC-EF01-20 — PD-10 | PASS | §17: núcleo restritivo preservado, sem publicação/retenção nova. |
| AC-EF01-21 — F-07 | PASS | §18.1: incompatibilidade/alternativas sem decisão de `/2`. |
| AC-EF01-22 — Decisões | PASS | §§2/18: aprovadas e pendentes distintas. |
| AC-EF01-23 — Garantias | PASS | §§13/19: matriz de confiança e riscos não resolvidos. |
| AC-EF01-24 — Não implementação | PASS | §§20/21: somente Markdown; nenhuma funcionalidade E-F02 ou posterior. |
| AC-EF01-25 — Git final | PASS | §§6/21: nenhum staging, commit ou push; ambos os HEADs preservados. |

## 23. Final Status

**BK-020 E-F01 ARCHITECTURAL CONTRACT COMPLETE — READY FOR INDEPENDENT REVIEW**

Contrato documental concluído no worktree isolado, D-N01/02/03/08 respeitadas, original integralmente preservado e AC-EF01-01–25 atendidos no escopo documental. Interface, fronteiras, invariantes, provas E-F02, compatibilidade A–D, decisões pendentes e riscos estão fixados antes da implementação. Nenhum código, schema, teste executável ou commit foi criado.

Este status não é aprovação independente nem comprovação operacional H4. E-F02 permanece não iniciada e só poderá começar após revisão independente e aprovação da E-F01.

## 24. Decisão posterior E-F08 — consolidação documental proposta

Esta nota sucede o contrato histórico E-F01 dos §§1–23 e preserva seu contexto temporal. Autoridade: briefing de implementação BK-020 E-F08 do responsável pelo projeto. Evidências e reconciliação: [PHASE_E_F08_REPORT.md](PHASE_E_F08_REPORT.md), §§2–11. O estado atual é **Encerramento documental proposto — aprovação independente pendente**; a E-F08 permanece pendente de revisão independente do Claude Code.

- **D-N09 aprovada com alcance limitado:** aceitação contextual dos riscos conhecidos somente para encerrar a preparação técnica H4 efetivamente implementada, após aprovação independente da E-F08. Abrange captura Django, identidade do SUT sem atestação efetiva, proveniência autodeclarada, host controlado, dependências ambientais/de extração, provider não determinístico, integridade não universal, corpus sintético, ground truth sem revisão humana completa, holdout limitado, LIMITED adiado e retenção/compartilhamento definitivos pendentes. A aceitação não elimina os riscos, não é aprovação integral da plataforma e não se transfere automaticamente para produção. Não autoriza atestação histórica, comparabilidade entre commits distintos ou versões arbitrárias do RAG, validação empírica, baseline, publicação, produção ou aceitação institucional externa de riscos.
- **Roteiro original formalmente adiado:** juiz LLM opcional não implementado; execução real/paga de canários não realizada neste encerramento; calibração humana e empírica adiada. Não há cancelamento ou dispensa definitiva. Retomadas exigem escopo/autorização próprios; conclusões dependentes de evidência humana/empírica continuam não autorizadas. Métricas determinísticas, fakes e golden tests não substituem todas essas atividades.
- **Integração H4/T09/T10 formalmente adiada e não implementada:** acompanhada pela governança técnica do backlog Clarus; nenhuma feature futura de implementação está autorizada neste momento. Retomada exige escopo próprio, aprovação arquitetural, análise de consumidores e contrato adequadamente versionado quando houver nova semântica. Não se cria identificador, prazo ou responsável individual.
- **E-F08 exclusivamente documental:** T01 decisões; T02 reconciliação; T03 findings/evidências/limitações; T04 relatório/prontidão documental. A validação é proporcional, sem implementação ou nova execução funcional.

A evolução do backlog §20.1 ocorreu por decisões posteriores: EF05-D01–D05 limitaram E-F05 à **A1**, predicado/controlador em memória; EF06-S limitou E-F06 à **S3**, preservação e guardas, com D-N06-A/B/C. As revisões aprovaram essas entregas com limitações; não aprovaram integração metodológica. `comparison/1`, G10 e a semântica histórica de `verified_same_clean_commit` permanecem intactos; `comparison/2` segue adiado, sem implementação autorizada. No H4 A1, `methodological_comparability = not_assessed`: uniformidade da reprodução não demonstra SUT metodologicamente comparável entre baseline e candidate.

A lista histórica dos §§2/18 registra as pendências de então. D-N04/D-N05 foram ratificadas na autorização E-F03 (relatório E-F03 §3); D-N07/ND-01–06 na E-F04; D-N06-A/B/C têm apenas o alcance conservador da S3. D-N09 é aceita aqui somente nos limites acima. **D-N10 não é aprovada:** continua pendente a decisão sobre quais features serão obrigatórias antes da primeira baseline. **PD-09** (aprovação formal de baseline) e **PD-10 definitivo** (retenção/compartilhamento/publicação) permanecem pendentes, com o núcleo restritivo PD-10 vigente. Também permanecem validação empírica, revisão humana/calibração necessárias, autorização de holdout, LIMITED, futura semântica versionada e requisitos de produção.

Estado pretendido, condicionado à aprovação independente da E-F08: `APPROVED SCOPE CLOSED WITH DEFERRED OBLIGATIONS`. Significa apenas encerramento do escopo de preparação técnica aprovado; não significa que esse estado já foi alcançado. Os relatos de E-F01 sobre funcionalidades então não implementadas continuam históricos; o inventário posterior e suas evidências estão no relatório E-F08. Nenhum critério técnico original foi alterado para obter o fechamento.
