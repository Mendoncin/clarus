# BK-023 — P3: implementação de Widget e página externa

Data: 2026-12-02. Este relatório distingue execução desta rodada, baseline histórica e limites observados. O veredito técnico independente permanece com Claude Code.

## 1. Escopo e decisões

Implementados S-10/T02 e S-11/T04 no nível E de D-01, sobre a infraestrutura P1/P2 aprovada. D-05: Chrome real/CDP nativo, sem biblioteca nova. D-06: embedding cross-site entre host `127.0.0.1` e Clarus `localhost`, em HTTP loopback. Preservadas D-02/D-04/D-07/D-12/D-15. Não houve implementação de Analytics, CI, P4, política de encerramento ou funcionalidade produtiva. D-10/D-11/D-13/D-14 continuam pendentes.

## 2. Git inicial e final

Baseline conferida antes de qualquer escrita: worktree `clarus-bk023`, branch `feat/bk-023-systemic-tests`, HEAD `27257be68c4dfc6cb9a54ac8128f5d1eda9daf0b`, status e staging vazios, nenhum untracked. Conferida a ancestralidade dos oito commits `8b3fc67`, `4e6ca76`, `bb6902e`, `12a6e3e`, `aafb919`, `1558d70`, `ad149c1`, `27257be` (todos exit 0). Worktrees registradas foram inventariadas; os registros WSL prunable/locked foram preservados.

Não foram executados commit, push, merge, rebase, amend, PR, checkout, criação de worktree ou limpeza de metadados Git. Os arquivos novos permanecem sem staging. A verificação final está em [validation.json](bk-023-evidence/p3/validation.json).

## 3. Pré-análise histórica original

O arquivo `BK-023-pre-analise-tecnica-completa.md` não foi localizado. Foram pesquisados nomes correspondentes no perfil local, Downloads, OneDrive/documentos, diretórios temporários, área de anexos comum e área pública. A busca final por nome exato incluiu arquivos ocultos e ignorados. O texto da mensagem não permite comprovar bytes, EOL e SHA-256 do arquivo histórico.

Hash esperado informado pela coordenação: `156f7b0c88ac04115bf3b939a838ba4c0ca479555a8f9d1d422fa90ae128d8f2`. **Não foi verificado nem atribuído a outro conteúdo.** O destino `docs/bk-023-pre-analise-tecnica-original.md` não foi inventado. Pendência documental: disponibilizar o arquivo original; conferir hash da origem, copiar bytes e conferir o destino. Seu HEAD BK-022 e seus diagnósticos permanecem históricos, sem substituir esta baseline BK-023.

## 4. Arquivos

Alterado minimamente `backend/tests/widget_browser_server.py`: entrada explícita `--systemic-manifest`, antes do bootstrap legado. Sem a opção, continuam os mesmos settings, proibição de provider, substituição histórica de RAG, fixtures, rotas e portas. Nenhuma asserção ou script de smoke foi alterado.

Criados:

- `backend/tests/systemic_browser_support.py`: WSGI real, três hosts HTTP próprios, CSP efetivo, captura passiva sanitizada e teardown por objetos próprios.
- `backend/tests/test_systemic_browser.py`: S-10 e S-11 separados; reutiliza fixtures, upload/indexação e controles A/B do P1.
- `backend/tests/js/systemic-browser.mjs`: Chrome/CDP, autoattach de iframe fora do processo principal, DOM, reload, Feedback, CSP e offline real.
- `backend/tests/run_systemic_browser_mutations.py`: experimentos em cópias descartáveis e restauração validada.
- Este relatório e os JSON sanitizados de `docs/bk-023-evidence/p3/`.

Diff de `backend/apps`, `backend/config`, requirements e `pyproject.toml`: vazio. Helpers sistêmicos P1/P2 permaneceram inalterados.

## 5. Smokes legados: baseline vermelha

Executados antes de editar o servidor ou implementar S-10/S-11, em PostgreSQL/pgvector recém-criado, próprio e descartável. Foram preservados scripts e asserções originais.

| Script | Antes | Diagnóstico observado |
|---|---|---|
| Widget | PASS, exit 0 | Fluxo legado completo; RAG histórico substituído |
| Feedback | 32 passed, 1 failed, exit 1 | Foco inicial: `BODY`, `hasFocus:false`, ação `positive` ausente no foco do iframe |
| Panel | 55 passed, 4 failed, exit 1 | Separação v5 H/F/T e Feedback; contrato v4; famílias v5; Analytics da instituição B |

Depois das alterações: Widget PASS; Feedback novamente **32 passed / 1 failed** no mesmo foco inicial; Panel novamente **55 passed / 4 failed**, com os mesmos quatro rótulos de falha. Nenhuma nova falha foi introduzida na comparação por script. Tempos de execução antes/depois e rótulos individuais estão em validation.json; a baseline permanece explicitamente vermelha.

As quatro falhas Panel são asserções que retornaram false. Não foram reclassificadas automaticamente como infraestrutura nem corrigidas neste pacote. A falha de foco exige triagem própria; sua presença anterior ao P3 está comprovada.

Condições: portas históricas 8000/8081/8082/8098 verificadas livres por bind exclusivo antes do launch, sem uso de contêiner histórico. Widget e Feedback usam instâncias novas do servidor. Adaptação somente do launcher local: DB_* explícitos, logs privados e encerramento pela rota de cada fixture. Na primeira rodada, o launcher usou por engano a rota de shutdown de Widget no Panel; após terminar o smoke, encerrou somente seu Popen. O DB residual Panel foi removido após preflight e prova de zero conexões; o launcher foi corrigido para `/__panel_shutdown__/`. Nenhum script de teste foi corrigido para ficar verde.

## 6. Modo opt-in e reprodução

Recursos novos conforme [runbook P1](bk-023-p1-runbook.txt): imagens já disponíveis `pgvector/pgvector:pg18` e `redis:7.4.11`, tmpfs, portas publicadas exclusivamente em loopback, nomes/labels de owner, IDs Docker imutáveis, system_identifier PostgreSQL, Redis run_id e sentinela NX em DB2. Broker em DB0, cache em DB1. MEDIA_ROOT temporário próprio. Não se usou WSL ou infraestrutura BK-012/BK-022.

Com o manifesto local já identificado e `PYTHONPATH=backend`:

```powershell
python backend/tests/widget_browser_server.py --systemic-manifest <manifesto-local>
python -m tests.run_systemic_browser_mutations --manifest <manifesto-local>
```

Também é possível selecionar cada cenário pelo runner existente:

```powershell
python -m tests.run_systemic --manifest <manifesto-local> backend/tests/test_systemic_browser.py::test_S10_widget_real_rag
python -m tests.run_systemic --manifest <manifesto-local> backend/tests/test_systemic_browser.py::test_S11_cross_site_csp_offline
```

Os smokes históricos continuam com seus comandos originais, sobre DB_* do serviço descartável: servidor Widget + `node backend/tests/js/widget-browser-smoke.mjs`, outra fixture nova + `feedback-browser-smoke.mjs`, servidor Panel + `panel-browser-smoke.mjs`. Encerrar cada servidor pela sua rota de fixture antes do próximo. Nenhum desses resultados antigos é evidência de RAG real.

## 7. S-10: pipeline real até o DOM

Reutilizados `competitive_world`, `upload`, `indexed`, `Worker` e o bootstrap P1. A, A2 e B recebem documentos sintéticos via APIs reais de criação/upload. Um worker Celery solo em subprocesso consome Redis, processa e indexa. O teste confere texto processado, posições, dimensão 1536, representação float32 do vetor determinístico, instituição e eventos terminais do worker. Não existe inserção direta de Chunk neste cenário.

A consulta vetorial sem escopo precisa trazer B no topo e score B/A2 maior ou igual a A. Com TOP_K=1, a consulta autorizada do Widget A seleciona A. A publicação/allowlist é feita por PATCH da API institucional existente. Chrome carrega loader → iframe e a primeira pergunta cria a sessão via HTTP real.

O DOM precisa conter o marcador A e nenhum marcador A2/B. O teste exige uma chamada SDK de geração por turno concluído, evidência A no input e ausência A2/B em todos esses inputs. A Message obtida pelo UUID realmente exibido precisa ter o mesmo conteúdo e nomes de fontes. Os chunk_ids persistidos precisam ser exatamente os selecionados pelo wrapper passivo e pertencer aos chunks indexados de A. Conversation/WidgetSession/Assistant/Institution são correlacionados; não existe User na conversa anônima.

## 8. Reload e Feedback

O harness aguarda um **novo execution context do iframe** depois de `Page.reload`; a resposta CDP de agendamento de reload não é tratada como documento pronto. No Chrome observado, localStorage cross-site esteve disponível e o histórico de duas mensagens foi restaurado com os mesmos UUIDs, sem nova sessão, geração ou Message.

Depois do reload, o painel é aberto e o botão de Feedback real é acionado. PUT deve terminar com o estado visual positivo. O banco precisa conter Feedback positivo associado à Message gerada, com instituição A. O ramo de memória sem persistência segue o contrato: Feedback antes do reload, novo draft depois e contagens inalteradas. Esse ramo é uma acomodação explícita do contrato; não foi observado como resultado deste Chrome e não constitui browser matrix.

## 9. Controles de isolamento e contexto

Antes da indexação, a mesma pergunta no Widget retorna insufficient_context, sem fontes ou geração SDK. Depois da indexação, B e A2 competem realmente, mas não aparecem na recuperação, input, resposta ou fontes de A.

Após a resposta real: token A em rota Widget B → 404; sessão B tentando Feedback da Message A → 404; outra sessão A tentando Feedback da sessão original → 404. Contagens de Message/Feedback e chamadas SDK permanecem iguais; o Feedback original continua positivo. Não foi duplicada a matriz completa de `test_widget.py`.

## 10. S-11: cross-site, CSP e rede

As origens são lidas dentro dos dois documentos no Chrome: host `http://127.0.0.1:<porta>` e iframe `http://localhost:<porta>`. Além dos hostnames distintos, exige-se `Sec-Fetch-Site: cross-site` do loader observado por CDP. Portas são alocadas por bind em 0 e permanecem reservadas pelos próprios servidores.

Caso permitido: CSP efetivo do host permite `script-src` e `frame-src` Clarus; a API grava allowlist permitindo o host. Widget real aceita pergunta, postMessage redimensiona o iframe e CSS agressivo do host não oculta seu launcher. O host recebe SecurityError ao tentar ler localStorage do iframe; seu próprio storage e DOM não contêm credenciais. Não há cookie de sessão no iframe observado.

Caso CSP do host: host responde 200, loader tem evento Network.loadingFailed com blockedReason `csp` e log de `script-src`; nenhum iframe é criado. Caso frame-ancestors: outro host permite loader/frame, Clarus responde com política que exclui essa origem; Chrome registra violação `frame-ancestors` e não inicializa o documento do Widget. A ausência de iframe por timeout/porta fechada não satisfaz nenhuma dessas provas. Políticas de framing não substituem autenticação; os controles HTTP de token são separados.

Offline: CDP aplica `Network.emulateNetworkConditions` aos targets ativos, incluindo OOPIF. Um POST real tentado precisa produzir `net::ERR_INTERNET_DISCONNECTED`, antes de aceitar o estado visual como evidência. O draft é preservado, o pending removido e não surge resposta artificial. Contagens de banco e SDK não mudam. Depois de restaurar a rede, um refresh explícito conclui GET de histórico; não há POST automático durante essa recuperação. Um reenvio deliberado conclui mais um par USER/ASSISTANT, totalizando dois POSTs recebidos pelo WSGI e quatro Messages na conversa.

O experimento comprova a requisição impedida antes de processamento observado. Não representa perda de resposta depois de commit e não permite inferir idempotência universal de turnos. O smoke legado mantém seu controle artificial de resposta perdida, identificado como tal.

## 11. Ausência de mocks indevidos

O único fake do fluxo novo é `openai.OpenAI`, instalado pelo bootstrap aprovado antes de Django/Celery, nos processos relevantes. Chave sintética obrigatória e guarda de egress antes da importação de domínio. Embeddings e geração atravessam os serviços reais até essa classe. Nenhuma substituição de answer_question, generate_text ou embed_texts no caminho novo. Os wrappers search_chunks/_select_context do P1 apenas delegam e capturam o resultado real.

A implementação legada de answer_question substituído permanece exclusivamente no caminho legado. Código de erro artificial existe somente como texto de mutação aplicado em cópia descartável, nunca como evidência positiva de offline.

## 12. Sensibilidade

Os resultados individualizados, hashes de origem/mutante, asserções e exits de restauração ficam em [mutations.json](bk-023-evidence/p3/mutations.json). Cada experimento copia backend/configuração de testes para diretório próprio ignorado, altera somente a cópia, exige exit 1 com a asserção específica e sem erro de setup, restaura bytes e exige exit 0. O worktree legítimo não recebe o mutante.

Controles: bypass da geração com DOM plausível; resposta fixa; fontes de chunks B; Feedback redirecionado para outra Message; retirada da CSP negativa do host; falha CDP trocada por erro JavaScript após resposta. O último exige ausência de evento real de rede e não usa a aparência visual do erro como substituto.

## 13. Regressões e checks

Seletores, contagens, duração, exits e hashes de logs estão em [validation.json](bk-023-evidence/p3/validation.json). A execução é serial sobre os serviços próprios. São incluídos os 224 testes JS existentes, `test_widget.py`, throttling/abuso de Widget, retrieval/indexação/fontes, seleção focal P1, controles D-12, Ruff, sintaxe Node e diff check. Não foi executada suíte global, CI comportamental ou P4.

| Seleção efetivamente executada | Resultado |
|---|---|
| S-10 + S-11, rodada final conjunta | 2 passed, 36,11 s |
| Widget, throttling, security_abuse, rag, indexing, conversation_sources (settings nativos/eager) | 252 passed, 109,23 s |
| P1 S-01, S-03 Widget e seleção de fontes | 3 passed, 20,67 s |
| JS existentes, todos os `*.test.mjs` | 224 passed, zero skipped |
| Preflight/provider/bootstrap/identidade Linux existentes | 23 unittest, OK |
| Mutações P3 | 6/6 detectadas; 6 restaurações exit 0 |
| Ruff check/format, Node syntax, Django check, fontes BK-023, diff check | exit 0 |

Os totais são por seleção, sem soma como casos únicos. Há repetições intencionais nos controles/restaurações. Nenhum teste foi pulado silenciosamente. O perfil nativo/eager é regressão histórica, sem alegação de broker real; P1/P3 usam o perfil sistêmico com worker real.

## 14. Resultados vermelhos e desenvolvimento do harness

As falhas legadas da seção 5 antecedem as alterações. Logs de desenvolvimento registram timeouts iniciais de disponibilidade CDP e leituras de contexto descartado/DOM antigo no reload. O harness passou a aguardar contexto novo e tratar somente destruição de contexto/sessão CDP como transiente, preservando deadlines e erros reais. Uma restauração de mutação ficou vermelha durante esse ajuste; seu log foi preservado, a corrida corrigida e os controles repetidos. Não houve correção de produto, supressão de asserção ou skip para produzir verde.

O launcher local encontrou erro de decodificação UTF-8 ao ler o log Windows após os 252 testes aprovados. O log bruto CP1252 foi preservado; o parser local foi corrigido e os comandos seguintes usam encoding explícito. Esse erro do coletor não foi apresentado como falha dos testes nem justificou repeti-los sem necessidade.

## 15. Evidências e privacidade

Publicados somente JSON sanitizados: ambiente, origens, políticas, métodos/status, UUIDs sintéticos de correlação, IDs de chunks, resultado DOM sintético, flags de verificação SDK e eventos CSP/network pertinentes. Credenciais, tokens, perfis e caminhos pessoais não são publicados. As comparações de token ocorrem dentro do iframe e retornam apenas booleanos.

Manifestos, logs brutos, dados SDK de corpus sintético e capturas de desenvolvimento permanecem em diretórios locais ignorados ou na raiz temporária própria, para auditoria local. Não foram inspecionados histórico, storage ou perfis Chrome alheios. A navegação dos cenários novos usa somente os quatro origins loopback autorizados, com interceptação CDP fail-closed de requests e resolução restrita; o browser desativa extensões e atividade de background. Não foi feita captura externa de pacotes nem certificação de ausência de todo tráfego interno do binário Chrome.

## 16. Cleanup e proteção das worktrees

Chrome usa perfil novo e porta CDP dinâmica. Antes de encerrá-lo são conferidos seu Popen/PID vivo, DevToolsActivePort e command line contendo o perfil exato; a exclusão do perfil exige raiz temporária e prefixo próprios. WSGI/hosts são encerrados apenas por seus objetos, com join finito. Worker é encerrado antes do teardown/flush, usando o mecanismo P1. Broker precisa chegar a zero unacked e sem filas próprias residuais; mídia é limpa pelo runner guardado.

O descarte de serviços exige novo preflight e validação de ID/label/imagem/portas/tmpfs imediatamente antes da remoção do ID próprio. Evidências finais de cleanup e inventário de serviços/worktrees estão em validation.json. Os nove contêineres históricos e todos os registros de outras worktrees foram preservados.

## 17. Findings e limites

- Baseline de navegador vermelha, com falhas reproduzíveis de Feedback/Panel anteriores ao P3; causas de produto versus ambiente não decididas nesta implementação.
- Somente Chrome/Windows/headless e HTTP loopback; sem TLS, proxy, hosting público, outros browsers ou provider real.
- Política de storage descrita pelo resultado observado e contrato de fallback; não generalizada para versões ou configurações diferentes.
- Offline antes do processamento observado; entrega ambígua pós-commit continua fora dessa prova.
- Original histórico indisponível; nenhuma reconstrução.
- O relatório não redefine D-13/D-14 nem concede aprovação independente ou autorização produtiva.

## 18. Conclusão T02/T04

S-10 e S-11 são identificáveis e exercitam as fronteiras reais exigidas. O resultado consolidado e a comparação antes/depois estão em validation.json. O status de entrega final consta ao fim deste relatório, após os resultados e cleanup efetivamente observados.

| Critério | Resultado observado |
|---|---|
| G-P3-01/02 | Baseline anterior registrada; modo opt-in e caminho legado preservados |
| G-P3-03/04/05 | S-10 aprovado na execução: RAG, fontes, reload, Feedback e isolamento |
| G-P3-06/07/08 | S-11 aprovado na execução: cross-site, CSPs independentes, offline/recuperação |
| G-P3-09 | Mesmos resultados legados antes/depois; zero falhas novas |
| G-P3-10 | Zero workers/Chrome/servidores candidatos; zero unacked/filas, DBs de teste e mídia; serviços próprios removidos |
| G-P3-11 | Seis mutações detectadas por asserções específicas e seis restaurações verdes |
| G-P3-12 | HEAD/branch e ancestralidade preservados; staging vazio; nenhum commit |
| G-P3-13 | Indisponibilidade documental declarada; nenhum original simulado |

## 19. Pendências da coordenação

Disponibilizar o original histórico com o SHA-256 informado; encaminhar as falhas legadas para triagem independente; manter T10/T11 e D-10/D-11/D-13/D-14 para o pacote e decisões apropriados. Nenhuma dessas pendências foi resolvida por implementação silenciosa de Analytics ou alteração de contratos.

## 20. Revisão independente

Revisar o diff de testes e a entrada opt-in; repetir S-10/S-11 e os smokes sobre novos recursos próprios; conferir sensibilidade, privacidade, cleanup e preservação do histórico. Claude Code permanece responsável pelo veredito técnico e pela organização posterior dos commits locais. Nenhum commit foi criado por esta execução.

**BK-023 P3 IMPLEMENTATION COMPLETE — READY FOR INDEPENDENT REVIEW**

Entrega de implementação com baseline legada vermelha documentada e pendência documental separada. Não constitui aprovação técnica independente nem encerramento do BK-023.
