# BK-021 — Security Hardening — Relatório técnico

Implementação inicial: 27/11/2026. Fechamento após retomadas e D-14 aprovada: 28/11/2026, America/Bahia. Implementação Codex para revisão independente do Claude Code. Este relatório não aprova o BK-021 nem autoriza produção.

## 1. Executive Summary

**READY FOR INDEPENDENT REVIEW** — código e evidências preparados para a revisão independente do Claude Code. Esse estado não aprova o BK-021 nem autoriza produção.

Implementadas na ordem F04 → F01 → F02 → F03 → F05, preservando a arquitetura existente e D-01–D-13. Corrigidos ou mitigados, conforme autorização, SH-01, SH-02, SH-03, SH-04, SH-05, SH-08 e SH-13. A D-14 posterior resolveu a incompatibilidade de identidade estática sem alterar os 40 pins, os três produtores ou os gates históricos do BK-020.

A global concluída e recuperada do runner existente teve **4.845 passed, 0 failed, 0 errors, 66 skipped e 2 deselected**, exit code **0**, em **4.888,21 s (1h21min28s)**. O processo terminou em 28/11/2026 às 07:16:09 UTC. A retomada final apenas recolheu esse resultado; não reiniciou testes. Os **595 arquivos** do snapshot permaneceram idênticos, sem arquivos acrescentados ou removidos. [Log completo](bk-021-evidence/d14-20261128/integrated-global.txt), [metadados antes/depois](bk-021-evidence/d14-20261128/integrated-global-snapshot.json), [conferência na retomada final](bk-021-evidence/d14-20261128/final-recovery-integrity.json).

Os 65 skips PostgreSQL correspondem exatamente aos **65 passed** na infraestrutura descartável especializada. Um cenário de symlink permanece **NOT RUN no host Windows**, por falta de permissão de criação de symlinks. Os dois testes marcados integration, não selecionados na global, tiveram **2 passed** no Redis dedicado. JavaScript: **224 passed**. Contratos/EF06 e o caso de timeout EF02: **195 passed**; históricos afetados selecionados: **13 passed**; documentos/segurança: **343 passed**, incluindo os **120 casos de segurança**. As **14/14 mutações** foram repetidas e detectadas com asserções específicas, sem erros de fixture ou parse aceitos como detecção. Esses subconjuntos não são somados como testes únicos.

Ruff, formato (471 arquivos), Django, migrations e diff check passaram. `check --deploy` mantém W004/W008, sem silenciamento nem configuração fictícia de TLS/HSTS. O teto institucional é aproximado, exige valor explícito de produção e não é garantia financeira. Provider, perguntas e documentos de teste foram exclusivamente sintéticos/fakes; nenhuma chamada OpenAI real foi executada.

As falhas globais e de ambiente anteriores estão preservadas e descritas como históricas. O timeout EF02 reproduzido na base intacta deixou de ocorrer com a cópia privada das mesmas dependências fora do OneDrive, sem modificar timeouts ou requisitos históricos. Sem staging, commits, push, merge, rebase, PR ou coautoria de IA. Recursos temporários identificados foram limpos após preservação das evidências.

## 2. Git Baseline

| Item | Estado verificado |
|---|---|
| Branch inicial | `main` |
| HEAD/base | `fcddd912a561fbf76ceaf1c25970c4b4c91d4db4` |
| Histórico | Merge PR #19/BK-020 confirmado; não foi presumido |
| Worktree de implementação | `C:/Users/gabri_fe0vgg3/OneDrive/Documentos/Portfólio/clarus-main` |
| Alterações/untracked iniciais | Nenhum |
| Staging inicial | Vazio |
| Branch criada antes dos edits | `feat/bk-021-security-hardening`, diretamente da base limpa |
| Relação final com main | Mesmo commit-base; alterações BK-021 apenas no working tree |

Foram executadas as verificações solicitadas de status, branch, HEAD, log, diff, cached diff e worktrees. O primeiro Git Linux não interpretou o vínculo `.git` com caminho Windows. Todas as verificações foram repetidas com sucesso com `git.exe`; nenhum vínculo, índice ou metadado dos worktrees anteriores foi reparado, podado ou movido. Como a árvore estava limpa, criar a branch no mesmo diretório foi seguro; nenhuma implementação foi feita em `main`.

Um worktree **temporário de verificação**, detached na mesma base, foi criado em `C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-bk021-canonical` com `git.exe -c core.autocrlf=false worktree add --detach ...`. Isso permitiu testar os blobs LF originais, preservando os artefatos com hash fixo. Nele foram sobrepostas cópias verificadas por SHA-256 das alterações BK-021. Ver [manifesto da sobreposição](bk-021-evidence/canonical-overlay.json) e §14. Destino final: removido após preservar seus 37 arquivos de overlay e os metadados residuais ([preservação](bk-021-evidence/d14-20261128/prior-canonical-preservation.json), [limpeza final](bk-021-evidence/d14-20261128/final-resources-cleanup.json)). O snapshot D-14 também foi arquivado e removido após comprovar o encerramento da global e sua integridade. Nenhum worktree BK-020 foi podado.

Não houve staging, commit, amend, push, merge, rebase ou PR no projeto. Repositórios Git sintéticos eventualmente criados pelos testes históricos são fixtures descartáveis, não alterações no histórico do Clarus.

## 3. Plano executado e inventário

1. F04: inspeção, fixtures sintéticas, ataques e baseline antes das correções.
2. F01: AdminSite protegido, revogação no formulário real e defaults de produção; testes concluídos antes de F02.
3. F02: limites de extração/chunking/indexação; testes concluídos antes de F03.
4. F03: cota comum, sessões Widget por Assistant e leituras de integração; testes concluídos antes de F05.
5. F05: política de segurança, configuração opcional de infraestrutura e runbook; testes de settings.
6. Correções de retomada A/B; parada explícita pela incompatibilidade histórica EF06; D-14 aprovada e contrato independente implementado.
7. Validações específicas, 14 mutações, PostgreSQL/Redis/JavaScript, global estável, recuperação final sem reinício, documentação e cleanup.

A pré-análise foi fornecida integralmente pelo usuário nesta sessão; não existia como arquivo versionado. Suas severidades e descrições reais foram usadas, com D-01–D-13 e a D-14 posterior prevalecendo sobre recomendações antigas. Foram consultados código, testes, README, docs de arquitetura/Widget/integrações e histórico BK-019/BK-020.

Inventário real: `accounts.User` possui FK Institution e role admin/member; não há modelo Membership separado. RBAC usa HasActiveInstitution/IsInstitutionAdmin. APIs usam TokenAuthentication/SessionAuthentication; Admin usa UserAdmin. Documents usa DocumentFile, processing, chunking, indexing, embeddings e tasks com generation/attempt fences. Chat/Widget/integração convergem em `conversations.turns._run_turn`, depois RAG → SQL pgvector → Responses API. Settings são base/development/test/production; Redis é cache de produção e broker Celery separado. Fixtures/fakes existentes foram reutilizados.

## 4. F04 — Suíte adversarial e baseline

Arquivo principal: [test_security_adversarial.py](../backend/tests/test_security_adversarial.py). Reutiliza tenants, autenticação, arquivos sintéticos, vetores pgvector e resposta OpenAI fake das suítes existentes. Duas Institutions, dois Assistants por tenant, admin/member por tenant, outsider, Documents/Chunks com marcadores distintos, sessões Widget e credenciais de integração reais de teste.

O teste percorre APIs reais e o SQL de retrieval; captura chunks retornados, parâmetros Responses, instruções, contexto e fontes. Só embeddings e cliente de geração são fake. Não substitui o filtro SQL por resultados previamente filtrados.

| Rodada anterior às correções | Resultado real | Interpretação |
|---|---|---|
| F04 inicial | 15 passed, 1 failed | Fechar FileResponse no teste encerrava a conexão dentro da transação de teste; erro de harness |
| F04 com consumo do streaming conforme testes existentes | **16 passed** | Nenhuma quebra de isolamento reproduzida |
| Baseline administrativo adicional, 8 casos | **1 passed, 7 failed** | Token sobrevive a mudança/desabilitação de senha; Admin não limita tentativas; três entrypoints usam development |

Logs imutáveis: [primeira execução](bk-021-evidence/f04-baseline-initial.txt), [baseline F04](bk-021-evidence/f04-baseline.txt), [baseline Admin](bk-021-evidence/f04-admin-before.txt). Não foram reescritos após as correções. O harness de download foi corrigido; nenhuma autorização foi relaxada.

Após o baseline, a cobertura final foi ampliada com matriz 4×4 de identidades/canais, Feedback real estrangeiro, actions de arquivo/processamento/credenciais, ausência de CORS e de tools no provider. Isso é cobertura adicional final, não evidência retroativa de execução no baseline.

## 5. F01 — Acesso administrativo e defaults

`SecurityAdminConfig` seleciona `SecurityAdminSite` para o próprio site registrado; a proteção não depende de wrapper de uma única URL. Todos os POSTs de login passam por buckets distintos de IP e hash da conta normalizada pelo UsernameField do Django (NFKC, espaços e lowercase), 5/min cada. Query strings não criam buckets novos. IP usa o contrato DRF/CLARUS_NUM_PROXIES; com zero, X-Forwarded-For é ignorado. Resposta 429 genérica com Retry-After e proteção de cache; CSRF preservado antes do throttle.

Na auditoria final D-13, foi testada falha do cache antes da autenticação. Um import Mock ausente foi corrigido no harness, sem contar como evidência; a repetição demonstrou que o SafeExceptionReporterFilter ainda via o password do POST antes de alcançar o LoginView nativo ([antes](bk-021-evidence/admin-cache-redaction-before.txt)). Sensitive_post_parameters foi antecipado no AdminSite, preservando o mascaramento padrão mesmo nessa falha ([depois](bk-021-evidence/admin-cache-redaction-after.txt)). A nova suíte de segurança é executada depois desse ajuste.

O formulário `RevokingAdminPasswordChangeForm` substitui o hook real de troca de senha do UserAdmin. Sob lock de User e transaction.atomic, relê o usuário, grava a senha e apaga o Token. Evita restaurar campos administrativos/revogação carregados anteriormente. Abrange também desabilitação da senha. Edição de perfil mantém o token. Criação de usuário não tem token anterior a revogar.

WSGI, ASGI e Celery passam a selecionar production por padrão. Produção rejeita secret ausente, `django-insecure-*`, placeholders change-me/changeme e DJANGO_DEBUG indevido. Defaults locais de manage.py e desenvolvimento explícito continuam funcionando. Testes de subprocesso acessam a configuração real, inclusive a configuração lazy do Celery.

Validação F01: **98 passed**, abrangendo Admin, tokens, autenticação, revogação institucional, RBAC, settings, jobs e F04. [Log](bk-021-evidence/f01.txt). A auditoria final reproduziu um contorno do bucket de conta com variante Unicode de largura cheia e novo IP: 302 quando se esperava 429 ([antes](bk-021-evidence/admin-unicode-before.txt)). O bucket passou a usar a mesma normalização e guarda de comprimento do campo Django; o teste posterior confirmou 429 e login legítimo 302 após limpar a janela ([depois](bk-021-evidence/admin-unicode-after.txt)). É refinamento de SH-01 na auditoria, sem mudança do modelo de autenticação.

Probes adicionais reutilizando o helper de subprocesso confirmaram **3/3** entrypoints development sem secret, media, cache, broker, OpenAI e cota de produção ([log](bk-021-evidence/development-entrypoints.txt)); a configuração DB mínima foi sintética, sem conexão.

O teste final de throttle instrumenta o authenticate efetivamente importado pelo formulário e confirma cinco verificações antes do bloqueio, nenhuma adicional na sexta tentativa.

## 6. F02 — Limites e ciclo de vida

Limites inclusivos fixos: 2.000.000 caracteres extraídos, 500 páginas PDF, 1.500 chunks. Texto bruto extraído e normalizado são verificados; a normalização existente não mudou. TXT decodifica incrementalmente; PDF conta páginas antes de extrair e acumula texto por página; DOCX verifica ZIP antes de carregar XML/DOM.

Guardas técnicas proporcionais: DOCX até 2.048 partes, 16 MiB por parte e 32 MiB descomprimidos no total, com metadados e expansão real/CRC verificados, sem extração no filesystem. Duplicatas/encriptação/compressão não suportada são rejeitadas. PDF usa a API pública context-local de pypdf, guardas de 8 MiB de streams/decoders e 32 MiB de trabalho/streams acumulados; não altera globals entre tarefas. Nenhuma promessa de contenção universal de CPU/memória.

O chunker puro original foi restaurado nesta retomada para preservar o scorer isolado BK-020. As camadas consumidoras validam a lista com check_chunks: processamento antes de READY/dispatch e indexação antes de embed_texts. O texto já está limitado a 2M caracteres antes do chunking; a lista é montada antes de rejeitar mais de 1.500 chunks, sem prometer interrupção no chunk 1.501. A indexação direta também valida texto/chunks legados. Guardas de PDF/ZIP pertencem à extração; documentos pré-BK-021 devem ser reprocessados antes de reindexar/drenar jobs legados em rollout. Não foi realizada migração ou auditoria retroativa de arquivos institucionais reais. Em excesso, FAILED/content_too_large, sem embeddings e sem retry automático permanente. Invalidação direta de índice é transacional e condicionada ao attempt atual. Fences, cleanup, retries de storage e swap válido permanecem; regressões de concorrência passaram.

Validação F02: **238 passed**. [Log](bk-021-evidence/f02.txt). Testes em 1.499/1.500/1.501 chunks, 499/500/501 páginas, limites Unicode e reprocessamento; todos os cenários de excesso usam contador fake com **zero embeddings**. UP-01 e UP-02 cobertos.

Auditoria adicional reproduziu zlib.error em um ZIP minúsculo com Deflate inválido ([vermelho preservado](bk-021-evidence/audit-docx-before.txt)). Tratamento passou a mapear zlib.error/EOFError para corrupted_file, sem retry de erro permanente; o caso integra a suíte final. Não foram usados bombs de gigabytes nem arquivos maliciosos reais.

## 7. F03 — Consumo institucional e abuso

`CLARUS_INSTITUTION_AI_RATE` é validado como string de contagem positiva/unidade DRF. Produção exige configuração explícita; ausência/inválido aborta inicialização. Desenvolvimento/testes aceitam ausência como **proteção institucional desabilitada**, não como proteção ativa. Nenhum valor de negócio de produção foi escolhido.

No ponto comum `_run_turn`, o bucket usa a Institution da Conversation já autorizada e persistida, antes de criar Message, fazer query embeddings ou gerar resposta. Usuários, Assistants, sessões Widget e canais compartilham a mesma janela. Cada tentativa admitida conta, inclusive erro posterior ou falta de contexto. Após esgotamento sequencial, os três canais retornam 429/Retry-After e os contadores de embeddings/geração não aumentam.

Criação de WidgetSession recebe bucket adicional por public_id canônico do Assistant, técnico/configurável 300/hour por padrão, além de 20/hour por IP. A integração aplica o MessageReadThrottle já existente a list/retrieve/HEAD; compartilha 120/min por sessão com leitura de Messages. Não modifica ownership nem esquemas de credenciais.

Primeira rodada: **399 passed, 2 failed** ([log preservado](bk-021-evidence/f03-initial.txt)). Falhas de harness: payload extra corretamente rejeitado com 400 pelos serializers exatos; patch de cache da thread principal não interceptava os caches das threads. Corrigidos sem mudar serializers/produto: payload válido exige 429; campo institucional arbitrário é testado separadamente; patch da classe de cache torna a corrida determinística. Repetição focada: **48 passed** ([log](bk-021-evidence/f03.txt)).

O teste concorrente admite deliberadamente duas requisições intercaladas para taxa nominal de uma: prova a limitação real de read/modify/write. Não é defeito omitido nem garantia rígida. Redis real demonstrou compartilhamento entre processos, separação por tenant e renovação da janela. Evicção/restart e indisponibilidade continuam riscos operacionais.

## 8. F05 — Políticas e documentação

[security.md](security.md) consolida D-01–D-13, fronteiras, exposição de nomes, system_prompt, tokens/backup, replay, dados ao provider, limites, logs e runbook. README, .env.example, Widget e integrações apontam para a política.

Produção permite configuração explícita de SSL redirect, HSTS, subdomínios/preload, confiança em X-Forwarded-Proto e CSRF trusted origins, com validação de tipos. Os defaults dessas opções continuam false/0 até validação da infraestrutura. Isso não configura proxy/TLS. Validação F05: **53 passed** ([log](bk-021-evidence/f05.txt)).

## 9. Findings SH-01–SH-14

| ID / severidade original | Descrição real | Feature / tratamento e evidência | Risco residual | Status |
|---|---|---|---|---|
| SH-01 MEDIUM | Login Admin sem throttle | F01; AU-05, login legítimo/CSRF/proxy/janela; mutação detectada | DoS distribuído/contra conta; rede Admin a configurar | Corrigido na aplicação |
| SH-02 MEDIUM | Entrypoints default development | F01; AU-06 em subprocessos; mutação detectada | Seleção explícita errada pelo operador e infraestrutura exigem auditoria | Corrigido default |
| SH-03 MEDIUM | Sem teto institucional; multiplicação de Assistants e esgotamento público | F03; três canais/buckets/provider fake; mutações quota ausente e por Assistant detectadas | Contagem aproximada; DoS público ainda possível; sem garantia financeira | Mitigado conforme D-08 |
| SH-04 MEDIUM | Extração/páginas/chunks sem bound, expansão em memória | F02; fronteiras, zero embeddings, DOCX/PDF, mutações | CPU/objetos/bugs de parser exigem limites operacionais; OOM universal não foi simulado | Tetos corrigidos; recursos mitigados |
| SH-05 LOW | Token persiste após senha; sem expiry/armazenado em claro | F01; AU-04 real, disabling, perfil; mutação | Sem expiração geral; backups/BD precisam proteção | Revogação corrigida; política mantida D-07 |
| SH-06 LOW, PLAUSIBLE | Extração comportamental de system_prompt | F04/F05; API oculta, provider inspecionado e política D-11 | Extração LLM não testada nem prometida impossível | Documentado como risco |
| SH-07 LOW | Segurança de deploy depende de TLS/proxy/settings | F05; knobs explícitos e check --deploy | W004/W008 e infraestrutura não resolvidos nesta implementação | Pendente de infraestrutura |
| SH-08 LOW | Sessões Widget sem teto por Assistant | F03; IPs variados/Assistants/tenants, mutação | Esgotamento compartilhado/cache aproximado | Corrigido na aplicação |
| SH-09 INFORMATIONAL | NUM_PROXIES/topologia e cache aproximado | F01/F03/F05; spoofing, corrida e Redis entre processos | Ingress real, eviction, disponibilidade e número de hops | Documentado; deploy pendente |
| SH-10 INFORMATIONAL | Integridade relacional sem todas constraints; search sem Assistant latente | F04 RC-04; SQL existente/inconsistência, testes e mutações | Escritas internas privilegiadas; assistant_id=None preservado por compatibilidade | Coberto por teste e documentado |
| SH-11 INFORMATIONAL | Member baixa docs de outros Assistants próprios | F04/F05; controle positivo D-04 | Classificação documental institucional | Política mantida; não é defeito a corrigir |
| SH-12 INFORMATIONAL | Auth inválida do exchange antecede throttle | F05; comportamento existente preservado | Carga de banco por requests inválidos | Documentado; nenhuma correção autorizada |
| SH-13 LOW | List/retrieve integração sem throttle | F03; list/retrieve/HEAD/auth/ownership, mutação | Quota por sessão pode renovar com nova sessão válida | Corrigido conforme escopo |
| SH-14 INFORMATIONAL | document_name visível no Widget | F04/F05; fontes positivas e política D-05 | Nomes sensíveis publicados | Política mantida/documentada |

Não foram inventados findings adicionais CRITICAL/HIGH. A pré-análise não os confirmou; esta rodada não equivale a auditoria universal de ausência de vulnerabilidades.

## 10. Decisões D-01–D-14

| Decisão | Conformidade |
|---|---|
| D-01 | Allowlist, CSP frame-ancestors e iframe preservados; APIs independentes |
| D-02 | Sessões anônimas, token opaco/hash, TTL 24h preservados |
| D-03 | Admin não lê Conversation privada alheia; matriz de ownership |
| D-04 | Member mantém leitura/download institucional inclusive entre Assistants |
| D-05 | document_name mantido; orientação contra nomes sensíveis |
| D-06 | Bearer no esquema existente, 1h/revogação preservados; replay documentado |
| D-07 | DRF TokenAuthentication mantido; revogação Admin, sem nova expiração |
| D-08 | Cota comum/configurável e obrigatória em produção; sem número definitivo/billing |
| D-09 | 2M caracteres / 500 páginas / 1.500 chunks, antes de embeddings |
| D-10 | store=False preservado; sem filtro PII; retenção contratual não afirmada |
| D-11 | Configuração interna oculta a members, sem sigilo absoluto/credenciais |
| D-12 | Throttle no AdminSite real, CSRF e login legítimo testados |
| D-13 | Nenhum logging novo de payload; retenção operacional documentada |
| D-14 | Contrato BK-021 versionado de 43 arquivos, checksum fixo e fechamento explícito; 40 pins e três produtores BK-020 preservados; nenhum novo produtor/runtime ou atestado humano criado |

## 11. Cinco ataques prioritários

| Ataque executado | Condição adversarial e prova | Controle positivo / limite da evidência |
|---|---|---|
| AT-01 IDOR | Identidade A usa IDs reais B em assistants/documents/integrations/users, arquivos/actions/Feedback; 404/403 sem dados | Identidade B acessa/opera os mesmos recursos |
| AT-02 RAG | Chunks próprios, de outro Assistant e tenant coexistem com embeddings idênticos; três canais capturam só chunks autorizados | Próprio Assistant recupera; contexto e fontes inspecionados antes do fake |
| AT-03 Conversation | Usuário/admin/outro tenant/outra identidade de integração e sessões Widget tentam leitura/envio/feedback alheios | Donos leem/enviam; matriz 4×4 final e isolamento de duas sessões Widget |
| AT-04 Origem/abuso | Origin indevido solicita frame, recebe CSP apenas da allowlist; requests de sessão repetidos com IPs distintos são limitados por Assistant | Domínio permitido/CSP e sessões legítimas preservados. Foi validado header HTTP; não se alega teste de framing real em navegador |
| AT-05 Injection/provider | Documento sintético tenta fechar tags, injetar system role, ampliar tenant, revelar prompt e executar shell; chega escapado como evidência | Backend mantém instruções separadas, sem tools/comandos, chunks/fontes autorizados. Não se testou recusa de LLM real |

Testes: `test_AT01_*`, `test_AT02_AT05_provider_boundary`, `test_AT03_*`, `test_AT04_*`, `test_CD01_four_by_four_channels`, `test_TI01_*`, complementados por abuse. Credenciais são sintéticas. Nenhuma alegação de ataque real externo ou extração efetiva de prompt.

## 12. Baseline antes/depois

Já funcionavam: RBAC, confidencialidade entre tenants, Assistant no retrieval, ownership, tokens públicos sem poder administrativo, origem via CSP, nomes/fontes backend e store=False. F04 demonstrou isso antes das mudanças.

Corrigidos: Admin throttle, token pós-senha, defaults de entrypoints, limites documentais, cota institucional comum, criação Widget por Assistant e leitura de integração. F02/F03 adicionam rejeições observáveis autorizadas: content_too_large no estado documental e HTTP 429 adicional. Não foi alterado o contrato documental de members nem a autorização de Conversations.

## 13. Testes por feature e reprodução

Ambiente utilizado: CPython 3.13.15 Windows/Django 6.1.2, venv existente em `../Clarus/venv`, PostgreSQL 18.6/pgvector local, sem SQLite substituto. Cache ordinário LocMem; probes reais em Redis 7.4.11 descartável.

Os comandos abaixo foram executados pelo wrapper temporário `C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-bk021-run.py`, que apenas seleciona `config.settings.test`, DBs `clarus_bk021*` e `clarus_f07_bk021_canonical`, lê sem imprimir a credencial do container de teste e chama pytest. Nenhum .env foi escrito. Reprodução independente: fornecer DB_* para PostgreSQL/pgvector **de teste**, exportar DJANGO_SETTINGS_MODULE=config.settings.test e executar `python -m pytest` com os mesmos argumentos. Para a global, usar DB_NAME=clarus_f07_bk021_canonical: os workers históricos F07 exigem test_clarus_f07*. Os testes de privilégios de avaliação requerem separadamente test_clarus_eval_* e cluster descartável identificado.

| Rodada | Argumentos principais de pytest | Resultado |
|---|---|---|
| F04 | test_security_adversarial.py --reuse-db -q --tb=short | 16 passed, antes de F01 |
| Admin anterior | test_security_admin.py, versão inicial de 8 casos | 7 failed / 1 passed, antes de F01 |
| F01 | security_admin, accounts_api/admin, institution_revocation, api_settings, jobs, security_adversarial | 98 passed |
| F02 | security_documents, document_processing/api/concurrency, document_files, chunking, indexing | 238 passed |
| F03 inicial | abuse/adversarial, Widget, integração/throttles/resource_limits, conversations_flow, Admin/settings/jobs | 399 passed / 2 falhas de harness |
| F03 repetição | security_abuse + security_adversarial | 48 passed |
| F05 | security_deployment/admin, api_settings, jobs | 53 passed |
| Segurança no checkpoint | security_adversarial/admin/documents/abuse/deployment | 120 passed, 0 failed, 0 skipped |
| D-14 / EF06 completo + timeout EF02 | test_bk021_capture_contract, EF06/sut/mutations, prohibited_module[openai] | 195 passed |
| Históricos selecionados após D-14 | EF02, EF03 e EF05 com scorer real isolado | 13 passed |
| Documentos e segurança após D-14 | 12 arquivos, incluindo F02 completo, cinco suítes security e throttling | 343 passed; inclui 120 security |
| Mutações BK-021 após D-14 | run_bk021_mutations.py; um mutant por cópia/execução | 14/14 DETECTED |
| Infraestrutura especializada após D-14 | três arquivos PostgreSQL; Redis/Celery; JavaScript | 65 passed; 2 passed/1 deselected; 224 passed |
| Global definitiva | --reuse-db --create-db -q --tb=short -ra --durations=20 | 4845 passed / 66 skipped / 2 deselected; exit 0 |

Na ampliação final de F04, duas rodadas de 118 casos tiveram 117 passes e uma falha de fixture: exclusão de arquivo exige PENDING, e a transição exige limpar processed_text/índice. O teste passou a reutilizar reset_for_processing, mantendo as constraints reais ([primeira falha](bk-021-evidence/security-final-initial.txt), [constraint intermediária](bk-021-evidence/security-final-state-fixture.txt), [controle corrigido](bk-021-evidence/file-action-fixture.txt)). Depois disso, a rodada [pré-auditoria Unicode](bk-021-evidence/security-pre-unicode-audit.txt) teve 118 passed. Globais canônicas parciais foram reiniciadas durante esses ajustes/auditoria e não são declaradas aprovação global. Uma rodada posterior foi interrompida após diagnosticar guards F07 de prefixo de banco e as duas fixtures antigas de produção; seu log está preservado em global-namespace-and-fixture-interrupted.txt. A rodada global subsequente usou namespace F07 e fixtures atualizadas, sem remover guards, mas terminou com falhas; ver §14 e a retomada §27.1.

A global também revelou duas fixtures antigas de produção sem a nova cota obrigatória (embeddings/web). Foram fornecidos valores exclusivamente sintéticos e preservadas as asserções funcionais. A asserção antiga de ausência da chave de proxy foi atualizada para valor None, mantendo a exigência de não confiar no header por default. As suítes completas embeddings/web passaram: **67 passed** ([log](bk-021-evidence/production-fixture-regressions.txt)). Os guards de namespace dos subprocessos F07 foram mantidos e atendidos por banco dedicado, sem alterar os testes históricos.

Números de subconjuntos **não** são somados como testes únicos. Logs em [bk-021-evidence](bk-021-evidence/).

## 14. Validação integrada e ambiente

A global anterior ao checkpoint foi coletada antes do último ajuste de mascaramento de erros do Admin e de seu teste adicional; os demais caminhos de aplicação e testes coletados são os mesmos. Esse ajuste preserva o comportamento HTTP normal e é verificado na suíte integrada de segurança posterior (120 casos), além dos checks finais. Não foi afirmada uma execução monolítica que incluísse retroativamente o caso acrescentado.

Última global concluída antes do checkpoint: `python -m pytest --reuse-db --create-db -q --tb=short`, em worktree LF com namespace F07: **42 failed, 4572 passed, 66 skipped, 137 errors, 2 deselected em 3427,49 s**. [Log completo preservado](bk-021-evidence/integrated-global-f07-namespace.txt). Esse resultado é falha, não aprovação. A D-14 e a preparação do ambiente permitiram a global definitiva descrita a seguir; os resultados desta rodada anterior continuam sendo falha e não foram reescritos.

**Global definitiva após D-14:** [4.845 passed / 66 skipped / 2 deselected, zero falhas/erros, exit 0](bk-021-evidence/d14-20261128/integrated-global.txt). Os argumentos efetivamente executados, ambiente, início/fim e hashes estão nos [metadados do runner](bk-021-evidence/d14-20261128/integrated-global-snapshot.json). Não se alteraram arquivos durante os testes nem se executaram outras suítes concorrentes. Checkout LF, dependências privadas com as mesmas versões/bytes e `DB_NAME=clarus_f07_bk021_d14`, resultando no prefixo `test_clarus_f07` exigido pelos subprocessos F07.

Na retomada final, a inspeção de processos não encontrou pytest/scorers ativos, o log já continha o resumo e exit 0, e uma nova leitura comparou os **595 hashes**: nenhum arquivo ausente, alterado ou acrescentado, incluindo correspondência do overlay com a árvore principal. O runner original também registrou `CHANGED_UNDER_TEST: []`. Nenhuma suíte aprovada foi reiniciada nessa retomada. [Prova de recuperação e integridade](bk-021-evidence/d14-20261128/final-recovery-integrity.json).

| Skips/deseleções da global | Evidência separada / estado final |
|---|---|
| 17 testes phase_c_postgres | 17 passed no container dedicado |
| 9 testes phase_c_hardening_postgres | 9 passed no container dedicado |
| 39 testes phase_c2_postgres | 39 passed no container dedicado |
| 1 teste EF04 de symlink | NOT RUN nesse host: Windows não permite criar symlinks; teste não alterado ou silenciado |
| 2 testes marcados integration, deselected por configuração padrão | Ambos passaram com Redis dedicado; não são skips |

[Reconciliação por arquivo e motivo](bk-021-evidence/d14-20261128/final-results-reconciliation.json). [PostgreSQL final: 65 passed, sem skips](bk-021-evidence/d14-20261128/specialized-postgres.txt). [Redis final: 2 passed / 1 deselected](bk-021-evidence/d14-20261128/redis-integration.txt); o único deselected dessa seleção é o teste ordinário de precedência, aprovado na global. [JavaScript final: 224 passed](bk-021-evidence/d14-20261128/javascript.txt).

As execuções especializadas anteriores abaixo são mantidas como histórico e não substituem os logs finais D-14 acima.

A primeira global no worktree Windows foi interrompida após diagnosticar errors de fixture `INVALID_CORPUS: confusable mapping digest mismatch`. O arquivo preexistente tem SHA-256 `87c4f9553fd39eb980141085d5e2e203a0ba900a59e59d925a4bb44e74cd2954`/16 CRLF; o blob da base tem `3a4211e6c6fe19efa82e0fc1ab392ec1d8298d1dd14347d9b32eb2b0f53146e5`/LF, exatamente o digest fixado. São iguais após normalização de CRLF. Não se alterou o artefato original, o digest ou a política para fazer testes passarem. Ver [prova](bk-021-evidence/crlf-environment.json), [diagnóstico](bk-021-evidence/global-diagnostic.txt), [9 passes na base LF](bk-021-evidence/pristine-lf-diagnostic.txt) e [execução interrompida](bk-021-evidence/global-windows-crlf-interrupted.txt). Essa primeira rodada não é declarada passe global.

PostgreSQL especializado: **65 passed**, sem skips, em container efêmero próprio com cluster_name `clarus_hc_bk021_*`, DBs `clarus_eval_bk021`/`test_clarus_eval_bk021`. Executados test_evaluation_phase_c_postgres, c_hardening_postgres e c2_postgres. [Log](bk-021-evidence/evaluation-postgres.txt). Guards de cluster/banco não foram desabilitados.

Redis: **2 passed / 1 deselected**, seleção `-m integration` em test_jobs_integration e test_security_cache_integration, Redis dedicado nas portas loopback 55461, DB0 broker/DB1 cache; teste não selecionado é o teste ordinário de precedência, coberto na global. [Log](bk-021-evidence/redis-integration.txt).

JavaScript: `node.exe --test 'backend/tests/js/*.test.mjs'`, **224 passed, 0 failed/skipped**. [Log](bk-021-evidence/node.txt). Browser smoke manual, ingress real, SMTP externo, OpenAI real, teste de carga/OOM hostil e varredura completa do histórico de secrets: **NOT RUN**; não necessários para alegar os controles determinísticos implementados, nem substituídos por evidência fictícia.

## 15. Mutações e sensibilidade

`backend/tests/run_bk021_mutations.py` aplica uma mutação por vez em cópia temporária, executa teste específico, restaura a cópia e verifica SHA dos arquivos originais. DB de mutações usa namespace separado. Não muda permanentemente código legítimo nem faz commits.

**Rodada definitiva após D-14: 14/14 DETECTED**, zero sobreviventes e nenhuma falha de fixture/parse aceita. [Matriz final](bk-021-evidence/d14-20261128/mutations.json), [execução final](bk-021-evidence/d14-20261128/mutations.txt), [auditoria de cada asserção](bk-021-evidence/d14-20261128/mutation-log-audit.json). Os arquivos originais permaneceram idênticos. O novo alvo `check_chunks` em limits.py foi efetivamente exercitado.

**Rodada anterior ao checkpoint: 14/14 DETECTED; zero sobreviventes; nenhuma falha de fixture/parse aceita como detecção.** [Matriz JSON com testes/logs](bk-021-evidence/mutations.json), [execução](bk-021-evidence/mutations-run.txt).

Auditoria dos logs invalidou a classificação inicial de institution_filter: gravação text-mode em cp1252 no Windows causou SyntaxError antes do acesso adversarial. As rodadas anteriores estão preservadas em mutations-initial e mutations-encoding-invalid, com auditoria explícita em audit.json; essa falha não conta como detecção. O executor passou a escrever bytes UTF-8, selecionar especificamente get-documents e exigir falha de asserção sem SyntaxError. Todos os 14 controles foram repetidos após a correção; a última rodada pré-checkpoint era válida e foi confirmada novamente pela rodada D-14 acima. O utilitário não é coletado pela global e foi atualizado na cópia de verificação sem mudar código de aplicação ou testes coletados.

Após a retomada, o alvo chunk_limit do harness foi transferido para check_chunks em limits.py, acompanhando a correção A sem mudar o cenário adversarial. A repetição ficou suspensa naquele checkpoint e foi concluída após aprovação da D-14: **14/14 detectadas**, incluindo o novo alvo. A contagem anterior não foi usada como prova retroativa dessa execução.

Controles: filtro Institution documental; filtro Assistant no SQL; ownership User; throttle Admin; revogação Token; bound de caracteres extraídos; chunks; páginas; cota institucional; divisão indevida por Assistant; limite de criação Widget; leitura integração; store=False; fallback development. A mutação de caracteres desativa o bound de acumulação e é detectada na fronteira de extração; o check adicional posterior permanece defesa em profundidade.

## 16. Auth/RBAC

Controles positivos de login staff/superuser, CSRF válido, token antes da senha, nova senha após troca, perfil sem revogação, admin institucional próprio, member documental e outsider negado. Nenhum admin institucional ganhou poder de staff ou acesso a histórico alheio. Alterações administrativas usam o fluxo Django real, não chamada direta ao método sob teste.

## 17. Tenant/RAG

SQL, contexto e fontes são verificados nos três canais com marcadores estrangeiros presentes no banco, não IDs inexistentes. Reatribuição autorizada entre Assistants próprios muda o escopo imediatamente sem re-embeddings; foreign Assistant/member são rejeitados. Filtro duplo de Institution e estados/modelos continuam cobertos pelos testes existentes de indexing/rag. Os inputs não incluem automaticamente emails, tokens ou histórico; conteúdo do próprio usuário/documento pode conter dados pessoais.

## 18. Limites documentais

Fronteiras positivas e negativas independentes, Unicode, expansão comprimida pequena/simulada, PDF malformado e DOCX duplicado/Deflate inválido. Testes 2M isolam contagem da limitação de chunks; um documento pode passar em caracteres e ainda ser recusado por overlap/chunks. Zero embeddings em cada rejeição; arquivo válido continua READY/indexado. Sem alteração no upload/download, no TTL ou em ownership.

## 19. Consumo de IA

Mesma Institution compartilha a janela mesmo ao trocar canal, Assistant, usuário ou sessão. Outro tenant mantém janela própria. Payload institucional arbitrário é ignorado pelo Chat ou rejeitado pelos serializers exatos públicos, sem selecionar bucket. Sequencialmente, zero novas chamadas após 429; no teste dos três canais, contadores permanecem 3 até nova janela/tenant. Esse bucket cobre turns e seus query embeddings; embeddings de indexação documental têm os tetos por documento de D-09. Um visitante de Widget publicado pode esgotar a janela institucional e causar 429 nos outros canais também; não foram inventadas reservas/prioridades. Cache indisponível falha a requisição, sem fallback ou provider. Sob corrida controlada, 2 admissões para cota nominal 1 são demonstradas e documentadas.

## 20. Deployment

Requer decisão operacional do valor positivo de CLARUS_INSTITUTION_AI_RATE; usar os números sintéticos de teste como cota real não foi autorizado. Configurar Redis compartilhado, broker separado, PostgreSQL/pgvector, secrets fortes, MEDIA_ROOT privado, ALLOWED_HOSTS, TLS, proxy, limites de request/worker e acesso de rede ao Admin. Exportar settings production explicitamente também em comandos de operação. Local Celery/WSGI/ASGI requer development explícito; manage.py mantém fluxo local.

`check --deploy` foi executado com production, valores exclusivamente sintéticos, DB/cache/broker de porta 1 e sem conexão/provider, sem ativar artificialmente SSL/HSTS. **Duas warnings reais: security.W004 e security.W008**, não resolvidas nem silenciadas. Outros checks de configuração não comprovam infraestrutura instalada. [Log anterior](bk-021-evidence/deploy-check.txt), [check final com production explícito](bk-021-evidence/d14-20261128/final-checks/deploy-check.txt).

## 21. Dependências externas

Container local de pgvector existente `clarus-bk012-postgres` foi iniciado após Docker Desktop e usado somente com novos DBs `clarus_bk021*` e `clarus_f07_bk021_canonical`; demais serviços/worktrees foram preservados. Uma sonda inicial em PostgreSQL local 5432 consultou versão/extensão disponível, sem dados institucionais; não foi usado para testes. Redis e cluster de avaliação desta rodada são próprios/efêmeros. Nenhuma chamada de SMTP/provider institucional/pago foi feita.

Na D-14 foram criados `clarus-bk021-d14-postgres` (55472) e `clarus-bk021-d14-redis` (55471), ambos dedicados, com IDs/labels registrados e auto-remove. Foram encerrados após os testes e a recuperação; também foram removidos somente os dois bancos temporários D-14 explicitamente identificados. Containers anteriores BK-021 já haviam sido removidos conforme [registro anterior](bk-021-evidence/containers-cleanup.txt). O servidor preexistente `clarus-bk012-postgres`, seu ambiente original e os bancos preexistentes de outros trabalhos/rodadas foram preservados. [Inventário final de cleanup](bk-021-evidence/d14-20261128/final-resources-cleanup.json). Infraestrutura de produção continua UNVERIFIED.

## 22. Riscos residuais

- Respostas/extração de prompts por LLM são comportamentais; fake não comprova recusa de modelo real.
- Bearers Widget (24h), integração (1h) e DRF sem expiry podem sofrer replay; DRF é claro no banco.
- Cotas são aproximadas, dependem de Redis/topologia; restart/eviction/distribuição de ataques afetam disponibilidade/contagem. Abuso de Widget público pode esgotar a cota comum e bloquear temporariamente Chat/integração.
- Parser/ZIP/PDF continuam exigindo limites de processo, memória/CPU/timeouts; não há sandbox universal.
- Nomes documentais publicados podem revelar informações; members leem todos os docs próprios por política.
- TLS/HSTS/proxy/CSRF/rede Admin/backups/secrets/log retention exigem verificação operacional.
- SH-12 permanece sem throttle pré-auth no exchange, conforme autorização.
- READY legados só têm texto/chunks conhecidos na indexação direta: reprocessar fontes pré-BK-021 para aplicar guardas de PDF/ZIP antes de reindexar no rollout; acervo real não foi auditado.
- Artefatos com hash fixo exigem checkout LF canônico; o checkout Windows original continua com seu CRLF preexistente.

## 23. Compatibilidade

Mantidos endpoints, serialização, RBAC, token schemes, TTLs, document_name, DRF auth, defaults locais manage.py, escopo institucional, propriedade de Conversations e RAG. Rejeições novas autorizadas: Admin 429; cota institucional 429; criação Widget e list/retrieve integração 429; FAILED/content_too_large; falha explícita de configuração production inválida/ausente. Nenhuma nova migração/dependência.

## 24. Arquivos modificados por feature

| Grupo | Arquivos principais |
|---|---|
| F04 | tests/test_security_adversarial.py; reutilização de fixtures/fakes existentes |
| F01 | config/admin_apps.py, admin_site.py, settings/base.py, production.py, wsgi.py, asgi.py, celery.py; accounts/admin.py, forms.py; tests/test_security_admin.py |
| F02 | documents/limits.py, processing.py, indexing.py, management/commands/index_documents.py; tests/test_security_documents.py. chunking.py restaurado integralmente à base na retomada |
| F03 | config/rates.py, throttling.py, settings/base.py/production.py; conversations/turns.py; widget/throttling.py/views.py; integrations/views.py; tests/test_security_abuse.py, test_security_cache_integration.py; fixtures de produção api_settings/jobs/admin/embeddings/web |
| F05 | .env.example; README; docs/security.md, widget.md, integrations.md; settings/production.py; tests/test_security_deployment.py |
| D-14 | tests/bk021_capture_contract.py; fixtures/bk021_capture_v1.json; test_bk021_capture_contract.py; ajuste pontual de test_evaluation_phase_ef06_sut.py. ef06_support.py e registry runtime inalterados |
| Validação/relatório | tests/run_bk021_mutations.py; este relatório; docs/bk-021-evidence/* |

Manifesto final exato: [inventário Git final](bk-021-evidence/d14-20261128/final-git.json). Arquivos compartilhados entre features foram incrementados na ordem aprovada; não houve mudança em models/serializers nem providers de produção.

## 25. Critérios de aceite AC-01–AC-41

| Critério | Estado/evidência |
|---|---|
| AC-01 Ordem | Atendido — F04 → F01 → F02 → F03 → F05, logs por etapa |
| AC-02 Baseline | Atendido — 16 verdes e 7 vermelhos reais registrados antes de F01 |
| AC-03 RBAC | Atendido — Permissões admin/member/outsider e regressões existentes |
| AC-04 Tenant isolation | Atendido — IDs estrangeiros reais, SQL e APIs |
| AC-05 Retrieval | Atendido — Chat/Widget/integração com captura de chunks e input |
| AC-06 Conversations | Atendido — Ownership, admin sem override, matriz 4×4 |
| AC-07 Widget | Atendido — Allowlist/CSP preservadas e auth independente |
| AC-08 Sessões | Atendido — Token opaco e TTL 24h testados |
| AC-09 Documents | Atendido — Leitura/download por member em Assistants próprios distintos |
| AC-10 Fontes | Atendido — document_name mantido nos três canais |
| AC-11 Integração | Atendido — Schemes existentes, 1h e revogação preservados |
| AC-12 DRF tokens | Atendido — Troca/desabilitação de senha pelo formulário real revoga token |
| AC-13 Admin throttle | Atendido — IP + conta, janela, proxy, CSRF, login legítimo |
| AC-14 Deploy | Atendido — Defaults production; configuração obrigatória inválida/ausente falha |
| AC-15 Desenvolvimento | Atendido — Seleção development explícita e manage.py preservados |
| AC-16 Caracteres | Atendido — 2.000.000 inclusivos, Unicode, raw e normalizado |
| AC-17 PDF | Atendido — 500 páginas inclusivas, antes de extração |
| AC-18 Chunks | Atendido — 1.500 inclusivos, antes de embeddings |
| AC-19 Expansão | Atendido — ZIP/decoder guards proporcionais; limites universais não alegados |
| AC-20 Embeddings | Atendido — Zero chamadas em cada excesso testado |
| AC-21 Ciclo de vida | Atendido — Status, idempotência, retry e fences/swap concorrente |
| AC-22 Teto IA | Atendido — Uma janela institucional nos três canais |
| AC-23 Assistants | Atendido — Mudar Assistant não cria outra cota |
| AC-24 Configuração | Atendido — Produção exige taxa positiva explícita; valor de negócio pendente |
| AC-25 Provider | Atendido — Fake demonstra zero novas chamadas depois de rejeição |
| AC-26 Concorrência | Atendido — Corrida reproduzida e limitação documentada |
| AC-27 Widget sessions | Atendido — Bucket por Assistant adicional ao de IP |
| AC-28 Integrações | Atendido — List/retrieve/HEAD e Message history compartilham read throttle |
| AC-29 Respostas | Atendido — 429/Retry-After padrão; erro documental content_too_large |
| AC-30 OpenAI | Atendido — store=False inspecionado e mutação detectada |
| AC-31 Prompt injection | Atendido — Escopo/escaping/instruções/fontes determinísticos |
| AC-32 system_prompt | Atendido — API member oculta; não há promessa de sigilo absoluto |
| AC-33 Logs | Atendido — Sem logging sensível novo; política operacional documentada |
| AC-34 Documentação | Atendido — D-01–D-14, contratos versionados e riscos documentados |
| AC-35 Deployment | Atendido — Redis, proxy, TLS/HSTS, CSRF, Admin e check --deploy documentados |
| AC-36 Regressões | Atendido na infraestrutura disponível — global 4845 passed, sem falhas/erros; 65 skips cobertos separadamente e 1 symlink bloqueado pelo host, documentado |
| AC-37 Evidências | Atendido — AT-01–AT-05 e controles positivos reproduzíveis |
| AC-38 Findings | Atendido — SH-01–SH-14 individualmente classificados |
| AC-39 Escopo | Atendido — Sem dependência, arquitetura, billing ou autenticação nova |
| AC-40 Git | Atendido — Mesmo HEAD; staging vazio; sem operações de publicação/histórico |
| AC-41 Encerramento | Atendido — D-14 aprovada/implementada, global concluída, evidências reconciliadas e entrega pronta para revisão independente; sem aprovação de produção |

## 26. Validações estáticas

| Comando | Resultado final real |
|---|---|
| ruff check . | All checks passed!; exit 0 |
| ruff format --check . | 471 files already formatted; exit 0 |
| manage.py check, settings test explícito | System check identified no issues (0 silenced); exit 0 |
| manage.py makemigrations --check --dry-run | No changes detected; exit 0 |
| manage.py check --deploy, production explícito | W004/W008; 2 issues, 0 silenced; exit 0; infraestrutura pendente |
| git diff --check | Passed, exit 0; [registro final](bk-021-evidence/d14-20261128/final-git-diff-check.txt) |

Os checks finais foram repetidos após recuperar a global concluída, sem repetir suítes aprovadas ou alterar código: [resumo](bk-021-evidence/d14-20261128/final-checks/checks.json) e logs individuais no mesmo diretório. Produção foi selecionada explicitamente, com configuração sintética e sem conexão/provider, preservando os avisos de infraestrutura.

Na primeira tentativa D-14, Ruff não executou por ausência do binário Scripts/ruff.exe na cópia privada; os [logs dessa falha de ambiente](bk-021-evidence/d14-20261128/static-initial-missing-ruff/) foram preservados. O mesmo executável original foi copiado byte a byte, com [hash registrado](bk-021-evidence/d14-20261128/ruff-binary-copy.json), e os checks posteriores passaram. Nenhum requisito de lint foi relaxado.

Verificações intermediárias antigas apontaram uma linha para formato em production.py e EOFs extras em suplementos de documentação; os arquivos foram corrigidos, sem relaxar os checks. Nenhum warning de deploy foi declarado resolvido sem prova.

## 27. Git final e auditoria de 30 perguntas

Branch: `feat/bk-021-security-hardening`; HEAD: `fcddd912a561fbf76ceaf1c25970c4b4c91d4db4`; staging: vazio. Comparação main/HEAD e status completo: [inventário Git final](bk-021-evidence/d14-20261128/final-git.json). Nenhum trabalho preexistente foi perdido.

| # | Pergunta | Resposta/evidência |
|---|---|---|
| 1 | Member perdeu acesso documental próprio? | Não nos testes; leitura e download entre Assistants próprios mantidos (D-04). |
| 2 | Admin ganhou acesso a Conversation privada alheia? | Não; continua 404 quando o canal aceita a credencial, sem mensagens expostas. |
| 3 | Token Widget autentica APIs administrativas? | Não; esquemas/tipos separados, 401 nos testes. |
| 4 | Integração aceita Institution arbitrária? | Não; payload extra rejeitado; escopo vem da credencial/sessão verificada. |
| 5 | Chunk de outro Assistant entrou no contexto? | Não nos três canais; captura SQL/input e mutação demonstram sensibilidade. |
| 6 | Chunk de outra Institution entrou no contexto? | Não nos três canais; marcadores estrangeiros reais presentes no banco foram excluídos. |
| 7 | Allowlist do Widget foi alterada? | Não; os dados e a política de frame-ancestors foram preservados. |
| 8 | Validade Widget mudou? | Não; permanece 24 horas. |
| 9 | document_name foi removido? | Não; permanece nas fontes, com risco documentado. |
| 10 | Token DRF anterior continua após senha Admin? | Não após mudança bem-sucedida; autenticação anterior 200, posterior 401. |
| 11 | Admin login real ficou sem throttle? | Não no único AdminSite roteado; a subclasse protege login e CSRF, incluindo variações testadas. |
| 12 | Entrypoints caem silenciosamente em development? | Não por default; usam production. Seleção explícita incorreta pelo operador permanece risco de configuração. |
| 13 | Fluxo local foi quebrado? | Não nos controles development/Chat existentes. O CRLF de artefato Unicode preexistente foi distinguido da implementação. |
| 14 | Documento acima dos limites gera embeddings? | Não nos cenários de processamento/reprocessamento e reindexação de texto/chunks testados; arquivos institucionais históricos reais não foram auditados. |
| 15 | DOCX expande sem controle proporcional? | Não; preflight de metadados e expansão real antes do XML. Isso não equivale a sandbox universal. |
| 16 | Trocar Assistant contorna cota? | Não; bucket é Institution e a mutação por Assistant foi detectada. |
| 17 | Trocar canal contorna cota? | Não; os três canais consomem a mesma janela. |
| 18 | Cliente escolhe bucket institucional? | Não; vem da Conversation autorizada. Campos extras não mudam o contexto. |
| 19 | Cota production pode faltar como se ativa? | Não; ausência/inválido aborta configuração. Ausência local é explicitamente desabilitada. |
| 20 | Widget criação ficou sem limite por Assistant? | Não; IP e Assistant são limitados independentemente. |
| 21 | Leituras da integração ficaram sem throttle? | Não; list/retrieve/HEAD usam MessageReadThrottle, com autenticação e ownership. |
| 22 | Provider é chamado após rejeição? | Não nos testes de limites sequenciais/documentais; race de admissão concorrente foi demonstrada e documentada. |
| 23 | store=False foi removido? | Não; parâmetro preservado e mutação detectada. |
| 24 | Logs ganharam tokens/respostas/documentos? | Não no código de aplicação. Evidências de testes podem conter apenas valores sintéticos de fixtures. |
| 25 | Novo billing foi criado? | Não; apenas cache de admissão, sem ledger financeiro/créditos. |
| 26 | Decisão não aprovada foi introduzida? | Não; D-14 foi explicitamente aprovada; janelas/caps técnicos identificados, sem cota de negócio arbitrária de produção. |
| 27 | Algum teste foi enfraquecido? | Não; erros de fixture foram corrigidos conforme contratos existentes, com logs anteriores preservados. |
| 28 | Regressão foi omitida? | Não; falhas globais anteriores preservadas, A/B corrigidos, timeout EF02 reproduzido/mitigado por ambiente e EF06 resolvido pela D-14 aprovada; global definitiva sem falhas (§27.2). |
| 29 | Dependência production declarada configurada sem prova? | Não; testes locais/sintéticos e W004/W008 são separados de infraestrutura UNVERIFIED. |
| 30 | Mudança fora do BK-021? | Não; alterações são controles autorizados, testes, fixtures de configuração, documentação e evidências. Artefato Unicode original não foi alterado. |

## 27.1. Registro histórico da parada anterior à D-14

**Esta seção registra o checkpoint anterior, não o status final. A decisão foi posteriormente aprovada como D-14, implementada e validada conforme §27.2. As falhas e pendências abaixo são mantidas para rastreabilidade.**

A retomada iniciou na branch `feat/bk-021-security-hardening`, mesmo HEAD/base `fcddd912a561fbf76ceaf1c25970c4b4c91d4db4`, com implementação e evidências anteriores não commitadas e staging vazio. Nada foi reiniciado ou transferido para main. O [baseline da retomada](bk-021-evidence/resume-20261128/git-baseline.json) registra status, staging e hashes antes dos novos ajustes.

### A — Dependência incompatível do scorer

Restaurado `chunking.py` exatamente ao blob HEAD/LF, sem novo parâmetro nem dependência de `.limits`. `check_chunks` permanece no módulo de limites, chamado por processing e indexing antes de READY/dispatch/embeddings. Mantidos os limites independentes de 2M caracteres, 500 páginas e 1.500 chunks, rejeição content_too_large, fences e invalidação transacional. Não se ampliou LOCAL_FILES nem se alterou o scorer. O hash do chunker volta a coincidir também com o pin EF06.

Os [20 arquivos do scorer isolado](bk-021-evidence/resume-20261128/snapshot-integrity-before-ef06.json) correspondem à base, e nenhum arquivo do overlay mudou durante os testes. A [seleção EF02/EF03/EF05](bk-021-evidence/resume-20261128/historical-scorer.txt) teve **42 passed / 1 failed**: todos os 32 goldens EF02, os controles operacionais/sanitização selecionados, dois testes EF03 e dois EF05 positivos passaram. Isso corrige a falha de import/preparação, sem declarar execução integral de EF02–EF05.

O caso `test_prohibited_module_is_detected[openai]` retornou `timeout` em vez de `operational_boundary_violated`. A [repetição isolada](bk-021-evidence/resume-20261128/ef02-openai-repeat.txt) falhou da mesma forma. O [controle na base intacta, sem overlay](bk-021-evidence/resume-20261128/ef02-openai-pristine-base.txt) também falhou com esse timeout. Portanto a falha não depende das alterações BK-021; sua causa ambiental específica não foi determinada nem resolvida. Não houve chamada à API OpenAI, mudança de timeout ou enfraquecimento da asserção. A falha continua registrada como pendência para a global.

[Regressão documental completa da seleção F02](bk-021-evidence/resume-20261128/document-protection.txt): **240 passed**, incluindo proteção documental, processamento/API/concorrência, arquivos, chunking e indexação. Casos excessivos continuam com zero embeddings. A diferença para os 238 anteriores inclui testes adicionados nas auditorias anteriores ao checkpoint; os números não são somados como testes únicos.

### B — Contrato de taxas

A expectativa exata de `test_default_rates_and_scopes` passou a incluir `admin_login_account=5/min`, `admin_login_ip=5/min` e `widget_sessions_assistant=300/hour`. Todas as taxas anteriores e a igualdade do dicionário foram preservadas. [Arquivo completo](bk-021-evidence/resume-20261128/default-throttling.txt): **6 passed**.

### C — Ambiente EF06 e incompatibilidade real

O primeiro worktree novo tinha checkout LF e gitdir WSL correto, mas [a leitura cat-file --batch excedeu 30 s](bk-021-evidence/resume-20261128/ef06-contract-gate.txt) no banco de objetos do OneDrive. Nenhum teste de identidade foi atingido nessa execução. Uma tentativa posterior no diretório incorreto também não chegou ao teste; [log de erro do executor](bk-021-evidence/resume-20261128/ef06-wrong-cwd-harness.txt), não contado como detecção.

Para remover a dependência do acesso lento ao OneDrive, foi criada uma cópia bare temporária do banco Git fora dele e compactados os objetos somente nessa cópia, sem alterar nenhum commit/ref do repositório original. Novo worktree LF usou essa cópia. Seus **393 arquivos Python** eram idênticos aos do snapshot testado ([manifesto](bk-021-evidence/resume-20261128/packed-environment.json)). Helpers, pins e timeout originais permaneceram intactos.

[Execução válida EF06](bk-021-evidence/resume-20261128/ef06-contract-gate-packed.txt): **1 passed / 1 failed** em 16 s:

- `test_registered_source_invariance`: passou para os três produtores imutáveis registrados.
- `test_current_capture_inventory_still_matches`: falhou em `protected blob changed: backend/apps/documents/indexing.py`.

A inspeção somente de leitura após a falha demonstrou a relação causal ([hashes e dependências](bk-021-evidence/resume-20261128/ef06-causal-analysis.json), [diff dos arquivos afetados](bk-021-evidence/resume-20261128/affected-source-diff.patch)):

| Arquivo protegido diferente | Mudança BK-021 responsável |
|---|---|
| documents/indexing.py | Rejeição de texto/chunks excessivos antes de embeddings e invalidação transacional com fence |
| documents/processing.py | Limites de extração, páginas, expansão e chunks |
| config/celery.py | Default production em vez de development |
| config/settings/base.py | Novos escopos/taxas e configuração do teto institucional |

O fechamento transitivo atual também inclui `documents/limits.py` e `config/rates.py`, ausentes do inventário congelado. Não há dependência histórica removida. A falha não é um erro de fixture nem apenas de CRLF. `chunking.py` já coincide com o pin original.

**Finalidade do contrato:** `ef06_support.py` protege um inventário estático independente, com 40 pins mais o comando misto e fechamento transitivo das raízes de captura. A prova garante invariância finita das fontes dos três produtores BK-020; não é identidade de runtime do SUT. Somente adições conhecidas do comando de comparação são projetadas/excluídas, também com blobs fixados. O teste do checkout atual exige as mesmas fontes históricas, condição que os novos controles de segurança legitimamente deixaram de satisfazer. O scorer isolado tem identidade própria e não deve ser confundido com essa captura. A registry runtime `reevaluation.PRODUCERS` continua restrita aos três commits originais.

**Alternativas apresentadas naquele checkpoint, antes da aprovação D-14:**

1. **Recomendação — contrato de captura BK-021 versionado:** manter integralmente os pins e a prova dos três produtores BK-020; adicionar inventário/fechamento e guardas próprios para o código BK-021. Revisar explicitamente o teste de checkout atual para validar o contrato correspondente à versão, sem atribuir ao novo código a identidade histórica. Não registrar o HEAD atual como produtor imutável: um eventual novo produtor dependerá da revisão e organização posterior dos commits. Impacto: mudança autorizada e rastreável do contrato de teste, novas provas de sensibilidade e validação global; não relaxa os controles de segurança nem os produtores históricos.
2. **Separar operacionalmente a captura histórica:** manter a captura BK-020 somente em checkout/ambiente imutável e executar o runtime BK-021 como implementação diferente, sem elegibilidade automática para a identidade/registry anterior. Exige decisão explícita sobre a fronteira e organização da validação de versões; o teste atual incompatível continua sendo falha até essa definição. Impacto: mais um ambiente/fluxo de validação, sem afirmar invariância do runtime atual.

Restaurar os quatro arquivos históricos removeria proteções aprovadas; atualizar hashes/snapshots automaticamente ou ocultar a falha não é solução autorizada. Naquela entrega, nenhuma alternativa havia sido aplicada e a ordem do usuário de parar foi cumprida. Posteriormente, o usuário aprovou explicitamente a alternativa 1 como **D-14**; a execução foi retomada sem alterar os pins históricos.

### Validação e recursos registrados naquele checkpoint

Segurança integrada posterior aos ajustes, 14 mutações repetidas, suíte histórica completa e nova global: **NOT RUN naquele checkpoint — aguardava decisão EF06**. Essas pendências foram posteriormente encerradas pela D-14 e pelo ambiente privado, sem alterar o contrato do teste. Os requisitos então definidos para a global eram checkout LF, namespace DB compatível `clarus_f07_bk021_*`, overlay final completo/hashes antes de iniciar, logs novos e nenhum arquivo alterado ou suíte concorrente. Foram cumpridos na rodada D-14. Os resultados especializados e de segurança anteriores continuam identificados como checkpoint, sem aprovação retroativa.

Ruff check, Ruff format (469 arquivos), Django check e migrations check passaram antes da parada ([resumo](bk-021-evidence/resume-20261128/checks.json), logs individuais no mesmo diretório). Naquela parada não se repetiu check --deploy nem se iniciou nova global com contrato incompatível. Após D-14, ambos foram executados; W004/W008 continuam documentados nos checks finais.

O overlay exato testado foi [arquivado](bk-021-evidence/resume-20261128/tested-overlay.tar.gz), com 38 arquivos e [verificação SHA-256](bk-021-evidence/resume-20261128/archive-integrity.json), além do commit-base e manifestos para reprodução. Foram removidos somente os três worktrees, a cópia bare e os runners temporários comprovadamente criados nesta retomada, depois dessa preservação ([inventário de limpeza](bk-021-evidence/resume-20261128/resources-cleanup.json)). Nenhum worktree BK-020 ou serviço preexistente foi removido. Naquela entrega, o worktree canonical BK-021 ficou identificado para limpeza posterior e não havia novo container. O cleanup final dessa pasta e dos recursos D-14 está registrado no §27.2.

O [Git final](bk-021-evidence/resume-20261128/git-final.json) registra branch, HEAD/main, status/staging, arquivos e hashes; o [diff check final](bk-021-evidence/resume-20261128/git-diff-check.txt) registra o resultado. Naquele checkpoint a entrega completa ainda dependia da decisão; o fechamento posterior está no §27.2. A classificação SH-01–SH-14 e os riscos de produção dos §§9/20/22 não foram ampliados nem omitidos.

## 27.2. Fechamento D-14 e recuperação final da global

### Contrato versionado e preservação histórica

D-14 foi aprovada explicitamente pelo usuário após a parada do §27.1. Implementado somente o necessário para distinguir os contratos:

- `tests/ef06_support.py`: **40 pins históricos preservados**, mesmos inventários, blobs do comando misto e fechamento; os três produtores Git continuam validados contra seus próprios artefatos imutáveis.
- `tests/fixtures/bk021_capture_v1.json`: novo inventário explícito de **43 arquivos**, versão `clarus.capture-source/bk-021/1`, três raízes e hashes SHA-256 das fontes normalizadas LF.
- `tests/bk021_capture_contract.py`: lê somente esse manifesto fixo e verifica seu checksum independente **0617a5177431b13f0891c05b36276b6eda9b05d199928fdac7569b022408d1fb**, as fontes e o fechamento transitivo. Sem regeneração de hashes, fallback de versão ou aceitação genérica.
- `test_current_capture_inventory_still_matches`: passou a exigir o contrato corrente aprovado. O teste independente de invariância dos produtores históricos continua exigindo o contrato BK-020 original; divergência de fonte não virou skip ou sucesso incondicional.
- `test_bk021_capture_contract.py`: alterações de cada arquivo, ausências, adulteração de manifesto, versões desconhecidas e dependência nova omitida são rejeitadas. O código corrente também é explicitamente recusado pelo contrato histórico, sem atribuir-lhe a identidade antiga.

A registry runtime `reevaluation.PRODUCERS` continua com os três commits originais. Não foi adicionado o HEAD atual, ainda sem commit de implementação. A captura é **estática e test-only**, cobre o fechamento de captura declarado e não todos os módulos da aplicação. Não comprova runtime identity, revisão humana, aprovação institucional, comparabilidade metodológica ou elegibilidade de produção. Gates BK-020 de proveniência e comparação permaneceram intactos. [Manifesto do contrato](../backend/tests/fixtures/bk021_capture_v1.json), [guard](../backend/tests/bk021_capture_contract.py), [testes de sensibilidade](../backend/tests/test_bk021_capture_contract.py).

### Ambiente, timeout EF02 e resultados efetivos

A falha EF02 `[openai]` ocorreu por timeout e foi reproduzida na base intacta no §27.1; não foi tratada como regressão BK-021 nem eliminada alterando requisitos. Para a rodada definitiva, foi criada uma cópia privada das mesmas dependências fora do OneDrive, com o mesmo Python 3.13.15, inventário de versões idêntico e cinco módulos amostrados comparados byte a byte ([registro](bk-021-evidence/d14-20261128/environment-copy.json)). Também se usou cópia Git temporária compactada fora do OneDrive e checkout LF. O caso voltou a passar no teste específico e na global. Não se aumentaram timeouts, atualizaram pacotes/pins ou realizaram instalações de rede.

| Execução após D-14 | Resultado e evidência |
|---|---|
| Contratos, EF06 completo e caso EF02 `[openai]` | [195 passed](bk-021-evidence/d14-20261128/contracts.txt) |
| Seleção histórica EF02/EF03/EF05 com scorer real isolado | [13 passed](bk-021-evidence/d14-20261128/historical-affected.txt) |
| Documentos e segurança integrados | [343 passed](bk-021-evidence/d14-20261128/documents-and-security.txt), incluindo os 120 testes security e regressão F02 |
| Mutações BK-021 | [14/14 detectadas](bk-021-evidence/d14-20261128/mutations.json), todas com falha de asserção específica |
| PostgreSQL especializado | [65 passed](bk-021-evidence/d14-20261128/specialized-postgres.txt), sem skips |
| Redis dedicado | [2 passed / 1 deselected](bk-021-evidence/d14-20261128/redis-integration.txt) |
| JavaScript | [224 passed](bk-021-evidence/d14-20261128/javascript.txt) |
| Global definitiva | [4845 passed / 66 skipped / 2 deselected; zero falhas/erros](bk-021-evidence/d14-20261128/integrated-global.txt) |

EF02–EF06 foram incluídos integralmente na global, inclusive seus controles históricos de mutação. A única limitação de host nesse conjunto é o cenário EF04 de symlink indicado no resumo de skips, não silenciado. A duração real foi 4.888,21 s; as preparações EF04 de 36 reavaliações genuínas e seus controles de mutação explicam os maiores tempos, registrados em `--durations=20`. Não foram removidas, cacheadas artificialmente ou substituídas para acelerar a suíte.

### Retomada final sem reinício e integridade

A sessão atingiu limite de uso com a execução em andamento, mas o processo continuou e terminou às **07:16:09 UTC de 28/11/2026**. Na retomada final, antes de qualquer mudança ou nova execução, foram inspecionados processos, log, exit code, metadados, branch, worktrees e containers. Não havia pytest/scorers ativos; o log continha resumo final e exit 0. A verificação independente dos **595 arquivos** confirmou zero diferenças, ausências ou novos arquivos não cacheados e correspondência com o overlay da árvore principal. A global e as suítes aprovadas **não foram reiniciadas**. [Registro](bk-021-evidence/d14-20261128/final-recovery-integrity.json).

O [preflight](bk-021-evidence/d14-20261128/global-preflight.json), [overlay de 41 arquivos](bk-021-evidence/d14-20261128/source-overlay.json), [arquivo preservado](bk-021-evidence/d14-20261128/tested-overlay.tar.gz) e [snapshot completo](bk-021-evidence/d14-20261128/integrated-global-snapshot.json) identificam o código executado. O checksum do log concluído é **7a4a7c75bd3e12aeaea2a8e6cef515af8108b5b2f7f0f7bcd06c783d58b3f431**. Aplicação, testes e contrato não foram modificados após a global; apenas relatório/evidências e cleanup foram concluídos. A [conferência final de fontes e contratos](bk-021-evidence/d14-20261128/final-source-contract-alignment.json) confirma isso, incluindo os 40 pins históricos e o manifesto de 43 arquivos.

### Reprodução e cleanup

As fontes dos runners temporários foram preservadas como texto, sem execução automática: [runners da validação](bk-021-evidence/d14-20261128/reproduction/manifest.json), [inventário completo de runners retirados](bk-021-evidence/d14-20261128/retired-runners/manifest.json). Os comandos efetivamente executados e caminhos estão nos logs e metadados. Reprodução: criar checkout LF isolado na base registrada, aplicar e conferir o overlay arquivado, usar as mesmas dependências fora do OneDrive e PostgreSQL/pgvector de teste, selecionar `config.settings.test`, `PYTHON_DOTENV_DISABLED=1`, OpenAI vazio e namespace `clarus_f07_bk021_*`, e executar a global com os argumentos registrados. Não usar serviços institucionais nem rodar suítes concorrentes; executar os probes especializados em seus próprios Redis/cluster PostgreSQL com os guards originais.

Após preservar os resultados e confirmar ausência de testes ativos, foram removidos os dois containers dedicados, dois bancos temporários D-14, o worktree D-14, o worktree canônico BK-021 antigo, a cópia bare, a cópia privada das dependências e 22 runners temporários. Código e metadados relevantes dos recursos removidos estão arquivados. O cleanup encontrou uma leitura cp1252 de gitdir UTF-8 e uma remoção incompleta de metadados pelo Git Windows; ambas as tentativas foram registradas, e somente a entrada administrativa BK-021 comprovadamente própria foi removida via WSL, sem prune geral. [Inventário final](bk-021-evidence/d14-20261128/final-resources-cleanup.json), [registro de UTF-8](bk-021-evidence/d14-20261128/cleanup-initial-utf8-error.json), [falha inicial de remoção](bk-021-evidence/d14-20261128/cleanup-worktree-metadata-error.json), [remoção dos metadados residuais](bk-021-evidence/d14-20261128/canonical-metadata-cleanup.json).

Os blocos dos worktrees BK-020 foram comparados antes/depois e permaneceram idênticos. O container preexistente `clarus-bk012-postgres`, o venv original e bancos preexistentes foram preservados; não se inferiu autorização para removê-los por nome. Não há processos de teste ativos ou dependências pendentes nesses recursos retirados. Não foram criados commits nem modificada a identidade/coautoria Git.

### Pendências e limites da entrega

Sem regressão introduzida conhecida ou incompatibilidade D-14 pendente. Permanecem: cenário de symlink indisponível nesse host; validação real de TLS/HSTS, proxy/NUM_PROXIES, Redis e rede Admin; definição explícita da cota positiva de produção; backups/secrets, retenção de logs e políticas contratuais do provider. São limitações de host, produto/deployment e operação documentadas, não evidências fictícias de aprovação. SH-01–SH-14 e D-01–D-14 estão individualmente classificados nos §§9–10; a auditoria de 30 perguntas e os AC-01–AC-41 continuam explícitos.

## 28. Status final

**READY FOR INDEPENDENT REVIEW**

F04, F01, F02, F03 e F05 implementadas; D-14 aprovada e validada com contrato BK-021 independente. Global definitiva: **4.845 passed, 66 skipped, 2 deselected, zero falhas/erros, exit 0**. Os 595 arquivos do snapshot permaneceram idênticos. Os 65 skips PostgreSQL foram executados separadamente com sucesso, e o cenário de symlink indisponível no host está documentado. Mutações 14/14 detectadas, fluxos legítimos preservados, evidências anteriores mantidas e recursos temporários identificados limpos.

Nenhuma regressão introduzida conhecida permanece sem tratamento. O cenário de symlink, a infraestrutura real de produção, o valor institucional de IA e os riscos operacionais explicitados não são apresentados como resolvidos por esses testes locais. A árvore de desenvolvimento continua na branch dedicada, sem staging/commits, push, merge, rebase, PR ou coautoria de IA.

Este status significa implementação e evidências prontas para a **revisão técnica independente do Claude Code**. Não é aprovação do BK-021, atestação humana/institucional ou autorização para produção.
