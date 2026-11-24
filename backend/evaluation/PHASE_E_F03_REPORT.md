# BK-020 — E-F03: identidade verificável do núcleo isolado

## 1. Executive Summary

Estado desta entrega: **fechada** — veredito no §33. A implementação foi iniciada pelo Codex e interrompida por limite de uso; foi recuperada, concluída, revisada criticamente e validada por Claude Code (§32). Implementação e revisão foram feitas pelo mesmo agente: **não houve revisão independente por outro agente**. Todos os resultados numéricos deste relatório vêm da rodada final sobre o código estabilizado; resultados anteriores às últimas alterações não são usados como evidência.

A E-F03 acrescenta uma identidade privada à execução independente da E-F02. A cadeia é processo filho, módulos observados, origens resolvidas, bytes de origem, objetos Git, ambiente mínimo, manifest canônico, fingerprint e estado de verificabilidade. O cliente corrobora a evidência novamente. O objeto `evaluation` continua separado e não recebe campos de identidade.

`VERIFIED` significa integridade corroborada dentro do ambiente operacional controlado. Não significa autenticidade universal do produtor, equivalência metodológica de runs, elegibilidade T10 ou aprovação de baseline. `UNVERIFIED` permite conservar uma avaliação válida sem inventar essas garantias. Protocolo adulterado é recusado.

## 2. Git Baseline

Worktree de desenvolvimento: `../clarus-bk020-e-f01`; branch `feat/bk-020-e-f01-evaluator-boundary`; HEAD `b9be554403a8796849656b9811a62208d289b65a`, inicialmente limpo e sem staging. Histórico confirmado: `b9be554`, `b4a03d5bc649ff005d134bb82934d7b0284262fc`, `98028d8d5de0cd2ae4f11a5938be1a2c767b4183`, `ff07f4b270c0254d44f657cd40268d360167ebd8`.

Original: `../Clarus`; branch `feat/bk-020-ai-evaluation`; HEAD `ff07f4b270c0254d44f657cd40268d360167ebd8`; sete modificados, sete untracked e staging vazio. SHA-256 inicial do index: `0a32e49d035e202cecd216b441a5b5229b6a95e56e7010cd2e8a220d726d7908`.

Inspeções: `git worktree list --porcelain`, status, branch, HEAD, log, diff de nomes, diff cached e untracked. Git utilizado: WSL `/usr/bin/git`, versão 2.43.0. O lock administrativo permanece: `BK-020 E-F02 managed with WSL Git; preserve cross-environment worktree metadata`. Não se reparou, removeu ou recriou o worktree; não se executou prune, gc, reset, clean, rebase, merge ou amend.

O helper de proveniência lê o vínculo WSL quando chamado pelo Python Windows e converte seu caminho somente em memória. Mantém o diretório administrativo específico do worktree, preservando seu HEAD/index; Git resolve `commondir`. Os comandos de corroboração usam `--no-optional-locks` e não escrevem index ou referências.

## 3. Approved Decisions

Vigentes: D-N01, D-N02, D-N03, **D-N04**, **D-N05** e D-N08, conforme autorização desta rodada. D-N04/D-N05 eram pendências no documento histórico da E-F01 e foram ratificadas nesta autorização; não se reescreve retrospectivamente aquele contrato aprovado.

Preservados E-D01, E-D02, E-D08, núcleo restritivo PD-10, D-15/D-17/D-18/D-19 e demais decisões ratificadas A–D. LIMITED continua adiado; nenhuma decisão sobre holdout, baseline, retenção ou compartilhamento foi tomada.

Fontes realmente consultadas: contrato `backend/evaluation/PHASE_E.md` em `98028d8`; relatório `PHASE_E_F02_REPORT.md`; quatro componentes E-F02; `ef02_support.py`, `ef02_oracle.py`, testes e mutações E-F02; código/contratos A–D; pré-análise H4 e revisão independente E-F02 disponíveis no registro local de Claude Code. Não se copiou implementação E+E.1.

Identificadores SHA-256 dos textos consultados no registro local: pré-análise H4 `2f3c121be23354a9ece00db7f7a19c25c6be7f50feaf664ef83d53e54a4c58df`; revisão E-F02 `8261c1f65633a35fae899e8e2143fd6cdbe7d5d94a73814480f6b48d0ad50ce7`. O relatório não reproduz o registro privado nem seus caminhos absolutos.

## 4. E-F02 Baseline

`scoring.py`: preparação offline validada e orquestração dos avaliadores B. `scoring_process.py`: interpretador fresco, preparação/pontuação no filho, observação de imports e bloqueios operacionais Python. `scoring_protocol.py`: JSON estrito e validação de avaliação completa. `scoring_client.py`: pipes limitados, timeout, PID independente e falhas sem fallback.

O oráculo permanece exclusivamente histórico, obtido por Git archive de `ff07f4b`; nenhum resultado novo atualiza seu esperado. Foram preservadas a entrada explícita da constante de insuficiência, ausência versus vazio, spans por code point e todas as famílias de métricas.

## 5. Core Boundary

O manifest declara 20 arquivos locais: inicializadores `apps`, `apps.documents` e `apps.documents.evaluation`; `chunking.py`; `answerability`, `contracts`, `digests`, `extraction`, `grounding`, `metrics`, `schema`, `sources`, `spans`, `validation`, `scoring`; os três componentes de execução/protocolo; e os dois componentes novos de identidade. A lista exata está em `scorer_identity_source.LOCAL_FILES`.

Preparação e métricas constituem o código semântico. Bootstrap, protocolo, cliente e corroboração integram explicitamente a base técnica que controla e verifica sua execução; o cliente não calcula métricas e é proibido no filho. Os componentes declarados não são apresentados como inventário observado: este é produzido separadamente.

Runner, corpus Django, ORM, settings, comandos, ingestão/RAG de produção, provider, comparador, endpoints, administração e UI ficam fora. Um novo módulo local executado exige declaração e revisão da fronteira; não é incorporado silenciosamente só porque existe no checkout.

## 6. Runtime Inventory

O observador existente foi ampliado. O perfil registra entrada de módulos, código local efetivamente chamado e nomes/arquivos de execução. Audit hooks registram tentativas de import e origens resolvidas de extensões nativas. A união desses eventos com `sys.modules` preserva imports transitórios, inclusive módulos removidos depois de executar.

A evidência inclui nome, origem normalizada, presença final, execução observada, origens de execução, distribuição, digest de arquivo, digests de código e geração controlada. O snapshot ocorre depois da preparação, pontuação e carregamento das dependências de verificação. O perfil permanece ativo durante a corroboração. Um contador de eventos detecta também imports repetidos do mesmo nome depois do snapshot; inventário que mudou perde verificabilidade. O perfil é encerrado somente pelo entrypoint após produzir a evidência. O cliente recusa nomes finais que não estejam no inventário da identidade e confere presença e origens locais contra o diagnóstico operacional independente.

Tentativas de desabilitar o observador fora do cleanup do entrypoint são bloqueadas. O scorer não apaga módulos para simular ausência. Controles descartáveis removem módulos deliberadamente para verificar que o observador mantém o evento.

Resumo quantitativo de uma execução limpa (fonte A descartável, caso G-01): **423 entradas** — 199 `stdlib`, 165 `external`, 30 `stdlib-generated` (namedtuple), 19 `local` (os 20 arquivos declarados exceto `scoring_client.py`, proibido no filho, mais `__main__` = `scoring_process.py`), 8 `attempt-only` e 2 `native-generated`. Os 8 `attempt-only` são imports opcionais de pypdf/python-docx não instalados (`Crypto`, `PIL`, `PIL.Image`, `arabic_reshaper`, `cryptography`, `fontTools`, `fontTools.ttLib`, `rnc2rng`): nenhum código executado nem módulo carregado. Se algum deles for instalado e passar a carregar, a distribuição não declarada torna a identidade `UNVERIFIED`.

Canais de execução fora do observador (revisão, §32): o perfil Python é por thread. O filho registra também, por audit hook global, criação de thread (`_thread.start_new_thread`, `_thread.start_joinable_thread`), carga nativa (`ctypes.dlopen`), construção de função/código (`function.__new__`, `code.__new__`) e `exec` de objeto de código que não é corpo de módulo. Qualquer ocorrência gera `runtime_execution_unobserved`; a presença de módulos de subinterpretador (`_interpreters` e afins) no inventário gera o mesmo código também na corroboração do cliente. O núcleo legítimo não usa nenhum desses canais. Não se bloqueia a execução: a avaliação continua válida, apenas sem identidade verificada.

## 7. Classification

As categorias são `stdlib`, `local`, `external`, `stdlib-generated`, `native-generated`, `attempt-only` e `unknown`. A proibição operacional Django/OpenAI/psycopg/produção continua independente da classificação e invalida a execução conforme E-F02.

Biblioteca padrão requer nome reconhecido pelo interpretador e origem compatível; fontes/extensões existentes têm bytes conferidos e identificados no ambiente. Desde a revisão (§32, F-02), o código executado sob um nome padrão também é vinculado à fonte: digests de código de uma entrada `stdlib` precisam pertencer à compilação sem execução do arquivo `.py` correspondente; entrada padrão com código executado mas sem fonte `.py` (built-in, frozen, namespace, extensão) gera `runtime_stdlib_code_mismatch`. Na execução limpa, os 102 módulos padrão com código observado coincidem integralmente com suas fontes. Módulo local exige arquivo da fronteira declarada. Externo exige correspondência real entre origem e distribuição/RECORD declarado. Um arquivo em `site-packages` não é classificado como padrão apenas por sua localização.

`attempt-only` registra import sem módulo carregado nem código executado, como opcionais ausentes de extração. Não representa uma dependência executada. Imports Python removidos conservam origem/código pelo perfil; imports nativos resolvidos conservam origem pelo audit hook. Módulo executado ou carregado de origem desconhecida gera `runtime_component_unknown`.

Geração por `collections.namedtuple` é reconhecida pelo chamador real; geração de dataclasses é vinculada ao evento de execução da fábrica padrão. Os módulos auxiliares nativos `cython_runtime` e `_cython_3_2_9`, sem fonte Python, são tratados explicitamente e vinculados ao binário observado de `lxml.etree`. Outra geração nativa desconhecida não recebe promoção automática.

## 8. Identity Contract

Contrato interno `clarus.ai-evaluation.scorer-identity/1`:

- `manifest`: componentes locais canônicos, dependências externas, ambiente e configuração explícita.
- `runtime_inventory`: observação real, separada da declaração.
- `provenance`: commit declarado, token de localização e hashes canônico/raw dos componentes.
- `integrity`: `VERIFIED` ou `UNVERIFIED`, com códigos de lacunas/inconsistências.
- `fingerprint`: SHA-256 da representação canônica do manifest.
- `evidence_digest`: SHA-256 do envelope completo de evidência, exceto ele próprio.

O token de localização é hash do diretório resolvido; não é caminho privado em claro e não participa do fingerprint. Commit, PID, tempos e ordem incidental de observação também não participam dele. A evidência de execução e a proveniência podem mudar entre execuções compatíveis sem mudar a identidade de código/ambiente.

Os códigos distinguem ausência de Git, código untracked/dirty, fonte ausente, dependência incompatível/desconhecida, origem divergente, execução sem fonte corroborada e manifest inconsistente. Um digest raiz correto sem essas provas não recebe `VERIFIED`.

## 9. Canonicalization

JSON UTF-8, chaves ordenadas, separadores fixos, sem NaN/Infinity, componentes e arquivos ordenados por caminho/nome. Caminhos relativos usam `/`. SHA-256 usa bytes reais ou a única transformação de checkout explicitamente comprovada.

Fonte idêntica ao blob usa seus bytes sem normalização. CRLF só equivale a LF quando o blob contém LF sem CR/NUL, o arquivo é exatamente sua transformação completa para CRLF e a política Git permite essa conversão. Atributos relevantes são lidos e corroborados; filtros, encoding, ident ou atributos não comprovados recusam a transformação. `-text` e `eol=lf` não autorizam uma conversão indiscriminada. Conteúdo real alterado nunca é corrigido por normalização.

Digests dos objetos de código removem somente filenames de checkout: preservam bytecode, constantes, nomes, assinatura, flags, tabelas de exceções/linhas e estrutura de código. São confrontados com compilação **sem execução** das fontes locais verificadas. O cache limitado armazena somente resultados de objetos de código imutáveis; não substitui leitura/hash das fontes, Git ou dependências.

## 10. Local Source Verification

O filho resolve origens efetivas e verifica sua pertença à fronteira, bytes atuais, correspondência com o contexto do controlador e código realmente executado. Inicializadores ancestrais e do pacote são arquivos obrigatórios. Nome lógico e arquivo precisam corresponder; shadowing ou múltiplas origens contraditórias são lacunas de integridade.

A análise estrutural dos 20 arquivos complementa o inventário: resolve imports relativos e dependências locais, inclusive caminhos ainda não exercitados; import dinâmico não resolvível é conservador. Ela não substitui observação dinâmica nem pretende resolver toda metaprogramação Python.

## 11. Git Provenance

O controlador obtém commit/HEAD, blobs por `git cat-file --batch`, atributos e staging relevante com comandos de leitura. A comparação do arquivo atual com HEAD detecta dirty; a comparação independente com o commit declarado corrobora a atribuição de origem. Arquivos fora da fronteira não invalidam automaticamente o núcleo.

O cliente repete essas verificações sobre os arquivos de origem da execução. O teste decisivo mantém fonte A, avaliação A, manifest A, digests coerentes e todos os demais controles positivos, mas atribui a evidência ao commit C. A única recusa exigida é `git_source_mismatch`. Neutralizar apenas essa corroboração faz o teste de proveniência falhar; nenhum blocker de serialização ou dirty mascara o resultado.

Não se usa o SHA do commit inteiro como identidade do scorer. Commits temporários ocorreram exclusivamente em repositórios descartáveis com nomes/e-mails sintéticos e sem push.

## 12. Environment D-N04

Ambiente mínimo: implementação Python, `sys.version`, cache tag, ABI, largura de ponteiro, Unicode, hash do interpretador efetivo e, no Windows testado, DLL do runtime. Componentes padrão observados com arquivos verificáveis também integram a identificação do ambiente.

Extração TXT usa a biblioteca padrão/normalização identificadas. PDF usa `pypdf`; DOCX usa `python-docx`. Distribuições e relações módulo/distribuição são resolvidas por `importlib.metadata`; requisitos ativos/transitivos são interpretados com `packaging` já instalado, sobre um ambiente de marcadores explícito formado só por valores do interpretador, sem consulta ao host (F-06, §29). Nenhuma dependência ou lockfile foi adicionada.

A verificação confere os bytes dos arquivos instalados contra seus hashes RECORD, resolve a origem dos módulos observados e registra os digests efetivos no manifest. Arquivos pyc são excluídos: o filho usa cache novo e não os reutiliza. RECORD não se autoautentica; a prova é consistência da instalação local dentro do modelo controlado, não assinatura do fornecedor. Mesmo nome/versão com bytes distintos não resulta em igualdade inventada.

Dependências da execução limpa (todas com arquivos RECORD conferidos byte a byte):

| Distribuição | Versão | Papel | Requisitos ativos | Arquivos no manifest |
|---|---|---|---|---|
| `pypdf` | 6.21.2 | direct | — | 65 |
| `python-docx` | 1.2.0 | direct | `lxml`, `typing-extensions` | 125 |
| `packaging` | 26.3 | direct (verificação de requisitos) | — | 29 |
| `lxml` | 6.1.3 | transitive | — | 178 |
| `typing-extensions` | 4.16.0 | transitive | — | 5 |

Ambiente: CPython `3.13.15 (tags/v3.13.15:4061bc4, Aug  5 2026, 13:05:39) [MSC v.1944 64 bit (AMD64)]`, cache tag `cpython-313`, ABI `cp313-win_amd64`, 64 bits, Unicode **15.1.0**, hashes do interpretador e de `python313.dll`, e 199 componentes padrão observados. `packaging` integra o manifest porque é carregado no filho pela verificação; atualizá-lo muda o fingerprint (conservador).

O filho usa interpretador fresco `-I -B -S`, cache de bytecode novo e somente backend/dependências explicitamente controlados. `-S` evita inicialização automática de `site`/`.pth`. Não se afirma sandbox do SO nem reprodução integral do host.

## 13. Unknown Dependencies

Módulo local adicional, arquivo sem origem válida, distribuição não declarada, versão ausente, requisito incompatível ou bytes divergentes impedem identidade positiva. A identidade não completa silenciosamente campos desconhecidos com valores presumidos.

Os controles incluem módulo novo real, import dinâmico, módulo sem origem, import de diretório fora da fronteira, distribuição com metadados desconhecidos e alteração controlada dos bytes lidos de dependências diretas/transitivas. As alterações de bytes de teste não modificam a instalação: o leitor é instrumentado e o teste comprova que o arquivo alvo foi efetivamente lido e recusado por `dependency_bytes_mismatch`.

## 14. Dirty Code

A entrega em desenvolvimento é propositalmente dirty/untracked até revisão e commit posterior: **não é controle positivo de proveniência**. Seus resultados podem conter `evaluation` válido e `identity.integrity.status = UNVERIFIED`.

Controles positivos usam os 20 arquivos atuais em Git descartável, normalizados para LF e commitados somente ali. Arquivos relevantes modificados, removidos e untracked são conservadores. Alterações em documentação e `admin.py`, não carregados pelo scorer, preservam o fingerprint quando a fronteira e ambiente permanecem iguais.

## 15. Positive Controls

| ID | Controle exigido | Evidência executável |
|---|---|---|
| P03-01 | Mesma fonte/ambiente: fingerprint estável | `test_clean_actual_child_verified`, `test_pid_checkout_and_irrelevant_commit` |
| P03-02 | Duas execuções isoladas coerentes | baseline A e execução B com fontes iguais |
| P03-03 | PID não participa da identidade | PIDs diferentes A/B, fingerprint igual |
| P03-04 | Ordem do inventário não muda digest | `test_inventory_order_does_not_change_fingerprint` |
| P03-05 | Checkout legítimo distinto compatível | clone real e `test_line_endings_only_when_git_proves_checkout` |
| P03-06 | Mudança em admin preserva identidade | commit B real |
| P03-07 | Mudança documental preserva identidade | commit B real |
| P03-08 | Dependências conhecidas verificadas | versões/RECORD/origens e papéis conferidos no baseline |
| P03-09 | Inicializadores legítimos incluídos | três inicializadores obrigatórios e controles ancestrais |
| P03-10 | Evidência depois de preparação/pontuação | PID de preparação e scorer executado no inventário final |
| P03-11 | Golden E-F02 preservado | suíte E-F02, objeto inteiro |
| P03-12 | Isolamento E-F02 preservado | suíte E-F02, imports/PID/ambiente |
| P03-13 | No-fallback preservado | falhas e mutante M-03 E-F02 |
| P03-14 | Avaliação e identidade separadas | `evaluation` sem fingerprint; dirty mantém a mesma avaliação |
| P03-15 | Git clean verificável | repositório A descartável e corroboração independente |

| P03-16 | Fingerprint estável entre casos | 29 cenários golden distintos não rejeitados na mesma fonte: um único fingerprint, todos VERIFIED (sonda de revisão R01, §32) |

Resultado final destes controles: **PASS** — todos cobertos por testes aprovados na rodada final (§23) e, para P03-16, pela sonda R01 da rodada final.

## 16. Negative Controls

A tabela distingue execução real, adulteração de evidência e instrumentação de leitura/metadados. Alterar uma declaração de versão testa o verificador; não equivale a executar outro interpretador.

| ID | Ataque | Evidência / resultado exigido |
|---|---|---|
| A03-01 | metrics alterado | dirty/commit relevante; fórmula realmente alterada em C descartável |
| A03-02 | grounding alterado | alteração real do arquivo, UNVERIFIED ou fingerprint distinto |
| A03-03 | answerability alterado | alteração real do arquivo, mesma guarda |
| A03-04 | dependência indireta alterada | contratos e novo módulo efetivamente importado em D |
| A03-05 | inicializador ancestral | execuções com apps/documents inicializadores modificados |
| A03-06 | novo módulo local | arquivo real executa e aparece no inventário |
| A03-07 | módulo não declarado | `runtime_component_unknown`, sem VERIFIED |
| A03-08 | módulo proibido | negativos reais E-F02 Django/OpenAI/psycopg/ORM |
| A03-09 | dependência desconhecida | módulo/origem reais desconhecidos; metadados com versão vazia |
| A03-10 | versão externa distinta | metadado lxml instrumentado e corroboração do manifest adulterado |
| A03-11 | transitiva alterada | lxml/typing-extensions: bytes lidos alterados; mutação M03-05 |
| A03-12 | implementação Python distinta | declaração adulterada/recalculada: environment_mismatch |
| A03-13 | versão Python distinta | declaração adulterada e mutação de sua participação no digest |
| A03-14 | Unicode distinto | declaração adulterada e mutação de sua participação no digest |
| A03-15 | biblioteca extração alterada | extraction.py real e bytes lidos de pypdf alterados |
| A03-16 | arquivo removido | inicializador real removido, source_missing |
| A03-17 | hash de componente falso | envelope recalculado; manifest/source mismatch |
| A03-18 | raiz falsa | evidence_digest coerente, fingerprint falso: recusa específica |
| A03-19 | manifest A atribuído a C | commits reais; somente corroboração Git causa recusa |
| A03-20 | origem inexistente | módulo real sem origem e origem de evidência adulterada |
| A03-21 | código dirty | alteração real antes do commit, UNVERIFIED |
| A03-22 | sys.path adicional | módulo executa de diretório externo real, origem unknown |
| A03-23 | shadowing | módulo criado no filho aponta para fonte local incompatível com seu nome |
| A03-24 | módulo removido | import real seguido de del sys.modules; origem/execução retidas |
| A03-25 | import dinâmico não verificável | import_module com nome variável efetivamente executado |
| A03-26 | evidência parcial | manifest/inventário sem componentes obrigatórios recusado |
| A03-27 | evidência contraditória | VERIFIED com issues e origem incoerente recusados |
| A03-28 | mudança irrelevante | B real mantém identidade verificada e mesmo fingerprint |
| A03-29 | identidade legada | contrato legado recusado; módulo E+E.1 não importado |
| A03-30 | avaliador distinto/mesmo commit declarado | C semântico identificado; falsa atribuição isolada no controle Git |
| A03-31 | inventário falsificado | protocolo adulterado, controle legítimo passa antes do ataque |
| A03-32 | avaliação válida/identidade inválida | execuções dirty/unknown mantêm avaliação e status separado |

Acrescentados na revisão (§32), todos com execução real do filho em fonte commitada e limpa, exigindo `UNVERIFIED`, o código específico e `evaluation` idêntico ao baseline (`test_execution_outside_observer_is_not_verified`):

| ID | Ataque | Código exigido |
|---|---|---|
| A03-33 | import de fora da fronteira dentro de thread, depois removido de `sys.modules` | `runtime_execution_unobserved` |
| A03-34 | `spec.loader.exec_module` de arquivo externo dentro de thread, sem `sys.modules` | `runtime_execution_unobserved` |
| A03-35 | fonte externa executada com `__name__` de módulo padrão já verificado | `runtime_stdlib_code_mismatch` |
| A03-36 | `types.FunctionType` com código externo e globals padrão | `runtime_execution_unobserved` |
| A03-37 | `exec` de objeto de código de função | `runtime_execution_unobserved` |
| A03-38 | biblioteca nativa via `ctypes` | `runtime_execution_unobserved` |
| A03-39 | subinterpretador `_interpreters` | `runtime_execution_unobserved` |
| A03-40 | WMI indisponível no filho (disponibilidade, F-06) | execução bem-sucedida, sem operação bloqueada, `VERIFIED` e avaliação idêntica |

Antes da correção, A03-33, A03-34 e A03-35 produziam **`VERIFIED` falso** em execução real (sonda de revisão, código pré-correção). A03-36/37 foram derivados do desenho da correção; seu resultado pré-correção não foi medido.

Resultado final: **PASS** para A03-01–A03-40 na rodada final. Controles de versões Python/Unicode são de declaração/corroborabilidade; a execução real validada usa o Python informado no §12.

## 17. Cross-Commit Tests

Os repositórios descartáveis são construídos a partir dos arquivos da feature, com Git real. Não recebem `.env`, credenciais, runs ou conteúdo de E+E.1. Variantes derivam por clone local, sem hardlinks; nenhum push.

| Variante | Mudança real | Resultado final |
|---|---|---|
| A | 20 fontes limpas commitadas | VERIFIED |
| B | README e admin.py não utilizado | commit diferente, fingerprint igual |
| C | módulo relevante; controle adicional altera efetivamente Hit@5 | fingerprint diferente; valor diferente apenas no clone semântico |
| D | módulo indireto/local/dinâmico ou origem adicional | observado; não verificado quando não declarado |
| E | inicializador de pacote/ancestral | fingerprint diferente ou dirty não verificado |
| F | manifest A coerente atribuído a C | git_source_mismatch, sem outro blocker |

Resultado final: todas as variantes A–F passaram na rodada final (§23). Os commits sintéticos são recriados a cada execução em diretórios temporários, com data corrente; seus hashes variam entre execuções e não são evidência estável. O que se verifica são as relações exigidas: commit B ≠ A com fingerprint igual; C ≠ A com fingerprint diferente; F recusado somente por `git_source_mismatch`. Fingerprint da fonte A com o código final (sonda R01, segunda rodada final): `0c1026dc7fd3d6aaf7f9fcde91b8d3c0ac27f4a679b286eed1468ed2b8c74dcc`, idêntico nos 29 cenários golden não rejeitados. Ele muda com qualquer alteração dos 20 arquivos declarados. Valores anteriores correspondem a versões anteriores do código: `28658fe0…` (herdado), `3e4f5274…` (após F-01–F-04). Controle positivo no worktree real: no commit `b16b92f`, o worktree real produziu `VERIFIED` com fingerprint `3e4f5274…`, **idêntico** ao da fonte A sintética com o mesmo código. Mesmos 20 arquivos, repositório diferente, mesma identidade.

## 18. Mutation Tests

`ef03_mutation_probe.py` executa cada guarda sobre evidência real de A e commits B/C. O caso legítimo deve passar primeiro; apenas uma política é neutralizada em uma cópia descartável; a detecção exige `AssertionError` da propriedade relevante, não erro de fixture/import/serialização. Probes de projeção isolam a participação de um componente no fingerprint; o inventário, a alteração de fontes e a execução isolada também têm controles completos no §15–17.

| ID | Política neutralizada | Oráculo focalizado |
|---|---|---|
| M03-01 | ignorar módulo adicional | categoria unknown não pode ser aceita |
| M03-02 | omitir inicializadores da projeção | hash de inicializador alterado precisa mudar a raiz |
| M03-03 | inventário filtrado como allowlist | módulo transitório realmente executado precisa aparecer |
| M03-04 | remover apenas corroboração Git | F precisa falhar somente por git_source_mismatch |
| M03-05 | omitir transitivas da projeção | lxml alterado precisa mudar a raiz |
| M03-06 | omitir versão Python | ambiente alterado precisa mudar a raiz |
| M03-07 | omitir Unicode | ambiente alterado precisa mudar a raiz |
| M03-08 | ignorar dirty | fonte real diferente de HEAD precisa registrar code_dirty |
| M03-09 | classificar origem desconhecida como padrão | origem desconhecida não pode ganhar identidade positiva |
| M03-10 | aceitar fingerprint falso | erro específico com demais digests coerentes |
| M03-11 | usar somente sys.modules final | evento removido continua obrigatório |
| M03-12 | usar commit inteiro como identidade | B precisa preservar a raiz |
| M03-13 | não vincular código executado sob nome padrão à fonte | digest de código estranho numa entrada `stdlib` precisa gerar `runtime_stdlib_code_mismatch` |
| M03-14 | ignorar canais de execução fora do observador | mesma evidência com/sem evento de thread precisa diferir em `runtime_execution_unobserved` |

Resultado final E-F03: **14/14 mutantes detectados, 0 sobreviventes** (14 passed, 49,28 s). Cada caso passa primeiro o controle legítimo e falha no mutante com o `AssertionError` da propriedade, não por erro de fixture/import. Nenhum mutante permanece no worktree. As mutações E-F02 são reexecutadas separadamente; não se consideram aprovadas por herança do relatório anterior.

## 19. Protocol Changes

Mudanças privadas: requisição pode transportar `identity_context`, sempre substituído pelo cliente por sua própria leitura da fonte efetiva; sucesso contém `identity` ao lado de `evaluation` e `runtime`. Não se adiciona campo público em run/comparison.

O cliente valida a estrutura, raiz, evidence_digest, fonte, commit, instalação, ambiente, presença final de módulos, origem local e hash da constante efetivamente enviada. `VERIFIED` autodeclarado sem corroboração é erro controlado `invalid_output`; fonte legitimamente dirty/unknown produz `UNVERIFIED` sem mexer na pontuação. Campos incompletos, tipos incompatíveis e estados contraditórios não são aceitos como identidade verificada.

O `identity_context` da requisição tem cada item de `issues` validado como texto não vazio (endurecimento da revisão, F-03), evitando falha não controlada no filho. `ProtocolError` é subclasse de `ValueError`, portanto as recusas de corroboração do cliente são sempre convertidas em `ScoringProcessError("invalid_output", phase="identity")`, sem exceção crua.

JSON, limites 4 MiB, stderr limitado, timeout, PID independente, limpeza e ausência de fallback continuam. A evidência técnica pode aumentar o custo e o tamanho da resposta; exceder limites continua sendo falha segura, sem avaliação parcial.

## 20. D-N05 Legacy Identity

O fingerprint legado in-Django é diagnóstico histórico não atestado. Não comprova equivalência H4, não é aceito pelo contrato novo, não é importado e não autoriza T10. A aplicação futura de D-N05 ao comparador pertence à E-F05; não foi implementada aqui.

## 21. E-F02 Preservation

Resultado final: **E-F02 + mutações E-F02: 99 passed, 0 failed, 0 skipped** (955,93 s), sobre o código final (segunda rodada final). O golden permanece integral: valores, floats sem arredondamento, arrays na ordem histórica, nulls, estados, diagnósticos e denominadores. G-01–G-32 incluem casos repetidos; são **25 inputs distintos**, não 32 inputs únicos. Os casos históricos de rejeição G-18/G-19/G-29 continuam rejeitados. As quatro observações fake adicionais do caminho C continuam cobertas.

Preparação no filho, PID, ambiente, imports proibidos, controles de rede/banco/clientes falsos, monkeypatch/settings/ready do pai, ausente versus vazio, insuficiência explícita, spans/D-25, bytecode obsoleto, timeout, saída inválida e no-fallback são reexecutados sem alterar seu oráculo.

Execuções preliminares não são evidência final: na fase Codex houve uma rodada enquanto o protocolo ainda mudava e uma rodada do harness de mutações que atingiu seu timeout. Na recuperação, o código herdado passou E-F02 (99 passed) antes das correções. A primeira rodada final também passou (99 passed, 1.072,97 s). Ambos os resultados são intermediários em relação a F-06 e **não** são usados como evidência. O número acima é da segunda rodada final, executada depois da última alteração de código.

## 22. X9

**X9 é um mutante equivalente — não "resolvido" por teste.** A versão anterior deste relatório afirmava "X9 resolvido por teste direcionado"; a revisão (§32, F-04) mostrou que isso superestimava a evidência.

Definição histórica (revisão E-F02): em `scoring.py`, `if "canary" in document:` → `if False:`, isto é, desativar a inserção dos canários do manifest no catálogo global. Essa inserção é **redundante**: `prepare_case` (`contracts.py`) adiciona novamente todo canário do manifest ao catálogo efetivo, e a validação de artefatos (`validation.py`) já resolveu cada canário antes da preparação, de modo que nenhum caminho de erro diverge. `test_x9_original_mutant_is_equivalent` aplica exatamente esse mutante e exige igualdade com o oráculo `ff07f4b` no caso com canário em contexto e no caso comum. Nenhum golden pode matar X9; ele é classificado como equivalente com evidência executável.

`test_global_canary_x9_historical_golden` cobre o **comportamento**: canário do manifest no contexto, fontes e spans coerentes, nenhum caso do dataset o declara adversarial, avaliação do núcleo legítimo canonicamente idêntica ao oráculo `ff07f4b`. O mutante comportamental remove os anchors canários do `PreparedCase` efetivo, em cópia descartável. O teste agora exige que a primeira diferença esteja em `groundedness.adversarial_context_spans` e que o anchor do canário em contexto seja exatamente o que desaparece (falha pela propriedade, não por fixture).

Ressalva verificada: `adversarial_context_spans` enumera todo o catálogo global, então esse mutante comportamental também é detectado num caso **sem** o canário em contexto (diferença de tamanho da lista, sonda R12). O canário em contexto não é condição necessária para a detecção; o teste prova a presença do canário no catálogo efetivo e sua cobertura em contexto. Nenhum cálculo legítimo de canários foi modificado.

## 23. Regression Results

| Grupo | Resultado final |
|---|---|
Segunda rodada final, executada sequencialmente (sem suítes concorrentes) depois da última alteração de código (correção F-06):

| Grupo | Resultado final |
|---|---|
| E-F03 controles/protocolo/fontes/cross-commit/X9 (`test_evaluation_phase_ef03.py`) | **64 passed**, 0 failed/skipped, 488,00 s |
| E-F03 mutações focalizadas (`test_evaluation_phase_ef03_mutations.py`) | **14 passed** (14/14 mutantes detectados), 49,28 s |
| E-F02 golden/isolamento/falhas + mutações E-F02 | **99 passed**, 0 failed/skipped, 955,93 s |
| A–D offline (8 suítes) | **1.137 passed**, 0 failed/skipped, 63,85 s |
| Sondas de revisão descartáveis (fora do repositório, §32) | 14 sondas: 13 passed; R12 falhou por refutar a hipótese que testava ("mutante comportamental silencioso sem canário em contexto") — é a evidência de F-04, não defeito do produto |
| PostgreSQL real | **65 coletados; não executados, bloqueados por ambiente** (reconfirmado nesta rodada) |

A contagem E-F03 passou de 54 (código herdado) para 64: +7 ataques de execução fora do observador, +1 teste de equivalência X9 e +2 testes de F-06 (controle do fallback WMI e filho real com WMI indisponível). A primeira rodada final (62 passed, 488,39 s; mutações 14 passed; E-F02 99 passed; A–D 1.137 passed) antecede F-06 e não é usada como evidência final.

Comandos usam o Python existente do ambiente Windows via WSL, settings `config.settings.test` e DB_NAME/USER/PASSWORD sintéticos, host `127.0.0.1`, porta `1`. Nenhuma configuração institucional ou credencial entra no filho. Execução paga: zero; chamadas OpenAI reais: zero.

A regressão offline executa `test_evaluation_phase_a.py`, `b.py`, `c.py`, `c2.py`, `c_hardening.py`, `d.py`, `d1.py` e `d2.py`. E-F02 e E-F03 são executadas com seus arquivos específicos. O harness de mutação tem controles positivos antes dos negativos.

## 24. PostgreSQL

**Não executado por bloqueio ambiental.** Os três arquivos PostgreSQL foram coletados: 65 testes (reconfirmado na rodada final com `--collect-only`). `docker.exe info` confirmou, também na rodada final, ausência da pipe local `dockerDesktopLinuxEngine`; não se iniciou Docker nem serviço PostgreSQL. Não se instalou pgvector, não se acessou banco institucional e não se atribui aprovação de integração a testes somente coletados.

Identidade e pontuação pura não exigem PostgreSQL. O check de migrations usa conexão sintética local com timeout curto e avisa que o histórico aplicado não pôde ser consultado.

## 25. Static Checks

Segunda rodada final, sobre o código final:

- `ruff check .` (ruff 0.17.2): **All checks passed**.
- `ruff format --check .`: **438 arquivos já formatados**.
- `git diff --check` (Git WSL): PASS. Os 10 arquivos da entrega, inclusive os untracked, foram conferidos diretamente: somente LF, sem espaços finais.
- Django `check` (`config.settings.test`): **0 issues**.
- `makemigrations --check --dry-run`: **exit 0, `No changes detected`**, 133 s, com `RuntimeWarning` ao consultar o histórico de migrations pela conexão sintética local (`127.0.0.1:1`). Não se apresenta isso como validação de banco. Nenhuma migration foi criada.
- Privacidade: busca nos 10 arquivos por nomes pessoais, e-mails, caminhos absolutos locais e padrões de segredo: nenhuma ocorrência. Commits sintéticos dos clones usam somente `ef03@example.invalid`.

## 26. Files Changed

| Arquivo | Justificativa |
|---|---|
| `backend/apps/documents/evaluation/scorer_identity.py` | contrato, canonicalização, ambiente, dependências, inventário e corroboração |
| `backend/apps/documents/evaluation/scorer_identity_source.py` | fontes locais, política EOL e leitura Git no controlador |
| `backend/apps/documents/evaluation/scoring_process.py` | ampliar observador existente e produzir identidade no filho |
| `backend/apps/documents/evaluation/scoring_client.py` | contexto de origem e corroboração independente da resposta |
| `backend/apps/documents/evaluation/scoring_protocol.py` | campos internos e validação da identidade |
| `backend/tests/ef03_support.py` | fontes Git sintéticas/descartáveis e cliente de teste |
| `backend/tests/ef03_mutation_probe.py` | probes isolados das guardas críticas |
| `backend/tests/test_evaluation_phase_ef03.py` | controles reais, protocolo, cross-commit e X9 |
| `backend/tests/test_evaluation_phase_ef03_mutations.py` | 14 mutações focalizadas, uma por cópia |
| `backend/evaluation/PHASE_E_F03_REPORT.md` | este relatório e contrato técnico da feature |

Nenhum outro arquivo é autorizado por este inventário. A lista final de status/diff, incluindo untracked, precisa coincidir com ele.

## 27. Acceptance Criteria

PASS nesta matriz significa evidência técnica desta entrega, produzida pelo mesmo agente que implementou e revisou; não é revisão independente. Fechamento: **36/36 atendidos**, AC-34 e AC-36 com a ressalva indicada.

| Critério | Estado | Evidência |
|---|---|---|
| AC-EF03-01 — Trabalho no worktree correto sobre b9be554 | PASS | §2 e §31; branch/HEAD/lock conferidos no início e no fim |
| AC-EF03-02 — Original e 14 arquivos E+E.1 preservados | PASS | §31: 14 SHA-256, listagem do index, staging vazio, branch e HEAD idênticos ao início |
| AC-EF03-03 — Identidade restrita ao núcleo isolado | PASS | §5; B (README/admin.py) preserva fingerprint |
| AC-EF03-04 — Manifest canônico determinístico | PASS | §8–9; P03-01–05; P03-16: 29 cenários, um fingerprint |
| AC-EF03-05 — Módulos carregados observados dinamicamente | PASS | §6; D/transitório; A03-33–39 após correção F-01 |
| AC-EF03-06 — Origens locais e externas identificadas | PASS | §7/10/12 |
| AC-EF03-07 — Inicializadores relevantes cobertos | PASS | §10; controles E; M03-02 |
| AC-EF03-08 — Dependências indiretas relevantes cobertas | PASS | D; lxml e typing-extensions com RECORD |
| AC-EF03-09 — Módulos adicionais não declarados detectados | PASS | A03-06/07; M03-01/03/11 |
| AC-EF03-10 — Dependências desconhecidas impedem identidade positiva | PASS | §13; attempt-only só sem carga/execução |
| AC-EF03-11 — Imports dinâmicos não verificáveis são conservadores | PASS | A03-25; análise estrutural; A03-34/36/37 |
| AC-EF03-12 — Arquivos locais vinculados à origem efetiva | PASS | código observado/bytes/Git §10–11; padrão vinculado à fonte (F-02, M03-13) |
| AC-EF03-13 — Manifest coerente mas incompatível com Git é rejeitado | PASS | F real (`git_source_mismatch` isolado) e M03-04 |
| AC-EF03-14 — Arquivos ausentes/adulterados detectados | PASS | A03-16/17; fonte e protocolo |
| AC-EF03-15 — Dirty não recebe origem verificada | PASS | controles antes do commit; M03-08 |
| AC-EF03-16 — Mudança irrelevante preserva identidade | PASS | B real e M03-12 |
| AC-EF03-17 — Alteração relevante muda identidade ou verificabilidade | PASS | C/D/E; Hit@5 realmente alterado em clone |
| AC-EF03-18 — Implementação/versão Python registradas | PASS | §12; A03-12/13; M03-06 |
| AC-EF03-19 — Unicode registrado | PASS | §12; A03-14; M03-07 |
| AC-EF03-20 — Dependências de extração registradas | PASS | pypdf/python-docx/stdlib (§12) |
| AC-EF03-21 — Transitivas relevantes registradas | PASS | lxml/typing-extensions; M03-05 |
| AC-EF03-22 — Ambiente incompatível/desconhecido sem equivalência presumida | PASS | corroboração de ambiente/metadados; layout não Windows cai em UNVERIFIED (§29) |
| AC-EF03-23 — Protocolo privado compatível com E-F02 | PASS | §19; E-F02 99 passed |
| AC-EF03-24 — Evaluation histórico idêntico | PASS | golden inteiro contra `ff07f4b`, §21 |
| AC-EF03-25 — Isolamento de processo preservado | PASS | PID/preparação/imports E-F02; a identidade não aciona subprocesso do host (F-06, A03-40) |
| AC-EF03-26 — Ausência de fallback preservada | PASS | falhas e M-03 E-F02 |
| AC-EF03-27 — Legado in-Django não autoriza equivalência | PASS | contrato legado recusado; `identity.py` legado inexistente neste worktree e não importado |
| AC-EF03-28 — Nenhuma integração T09/T10 | PASS | somente os 10 arquivos do §26 mudaram; nenhum consumidor da identidade |
| AC-EF03-29 — run/1 e comparison/1 públicos inalterados | PASS | runner/comparison/schemas sem diff em relação a b9be554 |
| AC-EF03-30 — LIMITED adiado | PASS | nenhuma implementação/estado novo |
| AC-EF03-31 — E-D08 holdout preservada | PASS | corpus/dataset intactos, sem baseline/tuning |
| AC-EF03-32 — PD-10 preservada | PASS | sintéticos, mensagens fixas, origens relativas; varredura de privacidade §25 |
| AC-EF03-33 — Adversariais relevantes aprovados | PASS | §16 (A03-01–39) e E-F02 |
| AC-EF03-34 — Mutações críticas detectadas | PASS com ressalva | 14/14 E-F03; X9 é equivalente (provado), não morto — §22 |
| AC-EF03-35 — Regressões offline pertinentes aprovadas | PASS | A–D 1.137 passed; E-F02 99 passed; PostgreSQL não executado (§24) |
| AC-EF03-36 — Nenhum commit/staging/push nos worktrees | PASS com exceção autorizada | esta rodada autorizou commits locais na branch E-F01 somente após aprovação técnica; nenhum push/merge/rebase/amend; original intocado (§31) |

## 28. Trust Chain Audit

| Etapa | Produção / corroboração | Ausência/adulteração / fail-closed | Teste sensível |
|---|---|---|---|
| execução → observação | perfil + audit + sys.modules no filho | módulo ausente do envelope ou override de observador é recusado | D, imports removidos, controles de instrumentação |
| observação → origem | arquivo de módulo e frame real, origens de execução, normalização | desconhecida, múltipla ou shadowing: UNVERIFIED | unknown/path/shadow; M03-01/09/11 |
| origem → bytes | hash do arquivo e código compilado confrontado com execução | bytes/código divergentes: sem VERIFIED | relevantes, fonte falsa e bytecode E-F02 |
| bytes → Git | HEAD, blob declarado, checkout e staged relevantes | dirty/untracked/atribuição falsa: UNVERIFIED | C/F e M03-04/08 |
| externo → instalação | metadata, requisitos ativos, arquivos RECORD e origem do módulo | versão/origem/bytes desconhecidos: UNVERIFIED | controles de metadados/bytes e M03-05 |
| ambiente → manifest | Python efetivo, DLL, Unicode e stdlib observada | declaração incompatível: recusa de corroboração | A03-12–15 e M03-06/07 |
| manifest → raiz | JSON canônico e SHA-256 | raiz falsa/parcial: erro de protocolo | M03-02/10/12 |
| evidência → status | filho calcula issues; cliente verifica novamente | VERIFIED contraditório/sem prova: invalid_output | protocolo com controle positivo antes do ataque |

Um novo módulo Python exercitado não pode ser omitido pelos mecanismos observados sem violar os controles de inventário; inicializadores são explicitamente obrigatórios. Uma transitiva conhecida participa do manifest e tem arquivos conferidos. A atribuição de A a C falha mesmo com digests coerentes. Dirty e origem desconhecida não recebem promoção. Mudança irrelevante não exige igualdade de commit. PID/timestamp/commit inteiro não são fingerprint.

A pontuação não consulta a identidade para alterar métricas. A identidade não autoriza comparabilidade nem T10 nesta feature. As garantias são limitadas ao ambiente controlado e aos mecanismos observados; os limites do §29 continuam.

## 29. Remaining Limitations

O inventário prova caminhos exercitados, complementados pela fronteira estrutural declarada; não é resolução universal de imports/metaprogramação em todos os caminhos possíveis. Extensões C, geração de código e inicialização do interpretador exigem uma base confiável. Os auxiliares Cython reconhecidos são específicos da instalação testada; outros precisam evidência e revisão, sem promoção por semelhança de nome.

RECORD/metadata e hashes Git corroboram consistência local, não assinatura/autenticidade de fornecedor ou produtor. Um administrador hostil, interpretador comprometido ou produtor que controla o host inteiro está fora da garantia. Não há PKI, assinatura, atestação remota, container nem sandbox completa. Os bloqueios operacionais são Python, não isolamento de rede do SO.

Dependências podem impedir verificação em ambientes diferentes; uma única implementação real de Python foi validada nesta rodada. Arquivos/ambiente podem sofrer alterações concorrentes fora do modelo operacional controlado; as releituras reduzem inconsistências, não fornecem snapshot atômico ou atestação do kernel. O manifest não é prova universal da equivalência semântica de bibliotecas nativas.

Persistem: captura em Django; ausência de atestação integral do SUT; autenticidade do produtor; suficiência de observações históricas ainda não comprovada; provider não determinístico; ground truth sem revisão humana independente; holdout pequeno e parcialmente sobreposto; LIMITED adiado; baselines sem aprovação formal; PostgreSQL não executado. Nada disso é resolvido por igualdade de fingerprints.

Limitações acrescentadas pela revisão:

- **Plataforma única.** Somente CPython 3.13.15 Windows foi executado. Dois pontos são específicos desse layout: o reconhecimento da fábrica de dataclasses usa `sys.base_prefix/Lib/dataclasses.py`, e o binário de runtime hasheado é `pythonXY.dll`. Em outro layout (por exemplo Linux), o código gerado por dataclasses não seria reconhecido e a identidade ficaria `UNVERIFIED` — falha conservadora, nunca `VERIFIED` falso — e a biblioteca compartilhada do runtime não seria hasheada além do executável. Portar exige revisão e validação próprias.
- **Canais de execução.** Threads, ctypes, construção de função/código, `exec` de código não-módulo e subinterpretadores são detectados e tornam a identidade `UNVERIFIED`, mas não são impedidos. Código nativo carregado por outros meios (extensões já verificadas por bytes RECORD) e manipulação em nível C de objetos de código continuam fora da observação Python. `marshal.loads` não é tratado como canal porque é usado legitimamente na importação de módulos frozen; código assim criado só executa por `exec` de módulo (vinculado à fonte) ou por função (detectado).
- **Custo.** Construir e corroborar a identidade aumenta o tempo de cada execução isolada; a suíte E-F02 + mutações passou de cerca de 254 s (relatório E-F02) para 883–1.073 s nas execuções desta rodada no mesmo host. Não há limite de tempo novo; o timeout E-F02 permanece.
- **Ambiente de marcadores PEP 508.** Para não acionar `platform.uname()`/WMI no filho (F-06), os marcadores de requisitos são avaliados com valores do próprio interpretador (`python_version`, `python_full_version`, `implementation_*`, `os_name`, `sys_platform`, `extra`), usando o avaliador interno `_evaluate_markers` do `packaging` instalado. Um marcador que dependa de `platform_machine`, `platform_release`, `platform_system` ou `platform_version` torna a identidade `UNVERIFIED` (`dependency_marker_unverified`); nenhum requisito instalado hoje usa essas chaves. A API interna é coberta pelo fingerprint (arquivos do `packaging`); uma mudança dela resulta em `UNVERIFIED`, não em `VERIFIED` falso.
- **Fingerprint e caminhos de execução.** O ambiente inclui os componentes padrão efetivamente observados. Nos 29 cenários golden o conjunto e o fingerprint foram idênticos; um caminho de código que carregue um módulo padrão adicional mudaria o fingerprint (divergência conservadora, sem `VERIFIED` falso).

Pendentes D-N06, D-N07 e D-N09. Também continuam pendências de aprovação de baseline, retenção/compartilhamento definitivos e critérios de features antes de baseline que não foram ratificados nesta rodada. D-N02 não declara reavaliação histórica operacional.

## 30. Scope Compliance

Somente E-F03 e o teste X9 estritamente autorizado. Não se alteraram fórmulas legítimas, avaliadores A/B, runner C, comparador, schemas públicos, corpus, dataset, RAG, models, migrations, endpoints ou UI. Nenhuma integração scorer → runner/comparador. Nenhuma E-F04/E-F05/E-F06, comparison/2 ou anchor-revalidation/1. Nenhuma execução paga, baseline, publicação ou retenção automática.

PHASE_E.md e documentação aprovada E-F02 permanecem byte-idênticos a b9be554. O legado E+E.1 não foi copiado/importado. Logs de execução e observações sintéticas permanecem somente em memória/IPC/diretórios temporários de teste; este relatório registra resultados técnicos sanitizados, sem respostas ou contextos brutos.

## 31. Git Final State

Fechamento: **preservado**. Conferência inicial e final da sessão de recuperação, ambas com Git WSL:

- Worktree E-F01: branch `feat/bk-020-e-f01-evaluator-boundary`, base `b9be554`, lock administrativo presente e inalterado, nenhum prune/gc/repair/reset/clean/rebase/merge/amend. Antes dos commits: exatamente os 10 arquivos do §26 (3 modificados, 7 untracked), staging vazio.
- Original `../Clarus`: branch `feat/bk-020-ai-evaluation`, HEAD `ff07f4b`, os mesmos 14 arquivos (7 M, 7 ??) com SHA-256 idênticos aos registrados pelo Codex no início da feature e à conferência do início desta sessão; listagem lógica do index (`git ls-files -s`) idêntica; staging vazio. Nenhum desses arquivos foi lido para alteração, restaurado, commitado ou descartado.

Commits locais na branch E-F01, sem push, sem amend e sem reescrita de histórico. Os três primeiros foram criados após a primeira rodada final: `06861e8` (identidade), `bb79256` (protocolo) e `b16b92f` (testes e relatório). Um controle positivo posterior expôs F-06, e a correção, os testes e este relatório atualizado vão num quarto commit `fix`, criado somente depois da segunda rodada final. Este relatório integra esse quarto commit e, por isso, não registra o próprio hash.

Inventário original, SHA-256 inicial e comparação final:

| Caminho relativo original | Estado | SHA-256 | Final |
|---|---|---|---|
| `.gitignore` | M | `a259b6d116b35e5f08579ca9c7f36fe95025c8468933e1c543637253eea96d9b` | idêntico |
| `backend/apps/documents/evaluation/comparison.py` | M | `ef077a0f462e31172c5c233081d2681fdd117535fc16adaf128539de6a99f0f4` | idêntico |
| `backend/apps/documents/evaluation/comparison_schema.py` | M | `0b14b131ad656cca9dea333e11c4f5b65587e1cc449c4c270d90632dba113d12` | idêntico |
| `backend/apps/documents/evaluation/runner.py` | M | `3e8a09a1b9ab360bde189ed7841c53272ca07530c4fd3f0448bb6174c3770d4b` | idêntico |
| `backend/evaluation/PHASE_D.md` | M | `e0d9ae4c348d43e02865ae5ab3ec24692a70cda9bf78e0b0cb280eeba3ec97c0` | idêntico |
| `backend/tests/test_evaluation_phase_d.py` | M | `00f989dccbe681a6afafffc5ccdc61db20e9bde99cf1adc1491a697d42d83cff` | idêntico |
| `backend/tests/test_evaluation_phase_d2.py` | M | `eb9ecd2eddbd07123315b34716622955d7e6364941fc0c0451987b06d09d25d7` | idêntico |
| `backend/apps/documents/evaluation/identity.py` | ?? | `d5950d3eb14e1ecb09d81c4949cd07953a44ed53d7b652706e12e383b9be40d2` | idêntico |
| `backend/evaluation/PHASE_E.md` | ?? | `1f280f0dcf7d35ed274c19b47a8c35b98c321a006954d73c57947e3fb39c1b11` | idêntico |
| `backend/evaluation/PHASE_E_REPORT.md` | ?? | `3da3a9ae29af15895b9a63419f19c97b2cb62dbbaa5378be8a9c64c1a36db8b3` | idêntico |
| `backend/tests/test_evaluation_phase_e.py` | ?? | `7458d1a43f8fb1d3293606fa57926c22cf9c857b4b99d813b039b2d3173f49e0` | idêntico |
| `backend/tests/test_evaluation_phase_e1.py` | ?? | `b399e229550fde68c264a457143a7839fa04f8ecee84ffee79913ad25fd0bf95` | idêntico |
| `backend/tests/test_evaluation_phase_e1_mutations.py` | ?? | `0e9418baff94937faee7f2d366310f91bdea4d313deba8dc6634945d14ec271b` | idêntico |
| `backend/tests/test_evaluation_phase_e_mutations.py` | ?? | `f98882d4d0297d4ae9b0146cab6d42f1e68a64f6154b9d04e7ffe0727019b47f` | idêntico |

Nenhum staging ou commit no worktree original. Nenhum push. Commits de teste existem também nos clones descartáveis, com identidade sintética. O lock administrativo permanece. A auditoria inclui untracked; não depende apenas de git diff.

## 32. Recovery and Critical Review

**Estado recuperado.** O Codex deixou os 10 arquivos do §26, com o relatório ainda com marcadores de resultado. Não havia logs de teste persistidos no worktree; os resultados intermediários relatados por ele não foram usados. Primeira execução da recuperação, sobre o código herdado sem alterações: E-F03 **54 passed**, mutações E-F03 **12 passed**, E-F02 + mutações **99 passed**. As falhas intermediárias relatadas (X9, protocolo/artefatos E-F02, mutações, Ruff) não se reproduziram no estado herdado. Pendências reais: fechamento do relatório, revisão crítica e rodada final.

**Revisão crítica.** O código foi tratado como não confiável. Catorze sondas descartáveis, fora do repositório, executaram o filho real a partir de clones Git limpos e commitados, independentemente dos testes do Codex. Findings:

| ID | Severidade | Finding | Reprodução | Correção / estado |
|---|---|---|---|---|
| F-01 | **Alta** | `VERIFIED` falso com código executado fora do observador: o perfil é por thread. Um import de fora da fronteira numa thread, removido depois de `sys.modules`, virava `attempt-only`. `exec_module` de arquivo externo numa thread não deixava nenhum rastro. | `__init__.py` commitado com thread → status `VERIFIED`, `issues: []` (2 sondas) | Audit hook global registra criação de thread, `ctypes.dlopen`, `function.__new__`, `code.__new__` e `exec` de código não-módulo → `runtime_execution_unobserved`; subinterpretadores detectados no inventário. Corrigido; A03-33/34/36–39; M03-14. |
| F-02 | **Alta** | `VERIFIED` falso com fonte externa executada sob nome de módulo padrão: só os bytes do arquivo padrão eram conferidos, não o código executado sob esse nome. | `exec(compile(fonte_externa), {'__name__': 'json'})` → `VERIFIED` | Código de entradas `stdlib` vinculado à compilação da fonte `.py`; sem fonte → mismatch. Corrigido; A03-35; M03-13. Os 102 módulos padrão legítimos com código coincidem. |
| F-03 | Baixa | `identity_context.issues` aceitava itens não textuais, o que podia quebrar o filho sem erro controlado. Só o cliente produz esse campo. | análise de código | Itens validados como texto não vazio. Corrigido. |
| F-04 | Média (documental) | O relatório afirmava "X9 resolvido". X9 histórico é mutante **equivalente**. O mutante comportamental do teste é detectado pelo tamanho do catálogo em qualquer caso, não pelo canário em contexto. | sondas R12/R13 | Teste de equivalência adicionado, golden X9 precisado, §22 reescrito. |
| F-05 | — | Duas execuções isoladas, na primeira corrida após ociosidade (uma num clone sintético e outra no worktree real já commitado), terminaram com `operational_boundary_violated` e não se repetiram nas tentativas seguintes. | intermitente | Explicado por F-06. |
| F-06 | **Alta (disponibilidade; introduzido pela E-F03)** | A identidade chamava `packaging.markers.default_environment()` no filho, e `Marker.evaluate()` a chama sempre. Ela consulta `platform.uname()`, que no Windows usa WMI. Quando a consulta WMI falha ou expira, `platform` recorre a subprocessos (`cmd /c ver`). O audit hook E-F02 bloqueia e registra esses subprocessos, e `platform` engole o erro. O filho então reporta violação operacional e descarta uma avaliação válida. Falha conservadora: nunca `VERIFIED` falso. | WMI tornado indisponível num `__init__.py` commitado: o filho com o `scorer_identity.py` do commit `b16b92f` falha com 3 `subprocess.Popen` bloqueados (sonda R14). Mecanismo reproduzido também fora do filho. | Marcadores avaliados sobre ambiente explícito, só com valores do interpretador, sem `platform.uname()`. Chaves de host não disponíveis → `UNVERIFIED`. Corrigido em commit `fix` posterior aos três commits iniciais. `test_wmi_fallback_control_reaches_subprocess` prova que a simulação alcança o fallback; `test_identity_does_not_trigger_platform_subprocess` exige filho real `VERIFIED` sem operação bloqueada. |

Verificações próprias sem defeito encontrado: fingerprint idêntico em 29 cenários golden (R01). Controle positivo no worktree real commitado: `VERIFIED`, fingerprint igual ao da fonte sintética. Shadowing, origem desconhecida, `sys.path` adicional, código executado sob nome local, código gerado sob nome de namedtuple forjado, atribuição a commit errado, dirty, mudança semântica real, mudança irrelevante, desligamento do observador e evidência contraditória no protocolo continuam recusados. Nenhum consumidor trata `UNVERIFIED` como comparabilidade. O inventário estático `LOCAL_FILES` é uma fronteira declarada, confrontada com a observação dinâmica: módulo local executado fora dela é `unknown`, e a lista não é usada como prova de execução. Portanto não se recriou a dependência de inventário autorreferencial da Fase E antiga.

Sequência real: F-01 a F-04 foram corrigidos e validados numa primeira rodada final. Os três commits iniciais foram então criados. Um controle positivo posterior no worktree real expôs F-06, ligando-o às duas ocorrências de F-05. A implementação foi reaberta e F-06 corrigido em um quarto commit (sem amend). **Todas** as verificações foram repetidas numa segunda rodada final. Os números do §23 são dessa segunda rodada, sobre o código final.

## 33. Final Status

**Veredito: APPROVED WITH DOCUMENTED LIMITATIONS.**

Os 12 critérios de aprovação da rodada são atendidos com evidência da rodada final: semântica E-F02 preservada (golden integral, 99 passed), inclusive a disponibilidade do filho quando o WMI do host falha (F-06 corrigido); identidade ligada aos módulos e dependências efetivamente executados, inclusive canais fora do perfil (F-01/F-02 corrigidos); fingerprint canônico e estável; alterações relevantes identificadas; origem Git corroborada; evidência parcial/contraditória conservadora; D-N04 e D-N05 respeitadas; protocolo privado compatível; adversariais e mutações críticas aprovados; worktrees preservados; nenhum contrato público ou regra A–D alterados.

Limitações que condicionam a aprovação (§24, §29): plataforma única (CPython 3.13.15 Windows), PostgreSQL não executado, X9 equivalente e não morto, canais nativos/C fora da observação Python, custo maior por execução, marcadores de host tratados como não verificáveis e o uso de uma API interna do `packaging`. Também condiciona a aprovação o fato de os três primeiros commits conterem F-06, corrigido no quarto. A implementação e a revisão foram feitas pelo mesmo agente.

`VERIFIED` continua significando integridade corroborada no ambiente controlado. Não autoriza equivalência metodológica, T10, baselines nem integração com o comparador. A E-F03 está tecnicamente pronta para permitir o **planejamento** da E-F04. Esta aprovação não autoriza iniciá-la.
