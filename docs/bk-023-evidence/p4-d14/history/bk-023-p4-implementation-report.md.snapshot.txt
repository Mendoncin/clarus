# BK-023 P4 — implementação, evidências e checkpoint

Data: 02/12/2026. **BK-023 P4 IMPLEMENTATION COMPLETE — D-14 DECISION PENDING**.

Este relatório descreve implementação e execuções do Codex. P4 não recebeu aceite técnico independente. R4 permanece vermelho; R5 foi bloqueado pelo preflight. Nenhuma falha legada foi dispensada e nenhum encerramento do BK-023 foi declarado. A coordenação deve deliberar D-14 e organizar a revisão final com Claude Code.

## 1. Escopo e decisões

Implementados T10/T11, S-14/S-15, perfis R1–R5, integração CI R1–R3 e evidência D-13. S-50 consolida as receitas existentes com critérios de detecção efetivos; S-51 exercita recusa segura; S-52 compara execuções completas e a ordem realmente invertida.

Aplicadas D-10 (F08 existente, gates padrão fechados), D-11 (Ubuntu/serviços descartáveis, R4 local) e D-13 (JUnit/JSON/hashes). Preservadas as decisões anteriores aplicáveis, incluindo D-12, D-15 e D-16–D-19. D-14 continua pendente. Os vereditos P1/P2/P3 `APPROVED WITH DOCUMENTED LIMITATIONS` são os informados pela coordenação; não foram reemitidos pelo Codex.

Não houve alteração funcional de produção, migrations, settings produtivos, mecanismo de publicação, gates, políticas de retry/ack, outbox, autenticação ou RBAC.

## 2. Git baseline

Antes das edições: worktree `clarus-bk023`, branch `feat/bk-023-systemic-tests`, HEAD `e6a0d5d0627d576fb1036f5071ec79b73a79cda1`; staging vazio e árvore rastreada limpa. O único untracked era `BK-023-pre-analise-tecnica-completa.md`, preservado na raiz.

Ancestralidade dos onze commits confirmada, todos exit 0: `8b3fc67`, `4e6ca76`, `bb6902e`, `12a6e3e`, `aafb919`, `1558d70`, `ad149c1`, `27257be`, `74c472c`, `49ae6fd`, `e6a0d5d`. Inventariados 749 arquivos ignorados e hashes dos 1.130 arquivos rastreados, além dos estados dos worktrees protegidos. [Baseline](bk-023-evidence/p4/git-baseline.json); [hashes iniciais](bk-023-evidence/p4/baseline-sha256.json).

O original arquivado foi lido integralmente e manteve SHA-256 `156f7b0c88ac04115bf3b939a838ba4c0ca479555a8f9d1d422fa90ae128d8f2`. Não foi regravado, normalizado ou corrigido. Relatórios históricos P1/P2/P3, remediações, runbook P1, jobs, contratos e testes reais Feedback/v5/F08 foram consultados. A pré-análise orientou o reuso, subordinada às decisões posteriores e às implementações efetivas.

## 3. Inventário de arquivos

| Arquivo/grupo | Alteração e propósito |
|---|---|
| `backend/tests/test_systemic_feedback_analytics.py` | S-14/S-15, Message real, isolamento e estado persistido |
| `run_systemic.py` / `systemic_profiles.py` | Extensão do runner existente; seleção nomeada, fases, ordem, preflight e cleanup |
| `systemic_evidence.py` | Plugin pytest de resultados reais, JUnit externos, resumo, sanitização e hashes |
| `systemic_ci.py` | Identidade de serviços exclusivos do job; mantém preflight local e Linux separados |
| `systemic_support.py` / `systemic_settings.py` | PG-only, dispatch CI, registro de PIDs e recusa de usar configuração sistêmica sem Redis comprovado |
| `systemic_provider.py` | Autoriza somente PG no perfil PG-only; serializa os registros JSONL concorrentes do fake |
| `systemic_fixtures.py` / `test_systemic_regressions.py` | Registro auditável dos PIDs lançados; sem mudança nas asserções de domínio |
| `systemic_history_bootstrap.py` / `test_systemic_historical_integration.py` | Executa corpos históricos com guardas antes do bootstrap, sem duplicá-los |
| `systemic_legacy_browser.py` | Launcher guardado dos servidores originais; restaura a chave sintética de preflight após o import legado, cujo main continua proibindo SDK |
| `test_systemic_broker.py` / `test_systemic_retry.py` | Asserções estruturadas de eventos S-20/S-21/S-44 e diagnóstico específico |
| Runners de mutação existentes | Resultado de asserção efetiva, destino P4 separado, restauração exata e proteção do worktree |
| `js/systemic-browser.mjs` / `test_systemic_browser.py` | Registra exceção/check realmente levantado; elimina reutilização de resultado antigo. Nenhuma asserção positiva removida |
| `test_systemic_profiles.py` | Controles S-51, falso marcador e concorrência do trace |
| `.github/workflows/bk023-systemic.yml` | Novo workflow autorizado R1–R3 |
| Documentação/evidence P4 | Runbook, triagem, checkpoint, este relatório e artefatos sanitizados |

Todos os caminhos de código da tabela, exceto workflow, são relativos a `backend/tests/`. O inventário exato está em [git-final.json](bk-023-evidence/p4/git-final.json). `pyproject.toml`, domínio, configurações produtivas e os três smokes históricos permaneceram intactos. Não foi necessário adicionar `critical`: seletores explícitos evitam copiar ou retaggear testes existentes.

## 4. S-14 e S-15

S-14 reutiliza `competitive_world`, upload/indexação do P1, worker Celery real, PostgreSQL/pgvector, sessões Widget autorizadas e `ask`, que confere retrieval, input SDK e fontes persistidas. A/B/A2 têm documentos e marcadores distinguíveis; B vence a consulta sem escopo. A Message avaliada é a resposta efetivamente gerada pelo sistema, com fontes do documento indexado de A.

PUT inicial retorna 201; repetições retornam 200, preservam PK/created_at e uma única linha. Message/content/sources permanecem iguais, sem novas chamadas de provider. Admin A lista/lê o Feedback; B lista zero e recebe 404 no detalhe. A prova é de Feedback exato, não autorização de indicadores protegidos.

S-15 usa Messages reais USER/ASSISTANT de A e B, UUID inexistente, outra sessão A, B→A, A→B e token A em rota B. Após **cada** tentativa: 404, snapshots integrais de Messages, Conversations, Feedback, Institution, derivados KnowledgeGap e accounting inalterados; contador SDK inalterado; nenhum ID/conteúdo estrangeiro no erro. Não há mock de ownership.

A implementação inicial do teste exigiu equivocadamente o mesmo corpo em toda rota. O contrato distingue a rota Widget estrangeira (`widget_unavailable`) dos alvos ocultos dentro de uma rota autorizada (`Not found.`). O teste foi corrigido para essa distinção pública, preservando o 404 e a ausência de exposição; produção não mudou. A primeira rodada T10 1 passed/1 failed permanece em logs privados. As execuções posteriores estão nos perfis R3 e na paridade CI: ambos os cenários passaram.

## 5. F08 e gates padrão

S-14 chama as verificações existentes de gates padrão antes/depois e compara estado persistido: zero `AnalyticsCohortRelease`, `AnalyticsCohortSnapshot`, release contábil v4 e publicação mensal; nenhuma reserva/cobrança aparece após turno, Feedback e leituras. Não habilita perfil de laboratório, captura temática ou publicação.

v5 retorna H/intensidade/F/T em `withheld_by_policy`, sem números nesses objetos; temas vazios e no-store. O Feedback recém-recebido é visível na API exata. A consulta Analytics padrão cobre mês UTC fechado anterior: seu total zero é legítimo, com taxas `null`, enquanto indicadores suprimidos permanecem estados sem valores. Não há relógio substituído ou deslocamento artificial de timestamp em T10.

F08 é reutilizada integralmente em R2, em processo/settings históricos próprios. Suas 18 instâncias passaram, incluindo as duas variantes E2E-1, recusa de escrita v4, leitura histórica, T fechado e gates padrão. As fixtures F08 habilitam somente seu laboratório e usam a autoridade de teste existente. Isso não prova autorização institucional de publicação produtiva e não instala o harness v4 como contrato v5.

## 6. Seleções R1–R5

[Seleções inspecionáveis](bk-023-evidence/p4/selections.json); [runbook](bk-023-p4-runbook.md). Cada execução registra também os nodeids efetivamente coletados.

| Perfil | Resultado final desta rodada | Exit |
|---|---|---|
| R1 | 58 pytest + 224 JavaScript aprovados; verificador de fontes corrente aprovado como comando externo; zero failed/errors/skipped/deselected | 0 |
| R2 | 209 passed, zero failed/errors/skipped/deselected; somente PostgreSQL/pgvector | 0 |
| R3 | 47 passed em cada execução aceita: 43 sistêmicos + 4 integrações históricas; zero skips | 0 |
| R4 | Widget PASS agregado; Feedback 32 passed/1 failed; Panel 55 passed/4 failed; S-10/S-11 2 passed | 1 |
| R5 | 5.198 coletados, 5.142 selecionados e **não executados**, 56 deselected; erro de preflight do perfil, sem falha de produto executada | 3 |

R1 requer Git/Python/Node e nenhum serviço. Não carrega conftest/plugin Django. R2 usa settings históricos memory/eager, testa provider/auth, LIMIT/isolamento SQL, locks, fencing/swap, fontes/snapshot, Feedback/v5/F08; sua guarda de rede sequer autoriza Redis. R3 é serial e inclui os corpos originais das quatro integrações identificadas na pré-análise, por seleção direta/adaptadores mínimos. Não depende de variável ausente para silenciosamente omiti-los: URLs são derivadas do manifesto comprovado e validadas.

S-02 continua eager explícito. As regressões históricas mantêm seus mecanismos próprios; isso não substitui a fase sistêmica com workers reais. S-16/S-17/S-18 conservam as chamadas diretas/barreiras de serviços aprovadas no P2. S-43A/B prefork são evidências históricas da remediação P2, não execuções novas deste R3. R4 continua Chrome/CDP real local, sem jsdom.

Contagens são por executor/seleção, com sobreposição. O comando externo de R1 é identificado separadamente: não é mais um teste backend. Não somar repetições como casos únicos.

## 7. Workflow e limites da CI

Novo workflow: push → R1; pull_request → R1/R2/R3. Ubuntu 24.04, Python 3.13, Node **24.14.0** fixado à versão local observada; requisitos existentes e versões aprovadas Kombu 5.6.2/redis-py 6.4.0. Serviços pgvector/Redis fixados por digest, tmpfs, loopback, labels por run/attempt/job e ciclo de vida descartável do job. Permissão `contents: read`. Não há R4/R5 automatizados, serviço compartilhado, limpeza ampla ou preflight desativado.

O perfil CI comprova IDs, imagem, ownership do job atual, rede privada com membros exatos, tmpfs e portas antes de conectar. Depois estabelece identidades PostgreSQL/Redis e sentinela. O provider fake/egress guard continua obrigatório. A paridade local usou redes/serviços novos e contexto de job explicitamente simulado: R2 focal passou; S-14/S-15 passaram em R3; serviços/ redes próprios foram removidos. Não é um atestado contra operador malicioso ou uma execução da plataforma.

[Validação CI](bk-023-evidence/p4/ci-validation.json) e [paridade](bk-023-evidence/p4/ci-parity/parity.json). YAML/estrutura, seletores, comandos, dependências e provas reais de serviços foram verificados. **GitHub Actions não foi executado: push foi proibido.** Ubuntu remoto e setup das actions permanecem não verificados.

Finding CI-H01: o workflow histórico foi preservado byte a byte. Seu comando sem `--current bk023` continua rejeitando a evolução D-16/D-17 aprovada, com `BK-022 protected blob changed: backend/config/observability/celery_signals.py`. A nova R1 usa o sucessor autorizado e verifica os produtores históricos independentemente. Proposta separada: adequar somente a invocação histórica ao modo corrente, mantendo workflow/verificadores/pins. Não foi substituído ou repinado para fabricar verde; a coordenação deve deliberar esse ajuste. Não se afirma CI global verde.

## 8. JUnit XML e JSON

Os perfis estendem o runner existente; não existe segundo framework. Pytest e Node produzem seus XML reais. Comandos e smokes externos recebem JUnit fiel aos resultados observados, incluindo a interrupção do Feedback. Não se inventam verificações posteriores nem se transforma exit 1 em sucesso.

Os resumos contêm perfil/run/HEAD, hashes da árvore sem commit, ambiente, serviços/identidades efetivamente usados, seleção/ordem, passed/failed/errors/skipped/deselected/not_run, exit, duração observada, preflight, cleanup e caminhos/hashes relativos. Resultado por nodeid inclui fases e exceção efetivamente levantada. O exit pytest é preservado separadamente do exit do launcher quando necessário.

XML/logs originais ficam privados; os perfis publicam cópias sanitizadas e parseáveis. Um rascunho inicial do sanitizador usava `<private>` em atributos XML; foi corrigido para `[private]`, preservando status/resultados e recalculando hashes. Todos os XML entregues foram parseados. Resumos incrementais redundantes de R1 foram preservados em local-only e consolidados com hashes, sem apagar a história.

`summary.json` não inclui seu próprio hash. [sha256.json](bk-023-evidence/p4/sha256.json) é índice externo, excluindo a si próprio; artefatos de cada perfil também têm seus hashes no respectivo resumo. Nenhum ciclo de hashing foi criado.

## 9. S-50 — sensibilidade

[Matriz consolidada](bk-023-evidence/p4/s50.json): **13 mutações distintas detectadas e 13 restaurações verdes**, com JUnit individual, hashes original/mutante/restaurado e confirmação do worktree preservado. Houve repetição adicional da mutação de rede para comprovar também o hash do segundo arquivo; não é uma décima quarta mutação distinta.

Reexecutadas as quatro receitas P1: remoção conjunta de escopo instituição/assistente; remoção isolada de assistente; instituição errada no chunk; fontes de candidatos não selecionados. Não se contou como sensibilidade uma remoção redundante/equivalente de filtro isolado. As oito mutações P2 anteriores são evidência histórica reutilizada, sem alegação de nova execução.

Três mutações de observabilidade suprimem/trocam o evento de publicação recusada em S-20, S-21 e S-44. Os controles fracos indicados como F-R2/F-R3 foram auditados: S-21 deixou de aceitar substrings e passa a exigir JSON final válido, evento único, instituição/documento/generation/task/outcome e correlação com HTTP 201. S-44 exige sua falha terminal específica; S-20 confere o contrato estruturado. Isso não reemite encerramento independente desses findings.

As seis receitas P3 foram reutilizadas. F-02 foi enfrentado diretamente: detecção Python exige `AssertionError` realmente levantado na fase call, zero erro de setup e o marcador da exceção, não texto no source/log. O controle imprime `MARKER_IN_SOURCE`, mas falha com `DIFFERENT_ASSERTION`; o detector rejeita o primeiro e aceita o segundo. Para navegador, a exceção/check levantado é registrado no resultado do Chrome; CSP/rede exigem o check efetivamente exercitado até o deadline, além do `AssertionError` call real do pytest que recusa o exit Node. As 13 entradas tiveram essa asserção real confirmada nos relatórios, inclusive os dois checks com deadline. Timeout genérico, marcador impresso e erro de fixture não satisfazem o critério.

Não há afirmação de 100% de cobertura geral de defeitos: a conclusão é restrita à matriz executada. Fontes produtivas foram alteradas somente em cópias descartáveis, nunca no worktree legítimo.

## 10. S-51 — preflight fail-closed

R1 reutiliza os controles Windows/solo, bootstrap/provider e Linux/prefork aprovados, além dos novos controles. Há recusa antes do callback destrutivo para PG sem listener, Redis indisponível/identidade/sentinela inválidas, banco/contêiner sem propriedade ou com mounts persistentes, broker/cache confundidos, manifesto inválido, PID Linux estrangeiro/reutilizado, egresso não autorizado e fake ausente. Nenhuma proteção foi testada limpando recurso compartilhado.

Chrome ausente e manifesto JSON truncado foram exercitados também pela entrada real de perfis: exit 3, erro JUnit/JSON explícito, serviços vazios e cleanup não tentado. Variáveis obrigatórias de integração ausentes/cruzadas são rejeitadas; R3 instala explicitamente as URLs derivadas do manifesto, impedindo a omissão histórica. Os testes de identidade de CI recusam ID/label/rede/porta/mount alheios. Casos que simulam respostas de infraestrutura são identificados como controles do harness; não substituem as identidades reais verificadas nas execuções.

PostgreSQL e Redis também foram pausados, cada um separadamente e somente na dupla auxiliar comprovadamente própria: o Docker Desktop deixou de anunciar as portas runtime, e o preflight recusou antes de conexão/testes/cleanup. O unpause reversível conferiu o ID e as configurações próprias, incluindo bindings loopback em HostConfig; depois o preflight normal confirmou as mesmas identidades. Não houve limpeza compartilhada ou relaxamento do preflight produtivo. [Prova](bk-023-evidence/p4/s51-real-services.json).

A primeira R2 foi recusada pela própria guarda de rede ao revelar consulta residual a Redis no caminho PG-only. A consulta foi retirada desse perfil, mantendo Redis obrigatório em R3. Não foi relaxado o egress guard.

## 11. S-52 — repetibilidade e inversão

| Execução aceita | Passed | Failed/errors/skips/deselected | Exit | Duração observada |
|---|---:|---|---:|---:|
| r3-fixed-01 | 47 | 0 / 0 / 0 / 0 | 0 | 355.86 s |
| r3-fixed-02 | 47 | 0 / 0 / 0 / 0 | 0 | 335.46 s |
| r3-fixed-reverse | 47 | 0 / 0 / 0 / 0 | 0 | 326.88 s |

Resultado: mesmas invariantes de aceite, fonte final idêntica, identidades preservadas, zero workers vivos/unacked/filas/cache/bancos de teste e mídia residual. A comparação programática confirmou a inversão exata dos 47 nodeids efetivamente executados.

As três rodadas aceitas usam processos pytest novos, mesmos serviços/identidades durante a série e a mesma fonte. A inversão troca a ordem das fases e a lista real de itens depois dos hooks de coleta. O controle compara os nodeids de call com a seleção registrada e exige a reversão exata da lista completa, não a ordem de linhas de relatório. Não compara literalmente UUIDs, timestamps ou durações.

História vermelha preservada: R3 de desenvolvimento teve 47 testes aprovados, mas exit 3 por um binding pidbox do worker histórico de correlação. Após preflight/PIDs encerrados, removeu-se somente o membro exato no broker próprio. O launcher passou a desativar o controle remoto não exercitado pelo contrato, como os workers sistêmicos já faziam.

A primeira série S-52 foi interrompida na segunda rodada: primeira 47 passed; segunda 36 passed/7 failed, zero errors/skips e cleanup aprovado. Não se iniciou sua inversão e não houve retry automático. O trace `provider-18880.jsonl` continha fragmento sobreposto após S-04; todas as sete falhas eram JSONDecodeError no leitor estrito de traces anteriores, não asserções de produto.

Diagnóstico e bytes foram preservados. Um controle com a função histórica e escrita parcial retardada reproduziu JSON inválido. A correção serializa o registro completo sob lock por processo; cada PID já tem arquivo próprio. Não ignora JSON inválido, não altera SDK/resposta, ownership, vetores ou serviços de domínio. O novo controle determinístico observa a segunda thread atingir o lock e permanecer sem escrever até a primeira fechar o registro. S-04 seguido de S-14 passou. A dupla interrompida foi descartada com identidade revalidada; a série aceita começou em recursos novos, após essa correção concreta.

[Diagnóstico](bk-023-evidence/p4/s52-failure-diagnosis.json), [controle](bk-023-evidence/p4/trace-writer-control.json), [série interrompida](bk-023-evidence/p4/s52-interrupted.json) e [comparação final](bk-023-evidence/p4/s52.json). Os controles de prontidão Windows também passaram: 4 passed, zero skips; o protocolo aprovado de leitura/escrita atômica não foi modificado.

## 12. Triagem das cinco falhas legadas

A [matriz detalhada](bk-023-p4-legacy-triage.md) registra finding, contrato esperado, observação, causa, impacto e proposta. Os cinco findings foram classificados como **defeito de harness**: foco/ativação do iframe e quatro expectativas numéricas de fixtures incompatíveis com o mês público. Não foram classificados como defeito produtivo, nem como mera obsolescência v4/v5.

Focus: Chrome retorna BODY/hasFocus false ao foco programático inicial sem ativar o iframe. Em cópia diagnóstica, focar o iframe no host permitiu 27 verificações adicionais aprovadas; o matcher CSP depois confundiu Permissions Policy com CSP. Essa cópia teve 59 passed/1 failed e não substitui o smoke original. A lacuna de teclado anterior é real, mesmo com S-10 aprovado.

Panel: em 02/12/2026 a fixture grava Feedback em novembro, enquanto o default elegível (fechamento + sete dias) é outubro. Os contratos v4/v5 e estados retidos estão corretos; o total esperado 3/1 pertence a outro mês. Consultas explícitas confirmaram A=3 em v4/v5 e B=1 positiva em v5. A expectativa de 66,67% no card é inconsistente com a consulta padrão de outubro. Não se corrigiu nenhum indicador/gate nem se alterou a expectativa original.

Propostas separadas: interação CDP real e pré-condição de foco; distinção explícita de CSP/Permissions Policy; associação determinística mês/fixture. Qualquer alteração material nos smokes aguarda coordenação. Ser anterior ao P4 não concede aprovação.

## 13. R4/R5 e vermelhos

R4 bruto: 90 checks aprovados/5 falhos, zero errors/skips/deselected, exit 1, aproximadamente 80.61 s. Esse total inclui um cenário Widget agregado, 33 verificações Feedback, 59 Panel e dois testes sistêmicos; não é uma contagem uniforme de testes backend. As cinco falhas foram reproduzidas antes e na seleção final; S-10/S-11 passaram. Nenhum skip/xfail/quarantine foi criado.

R5 padrão: 5.198 coletados antes da seleção; 5.142 selecionados não executados e 56 deselected por `not integration`. O erro 1 é do preflight do perfil, não uma falha de corpo de teste. Uma coleta anterior sem marker inventariou 5.197 itens antes da adição do controle de trace; também não executou testes. Os dois registros são distintos, sem inventar passada global.

C01 exige prefixo `test_clarus_f07` e chama literalmente `clarus-bk012-postgres`. O alvo histórico está parado, sem labels owner/disposable BK-023, e foi apenas inspecionado. Não foi iniciado/renomeado/usado/limpo. O preflight recusou a execução integral. Não se omitiu C01 para obter verde e não se adaptaram tests/settings/recursos compartilhados.

Baseline global verificável é **histórica**: 5039 passed/1 failed/66 skipped/4 deselected, com C01 vermelho, conforme pré-análise/BK-022. Sem execução global atual, não é possível afirmar ausência de novas regressões globais nem comparar os 66 skips com skips atuais. Skips observados nos perfis executados foram zero; os 56 deselected atuais não são skips. Smokes MJS não são cinco nodeids da suíte pytest global padrão. [Bloqueio ambiental](bk-023-evidence/p4/r5-environment-block.json); [R5](bk-023-evidence/p4/r5-default/summary.json).

## 14. Regressões e contratos históricos

R2 reutilizou os nodeids reais da pré-análise e módulos pertinentes, sem duplicá-los. R3 preservou as quatro integrações históricas, fronteiras SDK, SQL/escopo antes do LIMIT, fencing/atomicidade, retry/ack, D-16, D-17 e recuperação existente. R1 preservou verificadores BK-020/021/022 e o sucessor BK-023; R4 preservou os smokes e contratos Widget/CSP.

Nenhum inventário histórico foi repinado. Os arquivos P4 são testes/helpers/workflow e não alteram a closure produtiva de captura; o inventário corrente BK-023/1 continua válido, com hashes anteriores intactos. Não foi necessário inventar uma versão que admitisse código produtivo novo. Linux/prefork e os resultados P1/P2/P3 anteriores são distinguidos de reprodução nesta rodada.

## 15. Privacidade e limpeza ambiental

Só corpus/atores/sessões sintéticos foram usados. Manifestos, credenciais descartáveis, tokens, traces SDK, perfis Chrome e logs operacionais ficaram privados/ignorados. Evidências publicáveis não contêm senhas, tokens reais, dumps, corpus institucional, logs operacionais brutos ou caminhos pessoais. SHA de original sensível não publica seu conteúdo.

Workers são encerrados pelos processos próprios; inventário independente cruza PIDs registrados e módulos conhecidos. Nenhum PID externo é morto. Banco/media só são limpos após preflight e ausência de worker próprio vivo. Redis DB0/DB1/DB2 permanecem separados. As identidades são verificadas antes/depois; cleanup dos perfis exige zero reservas/chaves/filas próprias, DB de teste ausente e mídia vazia. Serviços são retidos entre as rodadas S-52 e descartados pelo caller ao final.

Cleanup final aprovado: os quatro serviços ainda ativos das duas duplas próprias foram removidos após nova verificação de IDs/labels/imagem/tmpfs/portas e identidade de servidor. Os serviços da série interrompida e da paridade CI já estavam descartados. Cinco raízes temporárias próprias foram arquivadas privadamente e removidas após conferir containment, owner e ausência de symlinks/junctions; ponteiros ativos foram desativados. Os nove contêineres protegidos permanecem os mesmos. Inventário final: zero workers, servidores legados ou perfis Chrome de teste vivos. [Prova final](bk-023-evidence/p4/cleanup-final.json).

## 16. Evidências e hashes

Entradas principais: [R1](bk-023-evidence/p4/r1-finalized/summary.json), [R2](bk-023-evidence/p4/r2-finalized/summary.json), [R3/1](bk-023-evidence/p4/r3-fixed-01/summary.json), [R3/2](bk-023-evidence/p4/r3-fixed-02/summary.json), [R3 invertido](bk-023-evidence/p4/r3-fixed-reverse/summary.json), [R4](bk-023-evidence/p4/r4/summary.json), [R5](bk-023-evidence/p4/r5-default/summary.json), [S-50](bk-023-evidence/p4/s50.json), [S-52](bk-023-evidence/p4/s52.json), [ambiente](bk-023-evidence/p4/environment.json), [checks](bk-023-evidence/p4/checks.json), [índice SHA-256](bk-023-evidence/p4/sha256.json).

Os XML individuais ficam dentro dos diretórios de perfil e em `s50-executors/`. Resultados de R1 incrementais e falhas de desenvolvimento foram preservados, separados dos resultados finais. Os SHA de fontes por execução permitem verificar a árvore sem depender de commit novo. Os totais sobrepostos não são somados como cobertura única.

## 17. Findings e limitações

| Finding/limitação | Estado nesta entrega |
|---|---|
| L-FB-01 e L-PA-01–04 | Cinco vermelhos reais, classificados; propostas de harness/fixture pendentes, sem aceite implícito |
| Matcher CSP na cópia diagnóstica | Finding adicional de harness; não contado como sexto vermelho do smoke original que aborta antes |
| R3 pidbox | Corrigido no launcher; resíduo exato removido após provas; série final exige zero resíduo |
| Trace concorrente S-52 | Corrigido/testado; primeira série vermelha preservada, nova série finita após diagnóstico |
| CI-H01 | Workflow histórico intacto e comando antigo vermelho; adequação mínima de invocação a deliberar |
| R5 C01 | Bloqueio ambiental/ownership comprovado; nenhuma aprovação global atual |
| CI remoto | Não executado; sem push permitido |
| Ambiente | Chrome/Windows/HTTP loopback/solo; sem TLS/proxy/browser matrix/provider real/carga/Redis cluster |
| Evidência histórica | Oito mutações P2 e S-43A/B reutilizados como história, sem alegar nova execução |

| Gate P4 | Resultado da implementação |
|---|---|
| G-P4-01 / 02 | S-14 e S-15 verdes nos fluxos reais |
| G-P4-03 | F08 existente: 18 instâncias verdes, sem autorização produtiva |
| G-P4-04 | R1–R5 definidos; R5 bloqueado explicitamente pelo ambiente |
| G-P4-05 | CI R1–R3 implementada/validada localmente; plataforma não executada e CI-H01 documentado |
| G-P4-06 | JUnit/JSON reais, sanitizados, coerentes e com SHA-256 |
| G-P4-07 | 13 mutações distintas detectadas; restaurações verdes, controle anti-marcador |
| G-P4-08 | Recusas antes de operações destrutivas; serviços inadequados não viram skip |
| G-P4-09 | Três R3 aceitos, inversão real e zero resíduo; história vermelha preservada |
| G-P4-10 | Cinco falhas classificadas, nenhuma aceitação implícita |
| G-P4-11 | Bloqueio R5 comprovado; nenhum aceite global alegado |
| G-P4-12 | Onze commits/HEAD preservados, staging vazio, worktrees protegidos |

Nenhum defeito de produto novo foi corrigido sob autorização de teste. A evidência não mede qualidade do modelo real, resistência a carga ou autorização operacional de Analytics.

## 18. Decisões adicionais e checkpoint para coordenação

[Checkpoint obrigatório](bk-023-p4-coordination-checkpoint.md): foco e quatro falhas Panel, R1–R5, skips/ambiente, repetibilidade, correções propostas, riscos e alternativas para D-14.

Alternativas objetivas, **sem escolha pelo Codex**: (a) autorizar as correções mínimas de harness/fixture e da invocação CI, estabelecer adaptação segura aprovada para C01 e repetir R4/R5 antes da deliberação; (b) manter o épico aberto até existir ambiente/autoridade suficientes para executar o contrato global inalterado; (c) deliberar expressamente se alguma limitação pode ser aceita, com escopo e critérios definidos pela coordenação. A alternativa (c) não é política aprovada e não foi implementada como skip/xfail/quarantine.

Qualquer correção de produção ou alteração material de smoke/contrato exige proposta separada antes da implementação. Os findings atuais não concedem tal autorização. D-14 e aceite técnico independente continuam decisões distintas da conclusão desta implementação.

## 19. Git final

HEAD e branch permanecem os da baseline; os onze commits são ancestrais, staging vazio e nenhum commit novo. Somente os 12 arquivos de teste/helper rastreados previstos mudaram; todos os demais 1.118 arquivos rastreados mantêm os bytes da baseline. Arquivos novos de implementação/documentação/evidência permanecem sem staging. Estados dos worktrees protegidos e registros administrativos foram comparados com a captura inicial. [Git final](bk-023-evidence/p4/git-final.json); [preservação](bk-023-evidence/p4/source-preservation.json).

Nenhum commit, push, merge, rebase, amend, PR, nova branch ou novo worktree foi criado. O documento original arquivado e os onze commits aprovados permaneceram intactos; a cópia da raiz não foi removida. O diff produtivo é vazio. Worktrees protegidos mantiveram seus estados; registros WSL locked/prunable foram preservados, sem reparo de metadados.

### Conferência da retomada — 03/12/2026

A auditoria desta nova sessão confirmou HEAD/branch, staging vazio, os onze ancestrais e o inventário exato de 12 rastreados alterados/163 não rastreados. Os outros 1.118 arquivos rastreados preservam os bytes da baseline; estados dos demais worktrees e registros administrativos conferem. Os mapas das sete seleções finais são iguais e seus 494 arquivos correspondem à fonte atual. Não houve nova implementação ou execução extensa.

Conferidos os 148 hashes de artefatos, quatro documentos, 61 XMLs parseáveis, links, contagens JSON/JUnit, 26 originais JUnit de mutações e arquivos privados de traces/cleanup referenciados. As 13 mutações e restaurações, recusas S-51, três rodadas R3 e inversão dos 47 nodeids de call conferem. Os vermelhos anteriores foram preservados. A frase de classificação em `s52-failure-diagnosis.json` contém perda cosmética de acentos (`corrup??o`/`ap?s`), já presente no original; o diagnóstico completo legível está na seção 11, sem regravar a evidência histórica.

Verificações rápidas atuais: Ruff check exit 0, 560 arquivos já formatados, sintaxe Node exit 0, diff check exit 0 e fontes `--current bk023` exit 0. O comando histórico sem o seletor continua exit 1 em `celery_signals.py`, confirmando CI-H01. Não houve execução GitHub Actions nem de corpos de teste R5.

As cinco raízes descartadas continuam ausentes; ponteiros ativos estão desativados e não foi identificado processo próprio de teste em Windows/WSL. O daemon Docker está desligado/indisponível: não foi possível repetir agora o inventário de contêineres. Os nove históricos preservados e a ausência dos IDs próprios permanecem comprovados pela evidência íntegra de 02/12, sem iniciar o daemon ou repetir cleanup.

A única pendência corrigida nesta retomada foi documental: o checkpoint agora explicita T10/S-50/S-51 e propostas para C01 (ID/porta/prefixo de banco), CI histórica e condições de aceite. São propostas para coordenação, sem autorização presumida ou implementação. Os 148 artefatos de execução permanecem byte a byte; apenas checkpoint/relatório e seus hashes no índice foram atualizados. As versões anteriores dos quatro documentos e do índice estão preservadas na pasta ignorada `local-only/p4/resumption-2026-12-03/`. D-14 e revisão independente continuam pendentes.

## 20. Recomendação à revisão independente

Encaminhar o diff, runbook, matriz de triagem, checkpoint e evidências a Claude Code. Recomenda-se repetir R1/R2, a série R3 e R4 em recursos novos; conferir hashes, rejeições S-51, restaurações S-50, ordem real/cleanup S-52 e o bloqueio R5. Revisar especialmente a serialização do trace, o launcher histórico guardado e o perfil de ownership CI.

**BK-023 P4 IMPLEMENTATION COMPLETE — D-14 DECISION PENDING**. Isso não é aprovação independente de P4, aceitação de R4/R5 ou encerramento do BK-023.
