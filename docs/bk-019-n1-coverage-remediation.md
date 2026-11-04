# BK-019 N1 — cobertura operacional independente

Implementação para revisão independente, **RELEASE DISABLED**. Captura, Activity,
Themes e suas aprovações continuam desligadas; perfil numérico de produção continua
`None`; nenhum domínio de produção foi habilitado. Este trabalho não autoriza
publicação, deployment de captura ou aceitação de riscos de Feedback/D10.

## 1. Baseline e reprodução executada

Branch inicial `feat/bk-019-product-analytcs`, HEAD
`453ec42093535bbd9f38fd774c3be8b8077d8639`, árvore limpa. Sem mudança de branch,
commit, staging, push, PR, amend, merge ou rebase nesta implementação.

Antes de alterar runtime/modelos, foi criado e executado:

```bash
python3 /tmp/clarus-run.py -m pytest backend/tests/test_knowledge_gap_coverage.py::test_pre_fix_n1_oracle_reproduction -q -s
```

**1 passed, 6,48 s**, PostgreSQL/pgvector isolado. Log:
`/tmp/clarus-n1-before.log`. O teste instalou a MESMA função classificadora nos
dois mundos: uma entrada sintética dispara uma exceção; demais entradas usam o
classificador real. Vinte Conversations comuns fornecem classificações válidas;
apenas o segundo mundo adiciona uma Conversation completa que falha. Ambos
começam com o mesmo tenant/Assistant, políticas, relógio, ruído acoplado de teste
e ledger sem release. O primeiro resultado foi `classified`, o segundo
`not_classified`; metadados de publicação e política eram iguais.

Não foi demonstrada uma pergunta real explorável. A evidência é uma reprodução
executada com falha sintética, não uma exploração de produção. O teste foi
convertido em regressão pós-correção, sem manter um teste que aceite o vazamento.

## 2. Causa e correção

`capture()` criava `KnowledgeGapCoverageFailure` após erro individual, captura
desligada ou retenção vencida. `knowledge_context()` consultava a existência do
marcador institucional/mês/taxonomia antes de chamar o mecanismo estatístico e
retornava `not_classified`. Uma contribuição podia bloquear todos os temas,
inclusive classificações válidas de outros Assistants. O marcador não precisava
conter texto ou ID de Conversation para revelar a existência do evento.

A consulta foi removida do fluxo público. Todos os leitores/escritores foram
inspecionados: o modelo permanece apenas como diagnóstico interno e marcador
legado de expurgo; não governa disponibilidade ou resultados novos. A migration
histórica 0007 permanece intacta, inclusive seus prazos conservadores já gravados.

## 3. Modelo operacional mínimo

`conversations/0008_knowledge_gap_capture_interval` cria somente
`KnowledgeGapCaptureInterval`, global como a flag de captura existente:

- `taxonomy_version`, `revision`: versão da taxonomia e rótulo público do deployment;
- `enabled`: configuração habilitada/desabilitada;
- `started_at`, `ended_at`: intervalo UTC `[início,fim)`, com fim aberto somente no corrente;
- `recorded_at`: instante imutável de registro;
- `certified`: atestação operacional independente ao fechar o intervalo;
- `published_retention_days`, `unpublished_retention_days`: política pública congelada;
- `retention_checked_at`: marco temporal operacional monotônico, explicado abaixo.

Constraints PostgreSQL: intervalo positivo; certificação somente em intervalo
fechado; limites 30/45 e revisão/taxonomia válidas; um único intervalo aberto;
exclusão GiST de ranges sobrepostos; marco temporal dentro do intervalo. Intervalos
adjacentes são permitidos. O índice de versão/início auxilia avaliação temporal.
Não é necessária extensão adicional: o índice usa o tipo range nativo PostgreSQL.

Um trigger impede exclusão e alteração de históricos fechados. No intervalo
aberto, permite somente fechamento/certificação ou avanço do marco operacional,
sem mudar início, configuração ou instante de registro. O banco é uma segunda
barreira, além do serviço. Reversão vazia é permitida; com histórico preenchido,
a migration bloqueia a reversão antes de descartar a evidência.

A migration é schema-only. Não cria períodos habilitados/desabilitados, não usa
tráfego, marcas, falhas, epochs, snapshots ou settings atuais para backfill.
Migrations 0006/0007 não foram editadas. Não há configuração nova por Assistant.

## 4. Lifecycle confiável e limites de verificação

Serviço: `knowledge_gap_coverage.record_transition()`. Comando exclusivamente de
servidor: `knowledge_gap_capture`. Não há endpoint, permissão institucional,
Widget, Integration ou controle novo no painel.

O serviço exige atestação explícita de workers drenados, valida settings e revisão,
adquire `pg_advisory_xact_lock(190019, 1)`, toma o timestamp UTC DEPOIS da espera,
fecha o intervalo corrente e abre outro atomicamente. Não aceita datas fornecidas
pelo chamador. Recuo de relógio, reabertura e sobreposição são rejeitados.

Um intervalo novo é SEMPRE provisório (`certified=False`). Não autoriza publicação
mensal, mesmo que `enabled=True`. Para certificar um intervalo passado, um operador
precisa fechá-lo mediante atestação independente da estabilidade da configuração
em TODO esse intervalo. Rotação com a mesma configuração permite certificar um
mês sem trocar a taxonomia nem o perfil DP. Intervalos fechados não podem ser
certificados retrospectivamente por edição.

**O comando não descobre nem verifica automaticamente a frota.**
`--attest-workers-quiesced` e `--certify-previous` são afirmações do operador
confiável, não prova automática de cada processo. Um deployment misto, mudança
não registrada ou integridade desconhecida NÃO deve ser certificado. Deve ser
fechado sem `--certify-previous`; os meses afetados permanecem indisponíveis.
Isso inclui incerteza após o mês que possa ter afetado retenção/integridade antes
da primeira publicação. Falhas individuais de classificação não são motivo para
mudar essa certificação: configuração operacional e completude são diferentes.

A flag global continua como gate superior. Captura requer registro compatível com
flag, revisão, taxonomia e prazos do worker; resposta/evento precisa pertencer a
intervalo habilitado da mesma revisão. Configuração ausente/incompatível não
captura nem fabrica história. Availability nova também falha fechada quando o
worker não corresponde à configuração operacional corrente.

### Procedimento de implantação/rotação, sujeito a autorização separada

1. Manter divulgação fechada. Drenar todos os workers antigos e o tráfego em voo.
2. Aplicar migrations pelo procedimento normal, com captura ainda desligada.
3. Preparar configuração revisada e idêntica em TODOS os workers: booleano de
   captura, `CLARUS_KNOWLEDGE_CAPTURE_REVISION` não vazio e prazos autorizados.
   O default de revisão é vazio e nenhuma habilitação foi realizada nesta tarefa.
4. Antes de admitir tráfego, registrar a configuração efetiva no ambiente correto:

   ```bash
   python backend/manage.py knowledge_gap_capture --attest-workers-quiesced --settings=config.settings.production
   python backend/manage.py knowledge_gap_capture --check --settings=config.settings.production
   ```

   Não há opção CLI que habilite captura/publicação ou aceite uma data passada.
   Rodar `--check` em um processo não comprova sozinho a configuração da frota.
5. Só admitir tráfego depois da verificação independente do deployment completo.
6. Após um intervalo de configuração reconhecidamente estável, drenar novamente
   e fechar/certificar antes de depender de cobertura mensal:

   ```bash
   python backend/manage.py knowledge_gap_capture --attest-workers-quiesced --certify-previous --settings=config.settings.production
   ```

   Isso abre outro intervalo provisório adjacente. Não é um scheduler instalado.
7. Se a estabilidade anterior é desconhecida, omitir `--certify-previous`. Não
   inferir estabilidade por ausência de falhas ou por sucesso de perguntas.
8. Um período iniciado no meio do mês não cobre retroativamente o mês inteiro.
   Publicação ainda exige mês fechado + sete dias UTC, retenção, aprovações e DP.

Esse procedimento pode ser manual no ambiente existente; não há infraestrutura
nova de observabilidade, registro de workers ou job automático. Antes de produção,
a operação precisa fornecer a evidência externa exigida ou manter os períodos
sem certificação. Não foi inspecionado nem alterado o deployment de produção.

## 5. Captura e recuperação

`capture()` mantém Institution -> lock operacional global, valida ownership,
Conversation da resposta, epoch, configuração e retenção. A chamada ao provedor
continua fora desses locks. Normalização, gramática, classificador, taxonomia e
regra formal de fallback permanecem idênticos por AST ao HEAD inicial.

Classificação e persistência de marca ficam em savepoint INTERNO aos locks. Uma
exceção reverte somente essa contribuição; os locks do pai sobrevivem à falha.
A recuperação grava apenas diagnóstico privado, com trava institucional/global
revalidada, sem texto/razão privada no log. Não tenta inventar uma marca positiva
nem recriar `unknown` após expiração. Se o diagnóstico também falhar, há somente
log fixo. USER/ASSISTANT persistidas e resposta de Chat/Widget/Integration continuam
funcionando. Ownership inválido não escreve diagnóstico em tenant errado.

`unknown` normal continua não publicável. Uma exceção produz zero contribuição
temática válida e não invalida marcas de outras Conversations. Há nova checagem
imediatamente antes da escrita para impedir cruzar o instante de expiração durante
a classificação. Nenhum erro individual cria/fecha/certifica intervalos.

## 6. Disponibilidade mensal e retenção

Para `[primeiro_dia_UTC, primeiro_dia_seguinte_UTC)`, a disponibilidade exige
cobertura contínua por intervalos habilitados, fechados, certificados e da taxonomia
compatível. Gaps, intervalo desabilitado/desconhecido/provisório ou epoch/domínio
incompatível geram indisponibilidade, independentemente de zero ou muitos eventos.
Não existe consulta pública a falhas, volume, unknown ou categorias privadas.

A política de retenção prospectiva considera os menores prazos independentemente
registrados desde o início do mês até a avaliação, inclusive revisões durante
períodos desabilitados. O primeiro evento privado não escolhe mais qual revisão
válida vale para o mês. Mudanças em settings sem transição são incompatibilidade
operacional, não uma revisão autorizada da política prospectiva. A limpeza rejeita
essa incompatibilidade antes de enumerar/excluir marcas, sem afirmar sucesso sob
uma política local não registrada.

`mark_deadline()` preserva o mínimo já persistido; nunca estende prazos. Meses
legados sem timeline continuam sujeitos ao expurgo conservador anterior e não
ganham cobertura pública. Prazos antigos encurtados por falhas permanecem intactos;
não se restauram marcas nem classificações apagadas. O avaliador público usa o
prazo derivado da história operacional/publicações, não a existência de escopos
criados por eventos. A cobertura prospectiva começa sem backdating, excluindo os
meses legados que não têm essa evidência independente.

Para impedir reativação após recuo do relógio, relatórios/limpeza avançam um marco
global monotônico em `retention_checked_at`. A limpeza faz isso ANTES de enumerar
escopos, inclusive com zero marcas. A captura privada apenas lê esse marco e
NUNCA o avança. Assim, a decisão temporal não depende de haver uma pergunta/falha.
As transições operacionais não podem fechar um intervalo antes desse marco.

Ordem de locks: Institution (quando pertinente) -> advisory global. Transições
operacionais tomam somente o global; não há aquisição inversa de Institution.
Nenhum lock abrange chamada externa. O lock global exclusivo serializa esse trecho
curto entre tenants; capacidade/latência em carga não foi aferida nesta tarefa.

## 7. Compatibilidade DP, releases e resposta conjunta

Com contexto operacional independente C, a saída temática é
`g(C, histograma_protegido)`. Indisponibilidade vem de C; `classified` versus
`insufficient_data` e a lista de recorrências vêm do pós-processamento protegido.
`coverage="partial"` e taxonomy_version são metadados fixos desse contrato.

O pré-processamento local de uma contribuição malsucedida pode resultar em vetor
zero, sem afetar outras Conversations. A sensibilidade L1 ≤ 1, o clipping, o ruído
bilateral, os bins zero, o filtro de categorias aprovadas e a composição permanecem
inalterados. Não há uma nova métrica pública de qualidade ou orçamento escondido.
A unidade continua Conversation/mês, não pessoa. Feedback, D10, timing e demais
exclusões do escopo formal continuam separados; não se alega DP da plataforma.

`kg-op1` é uma versão ESTÁTICA da política de disponibilidade, anexada ao rótulo
de publicação. O perfil numérico, sua fingerprint e `reporting_version` não mudam.
Snapshots anteriores com a política numérica compatível continuam podendo fornecer
atividade/fallback válidos, mas TODOS os detalhes temáticos antigos são mascarados
uniformemente como `withheld_by_policy`, sem examinar seu antigo status/categorias
para escolher a máscara. O estado publicado/timestamp originais são preservados.

Payloads armazenados, releases e custos não são reescritos. Não há novo draw para
mês consumido, nem refund de orçamento porque temas eram indisponíveis. Publicações
novas usam o sufixo; GETs/reinícios reutilizam o mesmo snapshot. Incompatibilidades
numéricas conservam o bloqueio anterior. Inferências já realizadas não são desfeitas.

## 8. API e painel

Mantidos endpoint, filtros, campos e enums: `classified`, `insufficient_data`,
`not_classified`, `not_consolidated`, `withheld_by_policy`. OpenAPI esclarece a
separação entre cobertura operacional e completude, sem expor registros internos.
O painel usa metodologia fixa sobre classificações válidas e cobertura parcial;
ausência de temas não significa ausência de perguntas/lacunas. Não há badge de
falhas, motivo privado, contagem de erros ou nova interface. Deduplicação de requests,
proteção contra respostas obsoletas, CSP, acessibilidade e renderização por texto
permanecem. A regressão vizinha compara JSON, headers, metadados e lista temática,
não apenas o enum. Para casos com mais contribuições válidas, valem os testes DP,
não uma exigência indevida de igualdade numérica.

## 9. Testes e verificação

Reprodução pré-fix executada: 1 passed, 6,48 s. Rodada inicial pós-fix: 160 passed,
10 failed, por expectativas antigas de falha pública e mudanças de configuração
sem transição. Essas expectativas foram substituídas preservando as verificações
de contenção, retenção e classificação. Rodada ajustada: 132 passed, 24,75 s.
Rodada ampliada R1/R2/N2/N1/retenção/API: 541 passed, 77,06 s.
Rodada N1: 48 passed, 22,04 s. Reforço final lifecycle/schema: 31 passed, 5,34 s.
O caso adicional de deployment desconhecido após o mês integra a suíte final.
Erros de import durante a edição foram apontados pelo Ruff e corrigidos antes
das rodadas verdes; nenhuma alteração foi feita no mecanismo matemático para
acomodar testes.

### Matriz N1 executada

| Caso | Evidência real |
|---|---|
| N1-A | `test_n1_a_failed_contribution_has_identical_thematic_joint_output`: API JSON inteira e headers iguais com uma falha sintética; histogramas válidos preservados. |
| N1-B | `test_n1_b_multiple_failed_contributions_leave_valid_theme_inputs_intact`: 2 e 20 contribuições que falham, sem trocar disponibilidade/metadados. |
| N1-C | `test_n1_c_d_enabled_disabled_and_partial_months`: estado operacional desabilitado impede cobertura; nenhum gate de volume. |
| N1-D | Mesmo teste + `test_unknown_or_incompatible_history_is_unavailable`: mês parcial, gap, taxonomia e certificação. |
| N1-E | Lifecycle operacional, rejeição de backdating e transições simultâneas; comparação exata da timeline antes/depois das contribuições privadas. |
| N1-F | `test_n1_f_zero_traffic_timeline_is_created_only_by_operator` e `test_private_turns_never_initialize_operational_history`. |
| N1-G | Corrida real de falha/recuperação/publicação; `pg_blocking_pids` comprova transição esperando o commit da publicação; política/retention races preservadas. |
| N1-H | `test_n1_h_late_diagnostics_do_not_change_snapshot_or_spend_again`: payload/release estáveis e nova amostragem proibida. |
| N1-I | `test_n1_i_other_tenant_failure_does_not_change_report_or_budget`. |
| N1-J | `test_n1_j_failure_does_not_discard_other_assistant_contributions`; filtro Assistant continua 400. |
| N1-K | JSON/headers, estados/lista/cobertura/metadados; falhas de classificação, storage e diagnóstico; query audit sem CoverageFailure; máscara uniforme dos três estados antigos. |
| N1-L | História habilitada não vence flags/aprovações; API e comando não criam snapshots/releases. |
| N1-M | Suíte completa PostgreSQL/pgvector e regressões R1/R2/N2/retenção, Node, Chrome e OpenAPI. |

### Comandos e resultados finais

O runner `/tmp/clarus-run.py` usa o venv Windows e PostgreSQL/pgvector 18 isolado
existente (`clarus-bk012-postgres`, porta 55432), sem imprimir credenciais. Nenhum
PostgreSQL nativo, container alheio ou segredo de desenvolvedor foi modificado.
Nenhuma chamada real OpenAI; pytest proíbe clientes reais e o browser usa provedores
mockados. A migration foi exercitada em bancos de teste, não no banco local
existente nem em produção.

| Comando executado | Resultado |
|---|---|
| `python3 /tmp/clarus-run.py -m pytest backend/tests/test_knowledge_gap_coverage.py::test_pre_fix_n1_oracle_reproduction -q -s` | Pré-fix: 1 passed, 6,48 s. Nome posteriormente convertido em regressão corrigida. |
| `python3 /tmp/clarus-run.py -m pytest backend/tests/test_knowledge_gap_coverage* backend/tests/test_knowledge_gap_retention* backend/tests/test_knowledge_gaps.py backend/tests/test_analytics_privacy* backend/tests/test_analytics_v4* backend/tests/test_n2* backend/tests/test_institution*analytics*.py -q` | Rodada ampliada: 541 passed, 77,06 s. |
| `python3 /tmp/clarus-run.py -m pytest backend/tests/test_knowledge_gap_coverage* backend/tests/test_knowledge_gap_retention* -q` | Rodada final de segurança: 103 passed, 32,36 s. |
| `python3 /tmp/clarus-run.py -m pytest -q` | FINAL: **1983 passed, 1 deselected, 388,61 s**. Primeira completa anterior aos dois últimos reforços: 1981 passed, 1 deselected, 311,44 s. |
| `node.exe --test --test-timeout=30000 backend/tests/js/*.test.mjs` | **207 passed, 0 failed**. |
| `python3 /tmp/clarus-run.py backend/tests/panel_browser_server.py` + `node.exe backend/tests/js/panel-browser-smoke.mjs` | Chrome real: **55 passed, 0 failed**. Shutdown explícito via endpoint de teste; banco/servidor temporários removidos. |
| `python3 /tmp/clarus-run.py -m pip check` | No broken requirements found. |
| `python3 /tmp/clarus-run.py backend/manage.py check` | No issues (0 silenced). |
| `python3 /tmp/clarus-run.py backend/manage.py makemigrations --check --dry-run` | No changes detected. |
| `python3 /tmp/clarus-run.py backend/manage.py spectacular --validate --fail-on-warn --file backend/.n1-schema-temp.yaml` | Exit 0, sem warnings; artefato temporário removido. |
| `python3 /tmp/clarus-run.py -m ruff check .` e `python3 /tmp/clarus-run.py -m ruff format --check .` | Passaram; 249 arquivos Python verificados, sem reformatação necessária. |
| `git -c core.safecrlf=false diff --check` | Exit 0. |

O teste Redis opt-in foi excluído pelo marcador padrão e não executado. SMTP
externo/leitor de tela não foram verificados. Node/Chrome passaram após a mudança
de metodologia; os reforços posteriores foram apenas backend e tiveram validação
focada + suíte Python completa repetida.

Smoke adicional em banco descartável exclusivo exercitou o comando interno e a
limpeza, sem habilitar captura sequer nesse harness: transições sem atestação ou
sem revisão retornaram CommandError/returncode 1, sem criar histórico. Registrou
apenas um intervalo OFF provisório, `--check` passou de false para true e ambas as
autorizações de publicação permaneceram false. Saída real da limpeza:

```text
status=success
completed_at=2026-11-03T18:01:00.296809Z
deleted_marks=0
processed_scopes=0
affected_scopes=0
```

Harness temporário e seu banco foram removidos. Log:
`/tmp/clarus-n1-command.log`. Logs de reprodução/suíte:
`/tmp/clarus-n1-before.log`, `/tmp/clarus-n1-focused.log`,
`/tmp/clarus-n1-final-security.log`, `/tmp/clarus-n1-full-final.log`,
`/tmp/clarus-n1-node.log`, `/tmp/clarus-n1-browser.log`,
`/tmp/clarus-n1-browser-server.log`.

## 10. Limitações e decisões pendentes

Não há defeito N1 conhecido no caminho validado; o status continua condicionado
à fonte operacional confiável. A certificação é manual/externa e não descoberta
automática da frota. Deployment desconhecido não pode ser certificado e não ganha
elegibilidade. A infraestrutura real não foi inspecionada nem ativada.
A contenção global é deliberadamente simples e não teve benchmark de carga.

Continuam pendentes: aprovação numérica/produto dos parâmetros R1/R2, revisão
independente da implementação N1, validação/aprovação temática independente e dos
domínios, retenção definitiva/agendamento, Feedback e D10. Não há aceite tácito de
riscos. Timing/estado operacional de rede e as superfícies residuais não ganham
uma alegação de DP de ponta a ponta. Toda comparação conjunta executada mantém
iguais o relógio/condições operacionais e a regra de falha entre os mundos.

Veredito: **N1 REMEDIATION COMPLETE WITH LIMITATIONS — RELEASE DISABLED**,
com os limites operacionais acima explícitos e os períodos não verificados
indisponíveis.


A conferência final do diff detectou cópia indevida de conteúdo entre quatro
documentos. O texto original foi restaurado e somente as notas N1 pertinentes
foram mantidas; nenhuma mudança de código resultou dessa correção documental.

## 11. Inventário e estado Git final

20 arquivos modificados + 11 criados = 31; nenhum removido.
Todos não commitados, sem staging. Branch/HEAD inicial preservados.

### Criados

- `backend/apps/conversations/knowledge_gap_coverage.py`
- `backend/apps/conversations/management/__init__.py`
- `backend/apps/conversations/management/commands/__init__.py`
- `backend/apps/conversations/management/commands/knowledge_gap_capture.py`
- `backend/apps/conversations/migrations/0008_knowledge_gap_capture_interval.py`
- `backend/tests/knowledge_gap_coverage_fixtures.py`
- `backend/tests/test_knowledge_gap_coverage.py`
- `backend/tests/test_knowledge_gap_coverage_concurrency.py`
- `backend/tests/test_knowledge_gap_coverage_lifecycle.py`
- `backend/tests/test_knowledge_gap_coverage_migrations.py`
- `docs/bk-019-n1-coverage-remediation.md`

### Modificados

- `README.md`
- `backend/apps/conversations/knowledge_gap_retention.py`
- `backend/apps/conversations/knowledge_gaps.py`
- `backend/apps/conversations/models.py`
- `backend/apps/institutions/analytics.py`
- `backend/apps/institutions/disclosure.py`
- `backend/apps/institutions/monthly.py`
- `backend/apps/web/templates/web/panel.html`
- `backend/config/settings/base.py`
- `backend/tests/js/panel-analytics.test.mjs`
- `backend/tests/knowledge_gap_fixtures.py`
- `backend/tests/test_knowledge_gap_retention.py`
- `backend/tests/test_knowledge_gap_retention_concurrency.py`
- `backend/tests/test_knowledge_gaps.py`
- `docs/analytics-disclosure-decision.md`
- `docs/architecture/api.md`
- `docs/architecture/conversations.md`
- `docs/architecture/knowledge-gap-categories-proposal.md`
- `docs/bk-019-d8-retention-remediation.md`
- `docs/bk-019-r1-r2-remediation.md`
