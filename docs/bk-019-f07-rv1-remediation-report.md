# BK-019-F07 — RV1/F-01: remediação focalizada

## 1. Executive Summary

A interferência do comando de auditoria sobre a publicação foi reproduzida em
processos independentes com PostgreSQL 18.6. A correção mantém REPEATABLE READ READ
ONLY e serializa a auditoria pela chave existente `1900701` **antes** de iniciar a
transação que observa o ledger/journal. Não altera writers, protocolo externo v2,
quarentena, mecanismo DP ou gates. A suíte focalizada aprovou 20 casos: 16 com processos independentes e 4 de
transação/reutilização da conexão no coordenador, todos em PostgreSQL real.

Validação completa desta rodada: **2918 passed**, 1 teste de integração Redis
desmarcado, 0 failures/errors/skips, em 893,44 s. O código está pronto para revisão
independente focalizada; não constitui autorização operacional ou de produção.

## 2. Git Baseline

Branch `feat/bk-019-product-analytcs`; HEAD real `5cafbf9`. Preservados `9608924`,
`81fe4db` e `5cafbf9`. Inventário inicial: somente
` M backend/apps/web/static/web/js/activation.js`; diff de conteúdo/stat/name-status
vazios pela normalização de line endings, índice vazio. Hash dos bytes preexistentes:
`281df6eb9682afca373fe879f5e39297ac3efcdb8c5e17948372031f4a66a123`.
A retomada encontrou também os dois arquivos de testes RV1 criados nesta tarefa;
foram preservados. Nenhum subprocesso anterior apareceu no inventário WSL; o log e
JUnit comprovavam a conclusão da reprodução. Novas suítes nunca foram executadas
simultaneamente contra o mesmo banco de teste.

## 3. Root Cause

Os writers v4 e H/F/T adquirem locks Institution, cobertura `(190019, 1)` e
`pg_advisory_xact_lock(1900701)` dentro do escopo transacional. Validam ledger e
base, consomem intent durável, executam draw, criam release/snapshot e persistem o
resultado preparado antes do commit mais externo. O lock global cobre inclusive
intervalos entre chamadas ao journal e a espera por commit/rollback. Recuperação
usa a mesma ordem, sem draw. Chamadas aninhadas `atomic` não encerram a transação
externa; os testes usam `atomic(durable=True)` e observam o lock retido.

O comando antigo abria apenas REPEATABLE READ READ ONLY, lia o ledger e tomava
locks exclusivos não bloqueantes dos arquivos. Não participava da serialização do
writer. Assim podia fazer `record_result()` falhar após draw e rollback do banco,
ou reportar erro global durante uma transição de intent/receipt ainda em curso.
A quarentena é derivada da evidência externa pendente/divergente; não é uma flag
que a auditoria grava ou limpa. O dano era causar o abort do writer e deixar essa
evidência ambígua, não uma escrita direta do auditor no banco.

## 4. Pre-fix Reproduction

Artefatos `prefix.log`/`prefix.xml`: **2 passed, 0 failures/errors/skips, 14,35 s**,
executados antes de editar o comando. São testes que confirmam a falha, não a
correção. O teste adversarial original do revisor não estava disponível como script;
foram construídos equivalentes determinísticos em dois processos/conexões.

- `before_result`: writer com `1900701`, intent/receipt persistidos e 3 samplers H,
  pausado após draw; auditor antigo retém arquivo; writer retomado recebe
  `ExternalEvidenceError`, sai da transação com rollback, 0 releases, intent sem
  resultado e finding `external_institution_quarantined`.
- `partial_intent`: writer pausa após fsync da intent e antes do receipt, com
  arquivos retidos; auditor antigo produz `external_evidence_invalid`. Writer
  retomado faz commit, tem 1 release, 3 samplers e evidência final sem findings.

Houve antes uma execução com **2 ERRORs de setup** (`institution_env` ausente,
imports de fixtures removidos pelo autofix de lint). Foi corrigida com imports
explícitos das fixtures, inclusive `enabled` e a autoridade externa real de teste.
Esses ERRORs não são reprodução de RV1. Tentativas de infraestrutura anteriores
incluíram daemon parado e credenciais de desenvolvimento incompatíveis com o
container dedicado; nenhum desses erros é evidência do defeito. Credenciais do
container foram obtidas sem imprimi-las, para o namespace descartável.

## 5. Locking Architecture

| Caminho | Sequência efetiva |
| --- | --- |
| Writer/recovery, preservado | BEGIN → Institution FOR UPDATE → cobertura `(190019,1)` → xact `1900701` → ledger → journal → posição → libera arquivos → intent/draw/resultado conforme caminho → COMMIT/ROLLBACK externo libera locks PostgreSQL |
| Auditor antigo | BEGIN RR READ ONLY → snapshot/ledger → journal/posição → COMMIT; sem advisory |
| Auditor corrigido | BEGIN READ ONLY → timeout local → session `1900701` → COMMIT aquisição → BEGIN RR READ ONLY → timeout local/snapshot → ledger → journal/posição → COMMIT/ROLLBACK leitura → unlock de sessão em finally |

O auditor não toma Institution ou cobertura depois do global. As leituras SQL são
SELECTs normais, sem locks de linha que invertam a ordem dos writers. Nenhum arquivo
é retido enquanto espera PostgreSQL. A gravação do candidato em arquivo exclusivo
ocorre após liberar o advisory. Não foi criado outro lock global.

## 6. PostgreSQL Snapshot Semantics

A alternativa ingênua foi executada como controle negativo `stale`: BEGIN RR READ
ONLY → SELECT pg_advisory_xact_lock(1900701), bloqueado → commit do writer → auditor
retomado. Mesmo tendo adquirido o lock após esperar, viu **0 releases** e falso
finding institucional, enquanto a conexão coordenadora após commit via 1.

Na correção, o snapshot que a consulta de aquisição possa obter é descartado no
commit da transação curta. O lock de sessão permanece. Só depois abre-se RR READ
ONLY. O SELECT de configuração local dessa nova transação já é posterior ao commit
do writer e pode estabelecer seu snapshot; todas as leituras usam esse snapshot.
Novos writers aguardam o mesmo advisory. Os três casos principais exigem count=0
antes do commit, espera realmente presente em `pg_locks`, e count=1 no resultado
final do auditor, com evidência completa. Não basta ausência de exceção.

Referências primárias: [isolamento PostgreSQL 18](https://www.postgresql.org/docs/18/transaction-iso.html)
e [advisory locks](https://www.postgresql.org/docs/18/explicit-locking.html).
A conclusão específica sobre o SELECT bloqueado também é demonstrada pelo ensaio.
READ COMMITTED foi descartado para preservar a consistência de múltiplas leituras
aprovada e não depender de que toda alteração de snapshots fora do writer use o
advisory. A solução de sessão preserva isolamento ao custo da exigência de sessão
fixa; a configuração Django atual é direta, sem pool configurado.

## 7. Minimal Correction

Somente `audit_analytics_ledger.py` mudou no runtime: contexto privado de aquisição
pré-snapshot e limpeza, recusa de transação externa/autocommit desabilitado,
`--lock-timeout-ms` (padrão 5000, intervalo 1..60000), timeouts locais às transações.
A leitura possui limite SQL por statement de 60 s. Falha/cancelamento na aquisição
ou falha de unlock fecha a conexão, evitando devolver lock de sessão ao pool.
Sucesso e falha na leitura liberam via finally, na mesma conexão. O estado de
lock_timeout/statement_timeout não vaza para uso posterior da conexão.

Não se alterou `_locked_file`: sem espera indefinida, timeout novo, retry de intent
ou resultado. O comportamento fail-closed preexistente para holder de arquivo fora
do protocolo permanece. A sincronização resolve a contenção de participantes que
usam o mesmo PostgreSQL; não autentica/protege armazenamento externo hostil.

## 8. RV1 Regression

`test_RV1_F01_audit_waits_and_observes_postcommit_snapshot`, 3 casos:
`before_intent`, `partial_intent`, `before_result`. Pipes delimitam as transições;
`pg_locks` comprova posse do writer e espera do auditor por `1900701`. Retomar writer
produz commit antes da observação final: `cohort_releases=1`, `findings={}`,
`external_continuity=v2_position_compared`, `state=completed`. Release/snapshot,
contabilidade, dois eventos externos e exatamente 3 samplers são conferidos.
O controle `stale` exige a visão antiga e confirma que a asserção pós-commit a distingue.

## 9. consume_intent / record_result

`consume_intent`: auditor aguarda tanto antes do consumo quanto entre intent e
receipt, sem observar estado intermediário nem produzir falso erro global.
`record_result`: auditor aguarda após draw; resultado/receipt e commit terminam;
nenhuma colisão de arquivo, perda de release ou quarentena por contenção.
Ambos os caminhos também estão nas regressões completas R-01/R-02 (resultados da
rodada completa registrados na seção de testes e no JSON desta entrega).

## 10. Timeout and Crash Behavior

Timeout de 150 ms comprovado sob writer pausado: CommandError, evento operacional
`failed/code=concurrency`, sem `findings`, sem confirmação de integridade e estado
persistente idêntico. Uma execução adicional do CLI real no banco-base descartável
retornou **exit code 1**, `failed/concurrency`, mensagem fixa sanitizada, nenhum
finding e nenhum lock filho remanescente (`cli-timeout.json`). Writer retomado
publica normalmente. Cancelamentos reais
`pg_cancel_backend` foram executados durante a espera advisory e uma consulta de
leitura; ambos liberam sessão/locks e retornam erro operacional sem finding.

Kill real do auditor libera sessão e permite o writer concluir. Kill real do
writer libera PostgreSQL, e o auditor observa ausência de release + intent ambígua;
rollback após resultado preparado mantém a mesma recusa conservadora. Exceções de
leitura, falha controlada de commit read-only e de unlock foram injetadas no teste
para conferir limpeza/reutilização; não são simulações de queda física do storage.
Holder externo do arquivo causa a recusa imediata anterior, não um timeout novo.

## 11. False Finding Prevention

Os três pontos de pausa, duas auditorias/writer, auditoria repetida e lote foram
executados em processos independentes. A observação serializada termina sem falso
finding após commit válido. Timeout/cancelamento não passam pelo código que converte
falha de evidência em finding. O teste de estado compara rows de ambos os ledgers,
snapshots v4/cohort, instituições, manifest e bytes de base/journal/posição, inclusive
intents e estado de quarentena derivado. O PostgreSQL efetivamente rejeita UPDATE
na leitura com SQLSTATE 25006; não se confia apenas em inspeção das queries.

## 12. Quarantine Preservation

Abort/kill de writer e rollback após resultado preservam finding institucional,
release ausente e recusa da retentativa. O arquivo de samplers permanece idêntico
após a recusa; não se reutiliza a intent. Evidência global realmente corrompida e
perda de releases/snapshots continuam cobertas pelos validadores R-01/R-02 intactos.
Nenhum clear, force, reconciliação mutável ou liberação foi acrescentado.

## 13. Journal v2 Integrity

`publication_journal.py`, `external_evidence.py` e `ledger_integrity.py` permanecem
sem diff. Base fixa, cadeia, identidade, sequência, receipts, posição independente,
resultado preparado antes de commit e regras de ambiguidade são os mesmos.
Resultado externo não passou a afirmar commit. Não há reconstrução de evidência
externa a partir do banco ou alteração estrutural do protocolo.

## 14. Budget and Redraw

Publicação H válida: uma release, snapshot correspondente, custo exato H e 3 samplers.
Lote: duas releases, 6 samplers. Auditorias: zero RNG, evento ou custo adicional.
Aborts reais: nenhuma release local persistida; a intent/resultado externo conserva
o bloqueio institucional pelo potencial gasto. Não se inventa reserva numérica,
não se restitui orçamento e não se consome novamente a chave. P2, H/F/T, W=7,
L1=60, contratos e triggers append-only estão fora do diff.

## 15. Tests

Ambiente: Python 3.13.15/Django 6.1.2 no venv Windows, PostgreSQL real 18.6 e
pgvector 0.8.7 no container Linux dedicado `clarus-bk012-postgres`, loopback
127.0.0.1:55432. Banco-base vazio descartável `clarus_f07_rv1`; pytest usa
`test_clarus_f07_rv1`, nunca o banco de desenvolvimento. Arquivos por teste em diretório
temporário. O sampler é simulado; validadores/journal/fsync, processos e banco são
reais. Clientes OpenAI são proibidos também no worker novo.

Comando reproduzível usando o launcher existente (docker.exe no PATH do Windows):

```bash
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_rv1 --setup
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_rv1 -m pytest backend/tests/test_f07_rv1.py -q
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_rv1 -m pytest backend/tests -q --tb=short
venv/Scripts/python.exe -m ruff check .
venv/Scripts/python.exe -m ruff format --check .
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_rv1 backend/manage.py check
venv/Scripts/python.exe backend/tests/f07_verify.py --database clarus_f07_rv1 backend/manage.py makemigrations --check --dry-run
git diff --check
```

| Execução desta tarefa | Resultado efetivo |
| --- | --- |
| Reprodução pré-patch | 2 passed, 14,35 s; defeitos esperados confirmados |
| Preparação inicial dos testes | 2 ERRORs de fixture; não são reprodução |
| Primeira rodada pós-patch | 14 passed, 1 failed, 80,75 s; teste leu bytes sob lock Windows, ajustado |
| Rodada focalizada corrigida/ampliada | 20 passed, 0 failures/errors/skips, 88,46 s |
| Backend completo, incluindo regressões R-01/R-02/F01–F07 | 2918 passed, 0 failures/errors/skips, 1 deselected, 5 warnings, 893,44 s |
| Ruff | PASS |
| Ruff format | PASS, 366 arquivos |
| CLI real sob timeout advisory | PASS, exit 1, concurrency, sem finding/lock remanescente |
| Django check | PASS, 0 issues |
| Makemigrations check/dry-run | PASS, No changes detected |
| Git diff check | PASS na inspeção final |

Dentro da suíte completa: `test_f07_remediation.py` **83 passed**, ledger **18**,
operações **15** e RV1 **20** (136 casos F07). Os 20 RV1 e as reproduções são
sobrepostos às execuções anteriores e não são somados aos 2918. Os cinco warnings
são de compatibilidade de `record_property` com o formato JUnit xunit2.

Não somar execuções sobrepostas. Controles negativos `legacy` e `stale` são
substituições apenas no processo filho: reproduzem a remoção da serialização e o
snapshot anterior à espera sem modificar arquivos-fonte. Inversão explícita da
ordem e conversão artificial de timeout em finding não foram executadas como
mutantes separados; os testes positivos conferem o comportamento correspondente.
A integração Redis marcada `integration` não é executada pelo pytest padrão.
Storage/WORM real, failover multihost, rede, pool de sessão externo e capacidade
representativa não foram ensaiados. Nenhum resultado de rodada anterior é
contabilizado como resultado desta entrega.

Artefatos/logs/JUnit e hashes desta rodada constam do
[verification RV1](bk-019-f07-rv1-verification.json). A reprodução inicial e a rodada
focalizada usaram launcher temporário equivalente, com configuração explícita do
mesmo container; a suíte completa e checks usam `f07_verify.py` do repositório.

## 16. B17 and Runbook

B17 foi corrigido na matriz R-01/R-02, com seção própria de reprodução, snapshot,
ordem dos locks, testes, timeout e preservação de falhas reais. O JSON histórico da
rodada anterior foi preservado; a matriz informa explicitamente sua substituição
para B17 por esta evidência. Runbook documenta sessão fixa, duas transações,
liberação, limites por statement/lock, cancelamento, queda e diagnóstico sem publicar.

## 17. Files Changed

| Arquivo | Justificativa |
| --- | --- |
| `backend/apps/institutions/management/commands/audit_analytics_ledger.py` | Única alteração runtime: serialização, snapshot e limpeza da auditoria |
| `backend/tests/f07_rv1_worker.py` | Processos independentes e barreiras, controles negativos, proibição OpenAI |
| `backend/tests/test_f07_rv1.py` | Reproduções e regressões determinísticas RV1 |
| `docs/bk-019-f07-r01-r02-adversarial-matrix.md` | Correção específica B17 e evidência nova |
| `docs/bk-019-f07-operations-runbook.md` | Operação/diagnóstico da sincronização corrigida |
| `docs/bk-019-f07-rv1-remediation-report.md` | Relatório solicitado |
| `docs/bk-019-f07-rv1-verification.json` | Inventário e evidências reproduzíveis da rodada |

`activation.js` já estava modificado e não é parte do patch; bytes preservados.
Nenhuma migration, gate, arquivo F05/F06/BK-016 ou contrato público alterado.

## 18. Residual Risks

O comando exige conexão direta ou pool de sessão, sem troca de backend entre
transações; pool de transação/statement não é suportado. Não há pool no código atual;
infraestrutura futura precisa validar isso. Tempos são limites locais por statement
ou aquisição, **não limite total de duração**. Auditorias grandes bloqueiam writers
por mais tempo; custo, frequência e SLO precisam medição representativa. Kill de
processo foi ensaiado, perda de rede depende da detecção do servidor.

Os ensaios locais não atestam WORM, rollback independente, posição autêntica mais
recente, ACL, backups, failover/exclusão entre hosts ou instalações PostgreSQL clonadas.
Essas dependências operacionais R-01/R-02 permanecem. Asserções de deadlock/starvation
se limitam aos interleavings cobertos; não são certificação de topologia externa.
Revisão independente focalizada continua necessária; não foi simulada como concluída.

## 19. Production Gates

Settings e constantes de aprovação permanecem fechados. Apenas fixtures/processos
de teste isolado usam autorização de teste, sem mudar o código de gates. Nenhum
perfil de produção, scheduler, publicação automática ou infraestrutura produtiva
foi criado. Instalação/correção técnica não equivale a validação operacional ou F08.

## 20. Git Final State

Conferência final: branch `feat/bk-019-product-analytcs`, HEAD `5cafbf9`, histórico
inalterado e índice vazio. Working tree contém os sete arquivos da seção 17 e a
alteração preexistente de `activation.js`, com hash dos bytes idêntico ao baseline.
`git diff --check` passou. O diff rastreado mostra três arquivos; os quatro arquivos novos também foram
lidos e revisados, sem staging. O stat completo consta do JSON de evidências.
Nenhuma migration/gate alterado. Não houve commit, stage, push, merge, PR, rebase,
amend ou comando destrutivo.

A suíte removeu `test_clarus_f07_rv1` e o clone de restore; foi confirmada ausência
de bancos de teste remanescentes desse namespace e de outras conexões cliente.
O container dedicado foi devolvido ao estado inicial parado. O banco-base
`clarus_f07_rv1` foi conservado; nenhum banco de desenvolvimento foi removido.
Logs/JUnit foram preservados em `.pytest_cache/f07-rv1/` (ignorados pelo Git), com
hashes no JSON desta entrega. A revisão deve incluir os quatro arquivos novos,
que não aparecem em `git diff` enquanto permanecerem untracked.

## 21. Final Status

**F07 RV1 REMEDIATED — READY FOR FOCUSED INDEPENDENT REVIEW**

Critérios técnicos demonstrados na topologia local declarada. Dependências de
armazenamento, topologia, capacidade, autorização F08 e revisão independente
continuam separadas e não são aprovadas por esta entrega.
