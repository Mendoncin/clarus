> Registro histórico F07. A remediação R-01/R-02 de 2026-11-11 está no
> [relatório específico](bk-019-f07-r01-r02-remediation-report.md) e no runbook vigente.
> Os resultados anteriores não validam essa remediação.

# BK-019-F07 — Implementation Report

## 1. Executive Summary

Preparação técnica implementada para revisão independente: retirada das rotas v1,
preparação mensal multitenant, verificação PostgreSQL READ ONLY, cleanup com falhas
parciais, auditoria, recuperação determinística restrita, checkpoint/journal externos,
eventos e runbook. **Não existe produção.** Nenhuma infraestrutura operacional foi
configurada, nenhum deploy/cutover externo foi executado e nenhuma publicação foi
autorizada. O resultado final das execuções consta na seção 16 e em
[verification.json](bk-019-f07-verification.json).

## 2. Repository Baseline

Branch `feat/bk-019-product-analytcs`, HEAD `5ed9a21` confirmado. Os cinco commits
iniciais e todas as saídas Git exigidas estão no
[inventário inicial](bk-019-f07-initial-worktree.json). Havia somente a modificação
preexistente de `backend/apps/web/static/web/js/activation.js`; ela foi preservada
por hash dos bytes, inclusive line endings. Staging inicial vazio; nenhum commit,
stage, push, merge, PR, rebase, reset, clean ou descarte foi realizado.

## 3. Pre-analysis Reconciliation

A pré-análise integral F07, decisões individualizadas, matriz §22, critérios/riscos
e plano originais F07-A–H não foram encontrados no repositório, nos nomes locais
pesquisados ou nos artefatos disponíveis em `/tmp`. Não foram inventados. O briefing
vinculante foi usado como contrato disponível; F07-A–H seguem suas frentes expressas.

Foram confrontados: relatórios F05 (original, RR, structural/alignment), relatórios
F06, encerramento D10, patch proposto de retirada, runbooks F05/F06, documentação
Analytics/retention, releases/ledger e migrations efetivas. Não há artefato original
de backlog adicional cuja íntegra possa ser atestada só com esta inspeção. A
confrontação literal da §22, de seus IDs, de cada D individual e da âncora temporal
na pré-análise permanece pendente. A ausência não foi tratada como aprovação.

## 4. D-01–D-17 Matrix

A [matriz das decisões](bk-019-f07-decisions.md) registra todos os 17 IDs do briefing,
requisito por grupo de autoridade, implementação, evidência e limitação. Não atribui
arbitrariamente uma decisão específica a cada número sem o relatório original.

| Contrato aprovado disponível | Implementação | Validação / estado |
| --- | --- | --- |
| D-01–D-04 | Retirada v1, sem resolver/flag; recursos v2 preservados; forward fix | Rotas reais, métodos, OpenAPI, sessão/histórico/Feedback; cutover externo pendente |
| D-05–D-09 | Todas/inativas; UTC; próxima coorte; READ ONLY; retry/concorrência; cleanup-only; eventos | PostgreSQL real descartável; scheduler/monitor não instalados |
| D-10–D-13 | Publicação manual; auditoria; material protegido; recuperação exata; checkpoint/journal | Testes sem redraw/refund/recharge; armazenamento externo real pendente |
| D-14–D-17 | 0015–0017 preservadas; riscos, medições e procedimentos | Migrations descartáveis e regressões; capacidade/risco real para staging/F08 |

## 5. F07-A — BK-016 v1

Removidos o registro `integration/conversations` do router e o path
`integration/sessions/` do URLconf montado. Assim, lista/create/detail/messages/
Feedback v1 e variantes sem slash não resolvem, independentemente de autenticação.
OpenAPI não anuncia consumo v1. Nenhum adapter inteiro→UUID, redirect, flag de
reativação, mudança de PK ou exclusão de dados foi introduzido.

Autenticação, credentials, sessions, throttles e implementação interna comum foram
preservados. V2 mantém UUIDs públicos, `external_user_id`, ownership institucional/
Integration/identidade, históricos e Feedback. Regressões antigas foram migradas
para testar a única superfície pública suportada; os testes de retirada F06 agora
exercitam o URLconf real, não um ensaio de URLconf alternativo.

A inspeção do código/documentação/artefatos não identificou consumidor externo real
confirmado que impeça a retirada autorizada. O inventário F06 vazio era histórico,
não foi reutilizado como resultado atual. A tentativa adicional de inventário
read-only recusou conexão porque a configuração local não satisfez a whitelist de
loopback/porta do ambiente de ensaio; nenhum dado ou segredo foi acessado. Não se
conclui inexistência de consumidores em ambientes inacessíveis. Se surgirem, bloquear
o rollout afetado; não reabrir v1. Ausência de rota local não atesta ingresso externo.

## 6. F07-B — Monthly Preparation

`prepare_thematic_retention` mantém `--institution ID --cohort YYYY-MM` e acrescenta
`--all-institutions`, `--next-cohort` e `--verify`. Seletores são exclusivos e
obrigatórios, inclusive em chamadas programáticas. Todos os tenants, inclusive
inativos/sem tráfego, recebem tratamento uniforme sem consulta a eventos privados.

Usa calendário e relógio monotônico F05. Cada tenant confirma transação própria;
falhas locais são sanitizadas e outras instituições continuam. Repetição preserva
prepared_at/deadlines, unicidade e estados existentes; concorrência usa locks reais.
Verify executa SELECTs sob READ ONLY/REPEATABLE READ, sem criar cobertura, escopos ou
evidência. Um teste injeta INSERT e verifica a recusa pelo próprio PostgreSQL.

D é o prazo F05 comprovado: início UTC da coorte consumidora. D−10/D−5/D−2 são marcos
antecipados desse prazo; não se confundem com o mês de evento que pode atravessar W.
A correspondência literal com a pré-análise ausente está pendente. No instante de D
já é proibido preparar aquela coorte. Falhas geram exit 1; futuras coortes válidas
continuam preparáveis sem reabrir as perdidas. Não houve scheduler instalado.

## 7. F07-C — Cleanup

Scheduler futuro deve usar exclusivamente `analytics_monthly --cleanup-only`.
Combinação com `--month` é recusada. O modo não chama publicação v4/v5 nem preparo.
O serviço mantém a transação comprovada de retenção por escopo e a ordem de locks
F05; a opção interna de continuação é usada pelo comando sem transformar falhas em
sucesso global. Configuração/histórico divergente pode interromper globalmente;
erros de escopos independentes continuam com rollback local, contagens de commits,
resumo parcial/falho e exit 1. Nenhum snapshot, orçamento ou contrato HIGH F05 é
relaxado. Caminhos legados internos continuam propagando falhas como antes.

## 8. F07-D — Ledger Audit

`audit_analytics_ledger` é read-only por padrão. Sem `--local-only`, compara também
checkpoint e journal independentes. Reporta custos/perfis/famílias/mês, teto,
unicidade, vínculos e ausência de snapshots, incompatibilidade determinística,
legacy desconhecido, triggers append-only e divergência externa. Não corrige nada.
`--export-candidate` cria arquivo novo com hashes/metadados, sem material protegido
ou conteúdo privado; não sobrescreve nem instala âncora.

Auditoria global reporta toda a instalação. Writers validam integridade local do
tenant alvo e evidência global externa, preservando processamento independente
quando não há divergência global. Ausência de FK quebrada ou coerência interna
não atesta atualidade após rollback coerente. O audit não identifica sozinho
qualquer ação de um DBA capaz de adulterar todas as evidências.

## 9. Snapshot Recovery

`recover_analytics_snapshot --institution ID --month YYYY-MM --family H|F|T` só
reconstrói release contabilizada, células íntegras, W=7 e metadados originais
externamente autenticados. Reproduz payload, versão e timestamp originais;
verificadores históricos H/F são explicitamente limitados. Snapshot íntegro existente
é idempotente; divergente não é sobrescrito. Sem ruído, inputs privados, nova release,
refund, cobrança duplicada ou alteração de orçamento/ledger. Períodos não publicados,
células ausentes e contratos desconhecidos falham. Snapshot v4 perdido é
irrecuperável nesse caminho porque não existe vetor protegido suficiente.

## 10. External Integrity Anchor

Contrato `clarus.ledger-anchor.v1` com hash do ledger, digests de releases, identidade
do journal e evidência original de snapshots. Arquivo e pin SHA256 precisam vir de
autoridade fora do banco, com governança de atualidade/ambiente/anti-replay.
Não existe `--reconcile --yes`, flag de banco ou confirmação autodeclarada.

Para fechar a janela entre sorteio/commit e avanço externo do checkpoint, o journal
`clarus.release-journal.v1` registra e fsynca intenção antes do ruído. Intenção sem
release no banco, arquivo ausente/truncado, ID divergente ou replay bloqueiam novas
publicações. Uma tentativa abortada pode queimar conservadoramente o período e
bloquear toda nova publicação; não existe clear/override. Checkpoint, journal e seus
pins nunca podem retroceder junto com o banco. Sem armazenamento independente
comprovado, manter gates fechados. Arquivos temporários de teste não são backup real.

## 11. F07-E — Observability

Eventos JSONL `clarus.operations.v1`: operação, run_id aleatório, timestamp UTC/Z,
período, estado, duração monotônica e totais/motivos agregados. Started e final
completed/partial/failed compõem heartbeat; exit code faz parte do contrato. Falhas
de configuração, retenção/integridade, infraestrutura e concorrência são distintas.
Comandos não imprimem exceções, SQL parametrizado, perguntas, Feedback, credentials,
identidades, IDs privados, células ou ruído. Saídas textuais antigas são mantidas.

[Runbook](bk-019-f07-operations-runbook.md) define consumo pelo futuro monitor,
falta de heartbeat, prazo perdido, ledger divergente e restore não reconciliado.
Detector de ausência, destinatários, SLAs e entrega de alertas dependem da
infraestrutura futura; nenhum canal foi inventado/configurado.

## 12. F07-F — Deployment Runbook

Entregue procedimento de preflight, ordem migrations/backend/frontend/estáticos,
cache, v1/v2, backup/checkpoint/journal, scheduler posterior e postflight. Explica
expand/backfill/contract 0015–0017, lotes de 1000, locks, escrita concorrente, NULL,
colisão, falha intermediária, retomada, índices/timeouts e medição em clone.
Nenhuma migration foi alterada e nenhum resultado de performance representativa
foi fabricado. Stop conditions cobrem ledger, integridade UUID/isolamento, gates,
retenção, consumidor externo confirmado e retorno de código vulnerável.

Mínimo para servir tráfego depois do corte: árvore F07 revisada com UUID F06 e
migrations completas; `5ed9a21` isoladamente ainda monta v1 e não serve como rollback
aprovado após o corte. Commit exato será fixado pelo revisor. Preferir correção para
frente ou indisponibilidade segura; preservar UUIDs, sessões, dados e ledger.

## 13. F07-G — Adversarial Matrix

[Matriz provisória Markdown](bk-019-f07-adversarial-matrix.md) e
[JSON detalhado](bk-019-f07-adversarial-matrix.json) registram ameaça, pré-condição,
componente, propriedade, teste existente/novo, resultado, evidência e limitação por
cenário. IDs `P-F07-*` são locais; campo de ID original §22 é explicitamente null.
Não se afirma reconciliação com identificadores ou critérios originais ausentes.
Casos de infraestrutura/humano permanecem não executados.

## 14. F07-H — Documentation

Consolidados runbook, decisões por grupo, matriz, inventário inicial e evidência
atual. README, API e integrations apontam para F07. Runbooks F05/F06 receberam aviso
de precedência histórica, preservando seu conteúdo técnico e relatórios históricos.
A documentação distingue código/testes de infraestrutura/operação/deploy/publicação.

## 15. Files Changed

Inventário final discriminado no `git.status` de [verification.json](bk-019-f07-verification.json).

- A: URLconf/views internos, documentação de integração/OpenAPI e regressões v2.
- B: comando prepare e novos testes operacionais.
- C: monthly/analytics_monthly e regressão do resumo de falhas.
- D: ledger_integrity, publication_journal, comandos audit/recover, pontos de guarda
  nos writers e testes F07; fixtures externas downstream explicitamente sintéticas.
- E: operational_events e instrumentação dos comandos.
- F/G/H: runbook, matrizes, relatório, inventário/evidências e launcher isolado F07.
- `activation.js`: alteração anterior, não produzida pela F07 e preservada em bytes.

## 16. Tests

Resultados atuais e comandos completos são gerados em
[verification.json](bk-019-f07-verification.json). O launcher F07 utiliza somente bases
`clarus_f07*`/`test_clarus_f07*` no container pgvector dedicado em loopback 55432;
os baselines iniciais usaram as novas bases isoladas `clarus_f06_f07`/`test_clarus_f06_f07`
pelo launcher F06 existente (também foi criado o namespace descartável `clarus_f06_f07full`);
obtém credenciais sem imprimi-las e zera a chave OpenAI. Fixtures proíbem clientes
reais. Nenhuma chamada real à OpenAI foi feita.

Comandos suportados usados nesta rodada:

```bash
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_checks --setup
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_checks backend/manage.py migrate --noinput
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_checks --inspect
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_review -m pytest -q --tb=short -o junit_family=xunit1 --junitxml=C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-f07-review.xml
venv/Scripts/python.exe -m ruff check .
venv/Scripts/python.exe -m ruff format --check .
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_checks backend/manage.py check
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_checks backend/manage.py makemigrations --check --dry-run
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_checks backend/manage.py spectacular --file C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-f07-openapi.yaml --validate --fail-on-warn
node.exe --test --test-timeout=30000 backend/tests/js/*.test.mjs
git -c core.safecrlf=false diff --check
```

Execuções intermediárias e falhas reproduzidas não foram apagadas: baseline de
operações 7 falhas/6 passes; baseline de ledger 11 falhas; primeiro foco 1 falha/23
passes; regressão ampliada 11 falhas/385 passes; correção de testes UUID e
instrumentação, 1 falha/226 passes; foco seguinte 45 passes; deadlock da ordem de
locks reproduzido em PostgreSQL antes da correção; pós-correção 132 passes;
regressão adicional de recursos/throttling 188 passes. A primeira execução completa
durante desenvolvimento teve 19 falhas/2792 passes/1 deselected. Outra execução
intermediária foi interrompida após novas correções e substituída pela rodada
`full_review`; seu resultado parcial não é contado como suíte aprovada. Resultados históricos
F05/F06 não contam como execução atual. A evidência registra outras rodadas e a suíte
completa final separadamente, sem ocultar falhas de desenvolvimento.

Node: 224 passes, zero falhas/skips. PostgreSQL 18.6 / pgvector 0.8.7 / UTC, migrations
completas em base vazia descartável, zero pendências e ledger vazio após preflight.
Isso não mede volume/locks reais. Chrome não foi reexecutado: nenhum fluxo visual
foi implementado/alterado; o escopo de consumo retirado é server-to-server. Regressões
API/UUID/Node foram executadas. Redis integration é deselected pelo padrão do
repositório, sem broker isolado configurado. Infraestrutura e certificação humana
não executadas permanecem pendentes; não são skips técnicos convertidos em aprovação.

Estados de evidência separados:

| Estado | Evidência / limite |
| --- | --- |
| Executados e aprovados | Checks gerais, Node e regressões identificadas; suíte completa final abaixo |
| Executados e reprovados durante desenvolvimento | Baselines/falhas intermediárias preservados; correções e reruns registrados |
| Simulados | Clocks/aprovações sintéticas, arquivos externos temporários e retorno lógico a estado antigo por remoção controlada no banco descartável |
| Inspecionados | Código/contratos, documentos F05/F06, gates e migrations |
| Não executados | Browser nesta rodada; `pg_dump`/`pg_restore` real; Redis integration deselected |
| Bloqueados por infraestrutura ausente | Staging representativo, scheduler, backup externo real, journal/monitor/alertas reais e cutover |
| Dependentes de ação humana | Certificação F05, revisão independente, operação formalizada e autorização F08 |

Resultado final atual: **2.815 passed, 1 deselected, zero failed/skipped**, em
844,17 s, base descartável `clarus_f07_review`. Os **33 casos F07** da
suíte passaram, incluindo corridas PostgreSQL e o teste de ordem de locks.
Matriz provisória: **55 cenários técnicos com testes aprovados; 5 cenários de
infraestrutura/ação humana não executados**. Não são IDs originais da §22.
Os sete checks gerais terminaram com exit 0, além de 224 testes Node aprovados.
Cinco invocações CLI reais em base descartável retornaram os exit codes esperados.
A evidência JUnit, o hash do log final e os resultados por módulo constam em
`verification.json`. As falhas intermediárias foram corrigidas e estão separadas
nesse mesmo artefato.

## 17. F01–F06 Preservation

Mecanismo H/F/T, P2 de referência, W=7, cinco categorias, `60//k`, L1=60, classificação,
noise sampler, composição, ledger append-only, imutabilidade de releases/tombstones,
retention/ownership/certificação estrutural F05 e UUIDv4 F06 foram preservados.
Regressões existentes foram mantidas; fixtures externas de downstream simulam
apenas a autoridade externa para permitir exercitar seus contratos de privacidade.
F07 usa o parser/pin/journal reais em arquivos temporários, sem bypass de runtime.

Hashes de classification, cohort_privacy/contributions, migrations 0015–0017 e do
arquivo preexistente foram comparados ao inventário inicial. Nenhuma migration nova
ou alteração de parâmetros/perfis produtivos. GET/HEAD não ganham efeitos de escrita.

## 18. Git State

Branch/HEAD preservados; staging vazio. Alteração anterior preservada. Nenhuma ação
Git proibida foi executada. Inventário por caminho e hashes em verification.json.
Os arquivos novos permanecem untracked para revisão independente; commits e sua
organização serão feitos posteriormente pelo Claude Code.

## 19. Infrastructure Dependencies

Escolha de infraestrutura e staging representativo; roles/ACL; backup externo;
checkpoint mais recente anti-replay e journal realmente independente/durável;
ensaio de restore/failover; scheduler nativo UTC; monitor/heartbeat/alertas e
responsáveis; política de cache/ingresso; inventário de consumidores por ambiente.
Nenhuma dessas dependências é declarada comprovada por testes locais.

## 20. Residual Risks

Pré-análise/§22 e associação individual D pendentes de confronto; inventário externo
incompleto; lock/I/O/WAL e capacidade reais não medidos; armazenamento externo pode
não cumprir locks/fsync/anti-rollback. Intenção queimada após tentativa ambígua bloqueia
publicação sem override e pode exigir recuperação externa não disponível. Bootstrap
de âncora histórica precisa de proveniência independente, nunca do banco restaurado
sozinho. Auditoria/manifest varrem histórico e precisam de medição de escala.
Certificação F05 continua pendente. Riscos de adjacência por Conversation vs pessoa,
Feedback exato e metadados secundários pertencem à aceitação F08.

## 21. F08 Prerequisites

Revisão independente do código/evidências; confronto do relatório original quando
disponível; certificação humana independente F05; decisões de privacidade e domínio;
aceitação formal dos riscos residuais; operação representativa comprovada, backup/
restore/checkpoint/journal, monitor/alertas e responsáveis; autorização formal de
publicação. Gates não foram e não podem ser abertos por esta entrega.

## 22. Final Status

**F07 TECHNICAL PREPARATION COMPLETE WITH OPERATIONAL DEPENDENCIES**

Pronta para revisão técnica independente nos requisitos expressos e limites de
reconciliação documental registrados. Não significa aprovação operacional, cutover
externo, backup real validado ou autorização F08. Gates continuam fechados.

Código implementado e testes são evidências técnicas nos limites declarados.
Infraestrutura configurada, operação validada, deploy executado e publicação
autorizada continuam sem evidência e não são estados desta entrega.
