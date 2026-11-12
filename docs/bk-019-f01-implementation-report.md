# BK-019-F01 — consolidação de contabilização, publicação e regressões

## 1. Implementation Summary

F01 separa leitura e publicação, impede novas releases para períodos inteiramente
anteriores à criação institucional e acrescenta verificações de integridade e
regressões PostgreSQL. O mecanismo estatístico não foi redesenhado. Divulgação de
produção continua desabilitada. Alterações permanecem locais e sem commit.

## 2. Baseline

Branch inicial: `feat/bk-019-product-analytcs`.
HEAD inicial: `0ca0347c086622e00eac022429d30df20b1e0260`.
Árvore inicialmente limpa. Não houve criação/troca de branch, commit, amend,
merge, rebase, push ou PR.

Foram inspecionados models/constraints, migrations, publicador, ledger, disclosure,
cobertura, retenção, endpoints/serializers, painel, OpenAPI e testes atuais.

## 3. F01 Task Matrix

| Task | Evidência e implementação | Verificação | Limite |
|---|---|---|---|
| T01 | Os 16 cenários já existiam; mecanismo N1 preservado; dois casos adicionais de sufixo desconhecido/taxonomia incompatível | PostgreSQL e quatro mutações direcionadas | Falhas sintéticas, sem exploração em produção |
| T02 | Nenhum hook de criação encontrado; gate temporal e estado ativo verificados sob lock | Criação normal/Admin, rejeição antes do INSERT, rollback/retry, concorrência e limites UTC | Banco de produção não auditado |
| T03 | GET/HEAD somente leem; comando interno mantém publicação explícita e commit durável | SQL capture, estado antes/depois, chamadas proibidas, snapshots inconsistentes | Nenhuma autorização de divulgação concedida |
| T04 | Integridade de custo persistido, commit/rollback/retry, concorrência, fallback e legados | PostgreSQL real, conexões independentes, Node e Chrome | Não resolve decisões preexistentes fora do F01 |

## 4. T1/T2/T3 Verification

Antes de alterar runtime: **16 passed, 46 deselected, 4.59 s**, PostgreSQL real.
São 4 casos T1, 3 T2 e 9 T3. Casos adicionais de sufixo desconhecido e taxonomia
incompatível não substituem nem reduzem os 16 originais.

Mutações temporárias, aplicadas uma de cada vez e restauradas byte a byte:

| Mutação | Resultado esperado e observado |
|---|---|
| Aceitar cobertura após primeiro intervalo | 2 failed / 2 passed; sufixos disabled/open detectados |
| `capture_configured` sempre verdadeiro | 3 failed; classificador indevidamente chamado |
| Captura privada avança watermark | 6 failed; história operacional alterada |
| Diagnóstico privado avança watermark | 3 failed; história operacional alterada |

Os quatro subprocessos terminaram com exit 1 por asserções pertinentes. Nenhum
framework de mutation testing foi instalado. Nenhuma mutação permanece no diff.

Mundos vizinhos agora publicam explicitamente dentro do isolamento transacional
de teste antes de consultar a API. Há asserção de snapshot criado; não passam por
ambos retornarem `not_published`. Igualdade numérica integral no caso específico
continua condicionada à base/ruído escolhidos, sem exigir igualdade geral de
saídas DP em datasets vizinhos.

Reconfirmação final dos quatro testes originais por node IDs: **16 passed,
3.54 s**, sem seleção dos dois casos adicionais. Os mesmos 16 também passaram na
suíte completa.

## 5. Institutional Creation and Eligibility

**No automatic publication during Institution creation was reproduced.**

Model, Admin e configuração da app não têm signal/hook de inicialização de
Analytics. Não foi adicionado `on_commit()` de criação. Testes exercitam criação,
falta antes do INSERT, falha após INSERT, rollback, retry e concorrência.

O defeito temporal foi reproduzido antes da correção: duas datas de criação em
novembro ainda permitiam publicar outubro, e o comando criava releases para os
tenants recém-criados. A rodada negativa apresentou 3 failed / 7 passed.
Isso não demonstra cobrança cronologicamente anterior ao INSERT institucional.

### Decisões adotadas no F01

Estas decisões foram adotadas pelo prompt desta implementação; não são atribuídas
retroativamente ao produto:

- **D1:** HTTP 200 + `publication.state=not_published` para mês elegível sem snapshot
  nem release; indicadores protegidos indisponíveis e Feedback autorizado ao vivo.
- **D2:** publicar é operação interna Clarus pelo comando `analytics_monthly`;
  administradores institucionais somente consultam, sem botão/endpoint novo.
- **D3:** permitir o mês UTC da criação, potencialmente parcial; rejeitar nova
  publicação quando `next_month_start <= Institution.created_at`.

O gate temporal ocorre depois de adquirir `SELECT FOR UPDATE` e antes de reserva,
retenção ou sampling. A Instituição ativa e os gates são reavaliados sob a mesma
trava. A borda exata do mês seguinte rejeita o mês anterior; um microssegundo antes
pertence ao mês de criação admitido. Nenhum dado anterior é sintetizado.
Snapshots históricos existentes não são reescritos nem submetidos ao novo gate
como condição retroativa de leitura.

## 6. GET/HEAD Read-Only Contract

`monthly_report` não chama `publish_month`, `mark_deadline`, reserva/reconciliação,
classificador ou avanço de watermark. Lê snapshots, ledger e Feedback autorizado.
Nenhum helper escritor é chamado por conveniência. HEAD pode continuar delegado
a GET porque o caminho compartilhado é somente leitura.

Testes proíbem os helpers e o sampler, comparam tabelas e capturam SQL para
verificar ausência de INSERT/UPDATE/DELETE. Cobrem com/sem snapshot e gates
abertos/fechados. Throttle-cache bookkeeping não é gasto de privacidade.

## 7. Explicit Publication

O único chamador de runtime de `publish_month` é o comando `analytics_monthly`.
Ele continua sem force/refund/reset e sem scheduler novo. Cada tentativa usa
`transaction.atomic(durable=True)` externo ao serviço transacional. O relatório
de resultados só acontece depois desse commit; falha de banco/integridade produz
`CommandError` genérico. O comando informa snapshots disponíveis/reutilizados e
scopes ignorados, sem expor payloads.

A seleção inicial de instituições ativas não é autoridade suficiente: o serviço
busca novamente o estado sob lock. Datas não canônicas são rejeitadas antes de
escritas. Serviço retorna `None` para gates, orçamento ou elegibilidade bloqueados.
Snapshot compatível é reutilizado sem outra amostra; incompatível não é reemitido.
A limpeza continua separada e não depende do sucesso da publicação subsequente.

## 8. Publication States

| Condição | Resposta |
|---|---|
| Snapshot compatível e ledger verificável | 200 `published`, timestamp original, máscaras existentes e Feedback ao vivo |
| Prazo mensal ainda aberto, com gate autorizado | 200 `not_consolidated`, sem cálculo privado substituto |
| Gates fechados | 200 `withheld_by_policy` |
| Mês elegível para tenant sem snapshot/release | 200 `not_published`; métricas protegidas indisponíveis |
| Mês inteiramente anterior ao tenant sem snapshot | 200 `withheld_by_policy` |
| Snapshot incompatível | 200 `withheld_by_policy`, sem redraw |
| Snapshot moderno sem release/custo verificável | 503 genérico, sem reparo, sample ou payload parcial |
| Release consumida sem snapshot | 200 `withheld_by_policy`, tombstone preservado |
| Legado com tombstone já existente e compatibilidade permitida | Máscara temática uniforme, atividade/fallback permitidos preservados |

`not_published` foi acrescentado somente ao enum de publicação. As métricas
mantêm os enums existentes de indisponibilidade; o painel apresenta a mensagem
contextual de publicação pendente. `available_months` continua calendário global,
não lista de snapshots ou promessa de elegibilidade institucional.

## 9. Transaction and Budget Integrity

A linha `AnalyticsPrivacyRelease` é provisória dentro da transação e representa
consumo permanente depois do commit externo. Snapshot, reserva e atualizações de
retenção da publicação falham/revertem juntos. Não existe novo mecanismo de
reserva ou desconto por componentes retidos.

A validação de ledger verifica perfil persistido, fingerprint e custo racional,
sem mudar o cálculo de composição. Custo inválido falha fechado. Tombstone legado
continua `unknown`, não zero. Marcador moderno `:kg-op1`, posterior à migration de
ledger, não pode ser autenticado por tombstone legado. Não há reparo automático de
snapshot sem contabilização, inclusive no escritor.

`publish_month` permanece serviço transacional componível; seu retorno dentro de
uma transação maior não representa commit externo. A fronteira operacional
exposta é o comando durável. O teste transacional rejeita execução do comando em
transação externa de aplicação. Wrappers de Django TestCase nos testes ordinários
não são apresentados como demonstração de durabilidade; os testes de visibilidade
usam `django_db(transaction=True)` e conexões PostgreSQL independentes.

Há teste de falha REAL do COMMIT: um INSERT com FK `DEFERRABLE INITIALLY DEFERRED`
é aceito dentro da transação, e PostgreSQL rejeita o COMMIT com SQLSTATE 23503.
Release e snapshot válidos da tentativa também desaparecem. Isso é distinto do
teste de erro de saída depois de commit bem-sucedido: nesse segundo caso, snapshot
e custo permanecem, e retry não amostra novamente.

Nenhuma informação já observada é considerada desfeita por rollback SQL.

## 10. Concurrency

Testes com barreiras/conexões independentes verificam publicação única, dois meses
disputando uma release restante, escritor aguardando rollback do primeiro,
revogação de gate durante espera, e desativação institucional entre enumeração do
comando e aquisição de lock. `pg_blocking_pids` confirma espera no pai quando
pertinente. Não foram usados locks distribuídos ou sleeps para presumir a corrida.
Falha de um tenant não contamina release ou snapshot de outro.

## 11. Fallback and Historical Compatibility

A regra formal persistida permanece role ASSISTANT + sources vazias + igualdade
exata com a resposta de contexto insuficiente. Não há metadata histórica nova.
Status RAG transitório ausente/desconhecido não dispara captura temática, mas não
muda essa regra formal. Erro técnico sem ASSISTANT não aumenta seu denominador.
Falha temática não remove a resposta nem seu fallback; `unknown` não vira tema.

Regressões preservam classificação histórica nos três canais, ausência de
backfill, taxonomias antigas e cobertura desconhecida. O caso combinado de legado
preserva atividade, fallback, Feedback, payload e timestamp, com máscara temática
uniforme e nenhuma escrita de ledger por GET/HEAD. Migração histórica continua
responsável pelos tombstones legados; os leitores não fabricam sua proveniência.

## 12. API and Frontend

Endpoint, autenticação, tenant, filtros, throttle e `private, no-store` preservados.
OpenAPI distingue elegibilidade, existência, autorização e integridade; não há
operação HTTP de escrita. Painel mantém Utilização/Qualidade/Conhecimento,
Feedback e navegação. A mensagem `Publicação pendente` é acessível e não renderiza
valores protegidos, mesmo se houver valores obsoletos na entrada de renderização.
Não há chamada de publicação, botão ou retry automático de publicação.

## 13. Files Changed

Criados: `backend/tests/analytics_fixtures.py`, `test_analytics_f01.py`,
`test_analytics_f01_concurrency.py`, `test_analytics_f01_fallback.py`, e este relatório.

Runtime modificado: `institutions/monthly.py`, `privacy_accounting.py`, `analytics.py`,
`management/commands/analytics_monthly.py`, renderer e template do painel.

Testes modificados, todos sob `backend/tests/`:

- `js/panel-analytics.test.mjs`
- `test_analytics_privacy.py`
- `test_analytics_privacy_concurrency.py`
- `test_analytics_v4.py`
- `test_analytics_v4_concurrency.py`
- `test_institution_analytics_openapi.py`
- `test_knowledge_gap_coverage.py`
- `test_knowledge_gap_coverage_concurrency.py`
- `test_knowledge_gap_coverage_lifecycle.py`
- `test_knowledge_gap_retention.py`
- `test_knowledge_gap_retention_concurrency.py`
- `test_knowledge_gaps.py`
- `test_n2_publication_security.py`

Documentação corrente modificada: `docs/analytics-disclosure-decision.md`,
`docs/architecture/api.md`. Total: **5 criados, 21 modificados, nenhum removido**.

## 14. Database Changes

Nenhum model/constraint/migration foi alterado ou criado. Não houve migração de
produção, refund, reset, backfill ou auditoria de dados reais. Migrations existentes
foram exercitadas somente nas bases descartáveis de teste.

## 15. Tests Added/Updated

As novas regressões cobrem criação institucional, limites temporais, mês canônico,
estado ativo, GET/HEAD sem escrita, custos inválidos/ausentes, tombstone sem
snapshot, falha real de INSERT e COMMIT, visibilidade externa, retry pós-commit,
concorrência e fallback/legados. Fixtures temporais são específicas de Analytics;
fixtures gerais de contas não foram alteradas.

Testes existentes que preparavam publicação por GET agora a preparam por ação
interna explícita. Comparações adversariais continuam exercitando releases reais
de teste, incluindo retenção e ledger; não aceitam indisponibilidade trivial.

## 16. Verification

Ambiente: Python 3.13.15 do venv Windows existente; PostgreSQL 18.6 e pgvector 0.8.7
no container dedicado `clarus-bk012-postgres`, porta 55432. Docker Desktop precisou
ser iniciado. Nenhum container alheio ou PostgreSQL nativo foi modificado.

Launcher temporário externo ao repositório:
`C:\Users\gabri_fe0vgg3\AppData\Local\Temp\clarus-f01-run.py`.
Ele obtém credenciais do container em memória, não imprime segredos e direciona
DB_* para a base exclusiva `clarus_f01_verification`; pytest usa
`test_clarus_f01_verification`. O smoke usa sua própria base descartável.

Comandos efetivos (prefixo P = `venv/Scripts/python.exe <launcher>`):

| Comando | Resultado |
|---|---|
| P `-m pytest backend/tests/test_knowledge_gap_coverage.py backend/tests/test_knowledge_gap_coverage_lifecycle.py -k 'test_t1_ or test_t2_ or test_t3_' -q --reuse-db` no baseline | 16 passed, 46 deselected, 4.59 s |
| `python3 /tmp/clarus-f01-mutations.py` | Quatro mutações detectadas, fontes restaurados |
| P `-m pytest backend/tests/test_analytics_f01*.py backend/tests/test_knowledge_gap_retention.py::test_publication_failure_cannot_prevent_cleanup backend/tests/test_knowledge_gap_coverage.py backend/tests/test_knowledge_gap_coverage_lifecycle.py backend/tests/test_institution_analytics_openapi.py --reuse-db -q --tb=short` | 130 passed, 35.76 s |
| P `-m pytest --reuse-db -q --tb=short` | **2066 passed, 1 deselected, 304.46 s**; suíte padrão completa |
| P `-m pytest backend/tests/test_analytics_f01_concurrency.py --reuse-db -q` | **11 passed, 5.53 s**, rodada independente final |
| P `-m pytest backend/tests/test_knowledge_gap_coverage_lifecycle.py::test_t1_certified_first_half_does_not_authorize_the_whole_month backend/tests/test_knowledge_gap_coverage.py::test_t2_global_flag_alone_cannot_authorize_capture backend/tests/test_knowledge_gap_coverage.py::test_t3_private_turn_and_recovery_do_not_advance_operational_watermark backend/tests/test_knowledge_gap_coverage.py::test_t3_private_diagnostic_alone_does_not_advance_operational_watermark --reuse-db -q` | **16 passed, 3.54 s**, reconfirmação final dos cenários originais |
| `node.exe --test --test-timeout=30000 backend/tests/js/*.test.mjs` | 209 passed, 0 failed |
| P `backend/tests/panel_browser_server.py` + `node.exe backend/tests/js/panel-browser-smoke.mjs` | 55 passed, 0 failed; Chrome real |
| `venv/Scripts/python.exe -m ruff check .` | Passou |
| `venv/Scripts/python.exe -m ruff format --check .` | 253 arquivos formatados |
| `git diff --check` | Passou |
| `venv/Scripts/python.exe -m pip check` | No broken requirements found |
| P `backend/manage.py check` | No issues (0 silenced) |
| P `backend/manage.py makemigrations --check --dry-run` | No changes detected |
| P `backend/manage.py spectacular --validate --fail-on-warn --file <arquivo temporário>` | Exit 0, sem warnings |

O teste de COMMIT foi falha real por constraint adiada; erros de classificador,
saída após commit e provedores são simulados. Não foi injetado timeout HTTP real;
o retry após commit foi comprovado por falha de saída operacional, e a ausência
de retry automático do cliente pelos testes Node existentes. A suíte padrão
exclui um teste opt-in de integração com broker Redis por `pyproject.toml`; esse
teste não foi executado nem apresentado como aprovado. Nenhuma OpenAI real foi
chamada. Não se afirma validação de SMTP externo, leitor de tela ou deployment.

## 17. Privacy and Security Preservation

Mecanismo geométrico, clipping, pós-processamento, composição, models/unicidades,
cobertura N1, classificador N2, retenção monotônica, permissões e settings ficaram
intactos. A validação de registros persistidos não altera parâmetros nem custo.
Nenhum novo resultado protegido é observado por leitor antes do commit coerente.
Não há nova contagem bruta, transcript privado ou identificação na API.

Gates de código e flags de produção permanecem fechados; perfil de produção
continua `None`; domínios de produção continuam vazios. Não há alegação nova de
privacidade de ponta a ponta ou autorização de publicação de produção.

## 18. Remaining Issues

- Defeitos F01 conhecidos: nenhum permanece aberto nas invariantes verificadas.
- Teste opt-in de broker Redis: desmarcado pela configuração padrão; não executado.
  A suíte padrão completa e as verificações PostgreSQL do F01 passaram.
- Dados históricos reais: auditoria de inconsistências persistidas não realizada;
  fail-closed não substitui investigação operacional caso apareçam registros inválidos.
- Infraestrutura: nenhum agendamento de retenção/publicação de produção foi instalado
  ou verificado. Somente o comando e bancos isolados foram exercitados.
- D10, riscos auxiliares de Feedback, aprovações de divulgação, parâmetros de produto,
  validação temática externa e decisões mais amplas permanecem fora desta entrega.
- Exclusão administrativa de snapshot não restitui o orçamento; não deve ser usada
  para autorizar nova amostragem. Não há recuperação automática de custo desconhecido.

## 19. Final Status

**F01 TECHNICAL IMPLEMENTATION COMPLETE — RELEASE DISABLED**

A suíte padrão completa, Node, Chrome, OpenAPI, lint e verificações transacionais
passaram. Conclusão técnica desta consolidação não habilita Analytics protegido
em produção e não aceita riscos residuais de outras frentes do BK-019.
