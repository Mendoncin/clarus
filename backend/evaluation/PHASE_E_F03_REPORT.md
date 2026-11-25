# BK-020 — E-F03: identidade verificável do núcleo isolado

## 1. Executive Summary

Estado desta entrega: a auditoria independente da E-F03 e, depois, da C01 concluiu **CHANGES REQUIRED**. O único bloqueante novo da C01, **C01-H01 HIGH**, é tratado pela manutenção E-F03-C02 (§35); a E-F03 permanece sem aprovação independente. O veredito do §33 é anterior à auditoria e não vale como aprovação. A implementação foi iniciada pelo Codex e interrompida por limite de uso; foi recuperada, concluída, revisada criticamente e validada por Claude Code (§32). Na conclusão inicial descrita até §33, implementação e revisão foram feitas pelo mesmo agente: **naquela etapa não houve revisão independente por outro agente**. Os resultados até §33 são históricos da E-F03; §34 registra a C01, cuja janela temporal foi reprovada. Somente §35 contém a validação desta C02.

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

A evidência inclui nome, origem normalizada, presença final, execução observada, origens de execução, distribuição, digest de arquivo, digests de código e geração controlada. O snapshot ocorre depois da preparação, pontuação e carregamento das dependências de verificação. O perfil permanece ativo durante a construção/corroboração, mas fora de preparação/pontuação registra somente entradas de módulo; é desligado pelo entrypoint depois de `build_identity`, antes de `runtime()` e da serialização. O contador de imports/entradas de módulo é comparado ao snapshot depois da construção do manifest e do fingerprint; divergência nessa janela gera `module_inventory_changed`. Não se afirma que o inventário cubra atomicamente toda a emissão. O cliente recusa nomes finais que não estejam no inventário da identidade e confere presença e origens locais contra o diagnóstico operacional independente.

O audit hook continua instalado durante o fechamento da identidade, diagnóstico e serialização. Na C02, `unobserved` é consultado depois das etapas de evidência e do fingerprint, antes de decidir `integrity`: eventos até ali produzem `runtime_execution_unobserved` e `UNVERIFIED`. Depois de `encode(reply)` e do tratamento do limite de saída, uma conferência imediatamente anterior à escrita descarta os bytes de sucesso se `unobserved` tornar a identidade `VERIFIED` desatualizada. Nesse caso emite `ok: false`, `identity_failed`, sem identidade nem avaliação. Não há reconstrução, nova tentativa ou observador adicional. Essa conferência cobre eventos registrados até sua leitura; não constitui transação atômica com a escrita em stdout (§29, M-01).

Tentativas de desabilitar o observador fora do cleanup do entrypoint são bloqueadas. O scorer não apaga módulos para simular ausência. Controles descartáveis removem módulos deliberadamente para verificar que o observador mantém o evento.

Resumo quantitativo de uma execução limpa (fonte A descartável, caso G-01): **423 entradas** — 199 `stdlib`, 165 `external`, 30 `stdlib-generated` (namedtuple), 19 `local` (os 20 arquivos declarados exceto `scoring_client.py`, proibido no filho, mais `__main__` = `scoring_process.py`), 8 `attempt-only` e 2 `native-generated`. Os 8 `attempt-only` são imports opcionais de pypdf/python-docx não instalados (`Crypto`, `PIL`, `PIL.Image`, `arabic_reshaper`, `cryptography`, `fontTools`, `fontTools.ttLib`, `rnc2rng`): nenhum código executado nem módulo carregado. Se algum deles for instalado e passar a carregar, a distribuição não declarada torna a identidade `UNVERIFIED`.

Canais de execução fora do observador (revisão, §32): o perfil Python é por thread. O filho registra também, por audit hook global, criação de thread (`_thread.start_new_thread`, `_thread.start_joinable_thread`), carga nativa (`ctypes.dlopen`), construção de função/código (`function.__new__`, `code.__new__`) e `exec` de objeto de código que não é corpo de módulo. Uma ocorrência registrada até a decisão de integridade gera `runtime_execution_unobserved`; se registrada depois e até a conferência final, impede emitir sucesso com `VERIFIED` por meio de `identity_failed`. A presença de módulos de subinterpretador (`_interpreters` e afins) no inventário gera o mesmo código também na corroboração do cliente. O núcleo legítimo não usa nenhum desses canais. Não se bloqueia esse canal de execução: antes da decisão de integridade a avaliação é preservada com `UNVERIFIED`; se uma identidade positiva já fechada perde confiança na etapa final, a saída conservadora descarta a avaliação (§35).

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
| evidência → status | filho consulta `unobserved` após fingerprint; cliente verifica novamente | evento até a decisão: UNVERIFIED; VERIFIED contraditório/sem prova: invalid_output | B-01 e controles temporais C02 (§35) |
| status → bytes → escrita | audit ativo; conferência de `unobserved` após serializar e antes de escrever | identidade positiva conhecida como inválida: descarta bytes de sucesso, identity_failed | C02: selo, entrada/JSON/bytes da serialização; sem retry |

Na janela coberta pelo snapshot e pela comparação do contador, um novo módulo Python exercitado deixa evidência ou invalida o inventário; inicializadores são explicitamente obrigatórios. Uma transitiva conhecida participa do manifest e tem arquivos conferidos. A atribuição de A a C falha mesmo com digests coerentes. Dirty e origem desconhecida não recebem promoção. Mudança irrelevante não exige igualdade de commit. PID/timestamp/commit inteiro não são fingerprint.

A pontuação não consulta a identidade para alterar métricas. A identidade não autoriza comparabilidade nem T10 nesta feature. As garantias são limitadas ao ambiente controlado e aos mecanismos observados; os limites do §29 continuam.

## 29. Remaining Limitations

O inventário prova caminhos exercitados, complementados pela fronteira estrutural declarada; não é resolução universal de imports/metaprogramação em todos os caminhos possíveis. Extensões C, geração de código e inicialização do interpretador exigem uma base confiável. Os auxiliares Cython reconhecidos são específicos da instalação testada; outros precisam evidência e revisão, sem promoção por semelhança de nome.

RECORD/metadata e hashes Git corroboram consistência local, não assinatura/autenticidade de fornecedor ou produtor. Um administrador hostil, interpretador comprometido ou produtor que controla o host inteiro está fora da garantia. Não há PKI, assinatura, atestação remota, container nem sandbox completa. Os bloqueios operacionais são Python, não isolamento de rede do SO.

Dependências podem impedir verificação em ambientes diferentes; uma única implementação real de Python foi validada nesta rodada. Arquivos/ambiente podem sofrer alterações concorrentes fora do modelo operacional controlado; as releituras reduzem inconsistências, não fornecem snapshot atômico ou atestação do kernel. O manifest não é prova universal da equivalência semântica de bibliotecas nativas.

Persistem: captura em Django; ausência de atestação integral do SUT; autenticidade do produtor; suficiência de observações históricas ainda não comprovada; provider não determinístico; ground truth sem revisão humana independente; holdout pequeno e parcialmente sobreposto; LIMITED adiado; baselines sem aprovação formal; PostgreSQL não executado. Nada disso é resolvido por igualdade de fingerprints.

Limitações acrescentadas pela revisão:

- **Plataforma única.** Somente CPython 3.13.15 Windows foi executado. Dois pontos são específicos desse layout: o reconhecimento da fábrica de dataclasses usa `sys.base_prefix/Lib/dataclasses.py`, e o binário de runtime hasheado é `pythonXY.dll`. Em outro layout (por exemplo Linux), o código gerado por dataclasses não seria reconhecido e a identidade ficaria `UNVERIFIED` — falha conservadora, nunca `VERIFIED` falso — e a biblioteca compartilhada do runtime não seria hasheada além do executável. Portar exige revisão e validação próprias.
- **Modelo de confiança (C01, M-01).** A identidade pressupõe execução controlada: código revisado, interpretador e host confiáveis. O observador (perfil + audit hook) roda dentro do mesmo processo que observa. Ele detecta desvios do código revisado, mas não oferece atestação independente contra código hostil que controle o próprio processo: esse código pode alterar o estado do observador, as estruturas de evidência ou agir abaixo do Python. As guardas incorporam a evidência registrada nas janelas de §6/§35 e recusam identidade positiva conhecida como inválida até a última conferência; não são sandbox nem defesa completa contra esse cenário, e não serão ampliadas indefinidamente para cobri-lo.
- **Janela temporal (C02, C01-H01).** `unobserved` é lido depois do fingerprint para decidir integridade e, para sucesso com identidade positiva, novamente após serializar, imediatamente antes da escrita. Um evento anterior à primeira decisão gera `UNVERIFIED`; um evento posterior registrado até a conferência final gera `identity_failed`. Não há garantia atômica entre a última leitura e a escrita, nem cobertura de execução deliberadamente iniciada por código que substitua stdout/estado do observador, sinais/callbacks hostis ou mecanismos abaixo de Python. Fechar essa cauda contra um processo adversário exigiria observação independente, fora do modelo aprovado (M-01); não se acrescentam mecanismos indefinidamente.
- **Canais de execução.** Threads, ctypes, construção de função/código, substituição de `__code__` (C01, B-01), `exec` de código não-módulo e subinterpretadores são detectados dentro das janelas descritas e impedem identidade positiva, mas não são impedidos. Código nativo carregado por outros meios (extensões já verificadas por bytes RECORD) e manipulação em nível C de objetos de código continuam fora da observação Python. `marshal.loads` não é tratado como canal porque é usado legitimamente na importação de módulos frozen; código assim criado só executa por `exec` de módulo (vinculado à fonte) ou por função (detectado).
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

**Veredito: APPROVED WITH DOCUMENTED LIMITATIONS.** *(Autoavaliação anterior à auditoria independente, que concluiu CHANGES REQUIRED. Superado pelo §34; a E-F03 não está aprovada.)*

Os 12 critérios de aprovação da rodada são atendidos com evidência da rodada final: semântica E-F02 preservada (golden integral, 99 passed), inclusive a disponibilidade do filho quando o WMI do host falha (F-06 corrigido); identidade ligada aos módulos e dependências efetivamente executados, inclusive canais fora do perfil (F-01/F-02 corrigidos); fingerprint canônico e estável; alterações relevantes identificadas; origem Git corroborada; evidência parcial/contraditória conservadora; D-N04 e D-N05 respeitadas; protocolo privado compatível; adversariais e mutações críticas aprovados; worktrees preservados; nenhum contrato público ou regra A–D alterados.

Limitações que condicionam a aprovação (§24, §29): plataforma única (CPython 3.13.15 Windows), PostgreSQL não executado, X9 equivalente e não morto, canais nativos/C fora da observação Python, custo maior por execução, marcadores de host tratados como não verificáveis e o uso de uma API interna do `packaging`. Também condiciona a aprovação o fato de os três primeiros commits conterem F-06, corrigido no quarto. A implementação e a revisão foram feitas pelo mesmo agente.

`VERIFIED` continua significando integridade corroborada no ambiente controlado. Não autoriza equivalência metodológica, T10, baselines nem integração com o comparador. A E-F03 está tecnicamente pronta para permitir o **planejamento** da E-F04. Esta aprovação não autoriza iniciá-la.

## 34. E-F03-C01 — Manutenção corretiva focalizada

Origem: a auditoria independente da E-F03 concluiu **CHANGES REQUIRED** com três findings (B-01, M-01, L-01). A C01 tratou esses três, sem mudar a arquitetura aprovada. Sua auditoria posterior encontrou C01-H01: a coleta do evento existia, mas a leitura antecipada de `unobserved` permitia `VERIFIED` falso. As garantias temporais deste §34 ficam corrigidas por §6, §29 e §35; os resultados abaixo são históricos da C01. L-01 foi aprovado e não foi reaberto na C02. Base: worktree `clarus-bk020-e-f01`, branch `feat/bk-020-e-f01-evaluator-boundary`, HEAD `38a1d93`, conferidos com Git WSL no início (sem alterações locais) e no fim. **Sem commits, staging ou push.** E-F04 não foi iniciada. Nenhuma chamada OpenAI.

### 34.1 Alterações

| Finding | Arquivo | Alteração |
|---|---|---|
| B-01 (obrigatório) | `scoring_process.py` | Nova `replaces_code(event, args)`: evento de auditoria `object.__setattr__` com nome `__code__` (comparado por `str.__eq__`, imune a `__eq__` de subclasse). O audit hook adiciona o evento ao conjunto `unobserved` existente. Na C01 isso só produzia `runtime_execution_unobserved` → `UNVERIFIED` se a ocorrência antecedesse a primeira consulta ao conjunto; eventos posteriores podiam ser ignorados (C01-H01). A C02 fecha essa propagação até os pontos explicitados em §35. Não bloqueia, não altera a pontuação e não cria sistema de identidade novo. Conservador para qualquer alvo; o scorer não atribui `__code__`. Confirmado no CPython 3.13.15 que `f.__code__ = g.__code__` emite exatamente `('object.__setattr__', (function, '__code__', code))`. |
| M-01 (documentação) | `scoring_process.py` (comentário), §29 | Modelo de confiança: execução controlada; o observador roda no mesmo processo que observa e não oferece atestação independente contra código hostil que controle esse processo. Guardas incorporam os eventos registrados até os pontos de decisão descritos em §6/§35; não serão ampliadas indefinidamente para esse cenário. |
| L-01 (disponibilidade) | `scorer_identity.py`, `scoring_process.py` | `_evidence(...)` envolve apenas as etapas cuja perda pode ser representada sem fabricar evidência: `external_dependencies` (lista vazia), `corroborate_git`, `structural_issues` e `verify_inventory` (só produzem issues). Falha inesperada → issue `identity_evidence_failed` → `UNVERIFIED`. Evidência obrigatória (fontes, ambiente, inventário) nunca recebe valor padrão. Se ela falhar, `main()` devolve erro controlado `identity_failed` em vez de encerrar o filho sem saída. |

Arquivos de teste: `test_evaluation_phase_ef03.py` (+18 testes), `ef03_mutation_probe.py` e `test_evaluation_phase_ef03_mutations.py` (M03-15). Métricas, runner, comparador, contratos públicos, corpus e dataset não foram alterados. O protocolo privado aceita o novo código de erro sem mudança de schema (códigos são strings não vazias).

### 34.2 `UNVERIFIED` × `identity_failed`

| | `UNVERIFIED` (B-01 ou L-01 recuperável) | `identity_failed` (L-01 obrigatório; C02, fechamento final) |
|---|---|---|
| Quando | `__code__` substituído e registrado antes da decisão de integridade; etapa de evidência só de issues falhou; qualquer guarda pré-existente | Falha inesperada no import ou em etapa obrigatória de `build_identity` (fontes, `environment()`, inventário); na C02 também identidade positiva invalidada até a conferência após serialização |
| Resposta do filho | `ok: true`, `evaluation`, `runtime`, `identity` completa e válida com `status: UNVERIFIED` e issues fixas (`runtime_execution_unobserved` / `identity_evidence_failed`) | `ok: false`, `error = {kind: internal, phase: identity, code: identity_failed}`, `runtime` |
| Cliente | Revalida a identidade; não pode promovê-la a `VERIFIED` | `ScoringProcessError("identity_failed", phase="identity")` |
| Objeto `evaluation` | **Preservado** sem alteração (testes reais exigem igualdade com a avaliação de referência) | **Não preservado**: o contrato de sucesso exige identidade completa e `ScoringProcessError` não carrega avaliação. Sem fallback, sem nova tentativa, sem identidade fabricada |
| Antes da C01 | B-01: `VERIFIED` possível; L-01: o filho terminava com traceback e o cliente via `empty_output` (avaliação perdida) | Idem: `empty_output`, agora substituído por um erro fixo diagnosticável |

Falhas de pontuação não são afetadas: a identidade só é construída depois de `score_request` e `validate_evaluation` terminarem sem erro. Mensagens de exceção não entram na identidade (testado no caso recuperável). O erro `identity_failed` tem só valores fixos, por construção.

### 34.3 Testes acrescentados

- `HIDDEN_EXECUTION["code-replacement"]` (filho real): código externo trocado em `__code__` → `UNVERIFIED` com `runtime_execution_unobserved`; avaliação igual à referência.
- `test_code_replacement_alone_blocks_verified` (filho real): os dois objetos de código vêm do mesmo arquivo commitado. Issues são **exatamente** `["runtime_execution_unobserved"]`, então só a guarda B-01 impede `VERIFIED`. Avaliação preservada, nenhuma operação bloqueada.
- `test_code_replacement_event_classification` (9 casos): positivo, subclasse de `str` com `__eq__` hostil, alvo `type`; negativos para outros atributos, `object.__getattr__`, argumentos malformados, nome `bytes` e `exec`.
- `test_code_replacement_guard_matches_real_audit_event` (controle): num interpretador isolado, o evento real emitido pela troca é reconhecido pela guarda (`0 → 1`). Também confirma que o hook ainda encaminha a guarda.
- M03-15: mutante que desativa a guarda é detectado (`CODE_REPLACEMENT_ACCEPTED`); controle legítimo passa antes.
- `test_identity_evidence_failure_is_unverified` (4 etapas): identidade estruturalmente válida, `UNVERIFIED`, `identity_evidence_failed`, sem vazamento da mensagem.
- `test_identity_evidence_failure_keeps_valid_evaluation` (filho real): `structural_issues` falha → `UNVERIFIED`, avaliação preservada.
- `test_mandatory_identity_failure_is_controlled` (filho real): `environment()` falha → `identity_failed`, fase `identity`, sem operação bloqueada.

### 34.4 Resultados finais

Executados em sequência, sem suítes concorrentes, de 18:53:02 a 19:20:35 (-03:00), depois da última alteração de código. SHA-256 dos 5 arquivos de código/teste alterados idênticos antes (18:52:43) e depois (19:21:03) das execuções. Uma execução E-F03 anterior, iniciada antes da última alteração (só comentário), foi interrompida e **descartada**. Resultados intermediários (14 testes direcionados e 15 mutações) também não são usados como evidência.

| Grupo | Resultado |
|---|---|
| E-F03 completa (`test_evaluation_phase_ef03.py`) | **82 passed**, 0 failed/skipped, 529,75 s (era 64; +18 da C01) |
| Mutações E-F03 | **15 passed** (15/15 detectados, inclusive M03-15), 43,59 s |
| E-F02 golden/isolamento/protocolo/falhas + mutações E-F02 | **99 passed**, 0 failed/skipped, 871,74 s |
| A–D offline (8 suítes, mesmas do §23) | **1.137 passed**, 0 failed/skipped, 59,33 s |
| `ruff check .` (0.17.2) | All checks passed |
| `ruff format --check .` | 438 arquivos já formatados |
| Django `check` (`config.settings.test`) | 0 issues |
| `makemigrations --check --dry-run` | exit 0, `No changes detected`, com `RuntimeWarning` de timeout na conexão sintética `127.0.0.1:1`. Não vale como validação de banco |
| `git diff --check` (Git WSL) | PASS; somente LF; staging vazio |
| PostgreSQL | **não executado** nesta rodada |
| X9 golden e equivalência X9 | executados dentro da suíte E-F03 acima |
| Sondas descartáveis do §32 (R01–R14) | não reexecutadas |

Comandos: Python 3.13.15 do venv existente, executado pelo PowerShell do Windows na raiz do worktree. Variáveis DB sintéticas, sem credencial.

### 34.5 Findings remanescentes e limitações

- **B-01 é detecção, não prevenção.** Código hostil no próprio processo pode contornar o observador (M-01). Alterações de código em nível C, alterações de `__defaults__`/`__kwdefaults__` (dados, não código) e mutações por outros meios não auditados continuam fora da guarda.
- **Conservadorismo.** Qualquer atribuição a `__code__` (inclusive numa classe) detectada até a decisão de integridade gera `UNVERIFIED`; se a identidade ainda positiva for invalidada depois e até a conferência final da C02, gera `identity_failed`. Nenhum caminho legítimo atual faz isso: nesta rodada, os controles positivos com filho real (`test_clean_actual_child_verified` e o filho com WMI indisponível) continuam `VERIFIED` com `issues: []`. A sonda dos 29 cenários golden (R01, §32) não foi reexecutada.
- **`except Exception` nas etapas de evidência** pode transformar um defeito do próprio código de identidade em `UNVERIFIED` permanente, nunca em `VERIFIED`. O controle positivo `VERIFIED` detecta essa regressão.
- **`identity_failed` ainda descarta a avaliação.** É limite do contrato atual (sucesso exige identidade completa), não fallback. Mudar isso exigiria alterar o contrato, fora do escopo.
- Continuam as limitações do §29: plataforma única, PostgreSQL não executado, X9 equivalente, canais nativos/C e custo.
- **Implementação e verificação feitas pelo mesmo agente.** A C01 exige revisão independente antes de qualquer commit.

### 34.6 Estado dos worktrees

- E-F01 (`clarus-bk020-e-f01`): branch `feat/bk-020-e-f01-evaluator-boundary`, HEAD `38a1d93`, lock administrativo presente, staging vazio. Exatamente 6 arquivos modificados, nenhum untracked: `scorer_identity.py`, `scoring_process.py`, `PHASE_E_F03_REPORT.md`, `ef03_mutation_probe.py`, `test_evaluation_phase_ef03.py`, `test_evaluation_phase_ef03_mutations.py`.
- Original (`Clarus`): branch `feat/bk-020-ai-evaluation`, HEAD `ff07f4b`, staging vazio, os mesmos 14 arquivos (7 M, 7 ??). Os 14 SHA-256 são idênticos aos do §31 (verificação somente leitura). Nenhum arquivo foi alterado.
- Nenhum commit, amend, reset, clean, prune, rebase, merge ou push. Commits só existem nos clones sintéticos descartáveis dos testes.

### 34.7 Status

**Veredito histórico da C01: READY FOR FOCUSED INDEPENDENT REVIEW, posteriormente CHANGES REQUIRED na auditoria independente por C01-H01 HIGH.** A E-F03 **não** está aprovada. A entrega corretiva vigente é a C02 (§35); nenhum commit ou E-F04 foi autorizado nesta rodada.

## 35. E-F03-C02 — Fechamento da propagação temporal (C01-H01 HIGH)

### 35.1 Escopo e correção

A auditoria independente da C01 concluiu **CHANGES REQUIRED**: um evento registrado durante `build_identity`, depois da leitura antecipada de `unobserved`, ainda permitia sucesso com identidade `VERIFIED`. A C02 trata exclusivamente essa propagação temporal. L-01 já foi aprovado e seu tratamento de exceções não foi modificado. M-01 permanece limitação explícita, não objetivo de atestação independente.

Ordem efetiva na C02:

1. Preparação e pontuação terminam; a avaliação é validada.
2. `build_identity` coleta/corrobora fontes, dependências, ambiente e inventário, constrói o manifest e calcula o fingerprint.
3. Consulta o conjunto vivo `unobserved` e compara a revisão do inventário; só então calcula `integrity`. Um evento registrado até essa consulta acrescenta `runtime_execution_unobserved` e produz `UNVERIFIED`.
4. Calcula `evidence_digest` e retorna a identidade. O entrypoint desliga o perfil e constrói o diagnóstico operacional; o audit hook permanece instalado.
5. Constrói e serializa a resposta, aplicando o limite de saída já existente.
6. Imediatamente antes de escrever em stdout, verifica se uma resposta de sucesso ainda contém identidade `VERIFIED` apesar de `unobserved` não vazio. Nesse caso descarta os bytes de sucesso e serializa apenas `{ok: false, error: {kind: internal, phase: identity, code: identity_failed}, runtime}`.

A última saída usa o erro privado já aceito, sem mudar protocolo/schema, reconstruir identidade, repetir pontuação ou acrescentar observador. `evaluation` continua idêntica nos sucessos `UNVERIFIED`; a falha final não transporta avaliação nem identidade, como exige o contrato de erro existente. Uma identidade já `UNVERIFIED` não precisa ser promovida nem reconstruída quando outro evento é registrado.

A primeira consulta cobre também eventos no próprio cálculo do fingerprint. Eventos no selo `evidence_digest`, no retorno/construção do diagnóstico e na serialização ficam sujeitos à conferência final. O inventário de módulos mantém sua janela específica (§6); a C02 não o transforma em observação integral de chamadas durante serialização.

### 35.2 Controles focalizados

`test_late_code_replacement_reaches_final_decision` acrescenta oito casos com filho real, fontes commitadas somente em Git descartável e troca real `f.__code__ = g.__code__`. Os dois objetos de código vêm do mesmo arquivo declarado. Os casos não adicionam audit hook: consultam o conjunto `unobserved` do observador existente e gravam uma testemunha fora dos artefatos/corpus. O teste exige `observed: true` antes de avaliar a decisão, captura e decodifica os bytes efetivamente devolvidos e verifica também o resultado no cliente.

| Momento do evento | Decisão exigida |
|---|---|
| Contexto, depois da consulta antiga da C01 | `UNVERIFIED`, issue exata `runtime_execution_unobserved`, avaliação igual ao baseline |
| Entrada da coleta de ambiente | Idem |
| Depois da verificação de inventário | Idem |
| Durante o cálculo do fingerprint | Idem |
| Depois do selo de evidência, antes do retorno | `identity_failed`, fase `identity`, sem avaliação/identidade |
| Entrada da serialização da resposta | Idem |
| Dentro da serialização, depois do texto JSON e antes do retorno dos bytes UTF-8 | Idem |
| Depois dos bytes de sucesso prontos | Idem |

Os casos finais exigem uma única troca com o filho, sem retry/fallback e sem operação bloqueada. Não basta o registro do evento: a identidade no wire precisa ser `UNVERIFIED` ou o wire precisa conter exclusivamente a resposta de erro conservadora. O controle legítimo existente exige `VERIFIED` com `issues: []`; o B-01 original e M03-15 permanecem intactos.

### 35.3 Resultados desta C02

Resultados efetivos em CPython 3.13.15 Windows e venv existente, chamado pelo WSL; DB_* sintéticos (`127.0.0.1:1`), sem credenciais reais. As suítes com filhos são executadas em sequência. A triagem focalizada inicial antecedeu a última asserção redundante da testemunha; os oito controles foram reexecutados na suíte completa com essa asserção e com os hashes dos cinco arquivos de código/teste estabilizados. Resultados históricos de §23/§34 não substituem esta reexecução.

| Grupo | Resultado C02 |
|---|---|
| Triagem focalizada preliminar: oito janelas, controle legítimo e B-01 original | **10 passed**, 80 deselected, 117,43 s |
| E-F03 completa + mutações E-F03 | **105 passed** (90 funcionais + 15/15 mutações detectadas, incluindo M03-14 e M03-15), sem falhas/skips, 709,91 s |
| Contraprova: oito novos casos sobre cópia descartável da C01 | **8 falhas esperadas**, 82 deselected, 94,76 s; quatro `VERIFIED` em vez de `UNVERIFIED` e quatro ausências de `identity_failed` |
| E-F02 + mutações E-F02 | **99 passed** (87 funcionais + 12/12 mutações detectadas), sem falhas/skips, 1.051,78 s informados pelo pytest |
| A–D offline (8 suítes) | **1.137 passed**, sem falhas/skips, 66,84 s |
| `ruff check .` / `ruff format --check .` | PASS / 438 arquivos formatados |
| Django `check` (`config.settings.test`) | 0 issues |
| `git diff --check` | PASS |
| PostgreSQL real, sondas R01–R14, chamadas OpenAI | Não executados |

Na contraprova, os dois arquivos de execução são os bytes preservados da C01 e o teste é o da C02, em um clone descartável separado do worktree. Em todos os casos a testemunha do conjunto existente passa antes da falha na decisão; nenhum caso falha por ausência do evento, erro de fixture ou setup. Isso demonstra sensibilidade à regressão temporal, sem confundir o registro do evento com a decisão.

X9 e a equivalência golden correspondente estão incluídos na E-F03 acima. As falhas recuperáveis/obrigatórias de L-01 e o positivo com WMI indisponível também foram reexecutados, sem alterar seu tratamento.

### 35.4 Limite preciso e condição de parada

A garantia é a incorporação dos eventos registrados no conjunto vivo até a consulta que decide integridade ou, para uma identidade ainda positiva, até a última consulta após serializar. Não há outra serialização de sucesso depois dessa última conferência. Se a conferência encontrar evidência invalidante, os bytes de sucesso já construídos não são escritos.

A leitura final e a escrita não são uma operação atômica. Código que deliberadamente controle o próprio processo pode adulterar o observador, substituir a escrita por código que gere eventos depois da conferência ou atuar por callbacks/canais abaixo de Python. Um observador in-process não atesta independentemente esse adversário. Esse é o limite M-01 do modelo aprovado; fechar essa cauda exigiria outra fronteira de confiança. A C02 para na conferência final, sem novos hooks, loops de reconstrução, observadores paralelos ou promessa de cobertura infinita.

### 35.5 Preservação e status

Conferência final, depois das regressões:

- E-F01: branch `feat/bk-020-e-f01-evaluator-boundary`, HEAD `38a1d93153a48dabb0b027c55dbf530343732396`, lock administrativo preservado, staging vazio e exatamente os mesmos seis arquivos modificados da C01, nenhum untracked. A C02 acrescenta alterações somente em `scorer_identity.py`, `scoring_process.py`, `test_evaluation_phase_ef03.py` e neste relatório; os dois arquivos de mutação herdados da C01 são byte a byte idênticos à entrada. O hash binário do index do E-F01 mudou em metadados de cache durante consultas Git, com conteúdo staged ainda idêntico ao HEAD; não foi restaurado nem reescrito para ocultar essa diferença.
- Original: branch `feat/bk-020-ai-evaluation`, HEAD `ff07f4b270c0254d44f657cd40268d360167ebd8`; status, hashes dos 14 arquivos (7 M, 7 ??) e bytes do index idênticos ao início desta rodada. Conferência somente leitura com `--no-optional-locks`.
- Os hashes dos cinco arquivos de código/teste da C01, já com o delta C02, são idênticos antes e depois da rodada completa. Nenhum runner, métrica, comparador, schema público, corpus, dataset ou dependência foi alterado.

Comandos efetivos: `pytest.main` sobre `test_evaluation_phase_ef03.py` + `test_evaluation_phase_ef03_mutations.py`, depois `test_evaluation_phase_ef02.py` + `test_evaluation_phase_ef02_mutations.py`, depois as oito suítes A–D do §23, todos com `-q`. A triagem acrescentou `-k 'late_code_replacement or clean_actual_child_verified or code_replacement_alone'`; a contraprova usou `-k late_code_replacement` na cópia C01. As variáveis DB sintéticas foram definidas no próprio Python. Logs e snapshots de preservação ficaram fora dos worktrees, em temporários.

**C02 — READY FOR FOCUSED INDEPENDENT REVIEW.** C01-H01 tem correção e controles sensíveis à regressão dentro da janela e do modelo de confiança descritos. **A E-F03 não está aprovada**; a entrega requer revisão independente focalizada. Não houve chamada OpenAI, início de E-F04, commit ou push nos worktrees. Commits dos controles continuam restritos a repositórios sintéticos descartáveis dos testes.
