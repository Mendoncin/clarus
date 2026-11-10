# BK-019-F07 — preparação operacional

**Não existe produção do Clarus.** Este documento prepara procedimentos para
operadores futuros autorizados. Nenhum scheduler, backup externo, canal de alerta,
cutover, domínio, aprovação humana ou autorização F08 é atestado aqui.
Resultados locais constam separadamente no [relatório](bk-019-f07-implementation-report.md).

## Autoridade e reconciliação documental

Prevalecem BK-019 original, decisões aprovadas no briefing F07, repositório,
pré-análise integral, matriz §22 e recomendações complementares, nessa ordem.
O briefing é a fonte disponível para D-01–D-17. A pré-análise integral, sua matriz
§22 e seu plano original não foram encontrados na busca em arquivos do projeto,
artefatos `/tmp` e nomes locais disponíveis. Não se atribui conteúdo nem IDs a
esse documento ausente. A [matriz provisória](bk-019-f07-adversarial-matrix.md)
usa IDs locais explicitamente diferentes dos originais. A associação individual
das decisões dentro dos grupos fornecidos exige confronto posterior com o original;
isso não autoriza reabrir as decisões aprovadas.

Foram consultados os relatórios F05 (inclusive structural/alignment e RR), F06,
o encerramento D10, o patch F06 de retirada, os runbooks de retenção/preparação,
Analytics, ledger/migrations e os modelos/serviços/testes efetivos. Documentos
F01–F06 são evidência histórica, não procedimentos operacionais executados agora.
Este runbook F07 substitui as instruções operacionais que ainda diziam manter v1.

## Arquitetura efetiva e limites

- API de consumo BK-016: somente `/api/v2/integration/`. Administração
  `/api/integrations/` mantém seus contratos. Autenticação, credenciais, sessões,
  PK/FK, histórico e `external_user_id` são compartilhados e preservados.
- Preparação usa `prepare_cohort_retention`: Institution → advisory global da
  F05; dois meses de evento por coorte consumidora; sem eventos privados como critério.
- Cleanup usa autocommit e transações por Institution/mês de evento. A ordem
  Institution → global da F05 continua. A fase inicial global termina antes dessas
  transações. Não envolver cleanup em uma transação externa.
- Publicação H/F/T permanece manual via `analytics_cohorts`, restrita ao processo
  de servidor. Gates existentes, perfis e aprovações permanecem fechados.
- Writers v4 e H/F/T consultam checkpoint e journal externos antes de novo sorteio.
  Depois da trava Institution, adquirem a trava global de cobertura F05 e então
  a trava global de publicação `1900701`, evitando inversão entre v4 e T.
  A leitura HTTP não publica, prepara, limpa, reconcilia nem cobra.
- `audit_analytics_ledger` usa transação PostgreSQL REPEATABLE READ / READ ONLY.
  `recover_analytics_snapshot` usa somente células já protegidas e material
  operacional autenticado, sem consultar perguntas ou chamar o mecanismo de ruído.
- Nenhum novo serviço cloud, Celery Beat, integração de alertas ou endpoint foi criado.

## Preparação mensal, UTC e marcos

A âncora comprovada no código/runbook F05 é **00:00 UTC do primeiro dia da coorte
consumidora**, com preparação **estritamente anterior**. Ela decorre do início da
janela da coorte de primeiro USER, não do mês de evento isolado. Cada coorte pode
consumir marcas em seu próprio mês e nos primeiros W=7 dias do seguinte. A primeira
publicação é elegível no fechamento + W + 1 dias. Não antecipar a publicação.

Sem pré-análise integral, D−10/D−5/D−2 são aplicados explicitamente a esse prazo
F05 comprovado; a correspondência textual com a pré-análise está pendente. Exemplo
de calendário, **não execução**: coorte 2029-01, prazo 2029-01-01T00:00:00Z;
marcos 2028-12-22, 2028-12-27 e 2028-12-30, todos 00:00 UTC.

O scheduler nativo da infraestrutura futura deverá calcular esses marcos em UTC:

| Marco | Ação documentada |
| --- | --- |
| D−10 | Preparar todas as instituições; conferir exit code e evento final |
| D−5 | Repetir de forma idempotente; executar verificação independente |
| D−2 | Repetir e verificar; escalar qualquer falha ainda antes do prazo |
| Antes de D | Verificar a coorte explícita para evitar mudança de alvo na virada |
| Em/depois de D | Não preparar a coorte perdida; registrar falha e preparar futuras |

Comandos de servidor (sem acesso HTTP, sem data falsa/force):

```bash
python backend/manage.py prepare_thematic_retention --all-institutions --next-cohort
python backend/manage.py prepare_thematic_retention --all-institutions --next-cohort --verify
python backend/manage.py prepare_thematic_retention --all-institutions --cohort YYYY-MM --verify
python backend/manage.py prepare_thematic_retention --institution ID --cohort YYYY-MM
```

`ID` e `YYYY-MM` são parâmetros a preencher, não valores de ambiente presumidos.
Exige exatamente um seletor de instituição e um de coorte. Combinações ambíguas
são recusadas inclusive via `call_command`. `--all-institutions` inclui inativas e
não consulta atividade, marcas ou volume de mensagens. `--next-cohort` usa o
próximo mês do relógio UTC efetivo monotônico da F05 e o helper de calendário existente.

Cada instituição confirma sua transação independentemente. Falhas locais não
cancelam instituições bem sucedidas. O resumo agrega examinadas, sucessos, falhas,
coorte e motivos; execução incompleta termina com exit 1. Nenhuma exceção privada
é impressa. Para diagnóstico interno, executar `--institution ID --verify` com
inventário institucional autorizado; os eventos agregados não exportam IDs privados.

`--verify` usa SELECTs em transação READ ONLY e nunca chama preparação, cleanup,
relógio observacional com escrita, cobertura, classificação ou publicação. Verifica
propriedade temporal/ownership, preparação anterior à coorte, dois escopos e prazo
persistido viável até a primeira publicação. Não atesta frota, scheduler ou certificação.
Múltiplas instituições são verificadas em transações independentes; não é snapshot
atômico de toda a frota sob mudanças administrativas concorrentes. Repetir o preflight
com inventário estabilizado. Instituições criadas depois precisam de preparo futuro.

Não reabrir prazo expirado, certificar retrospectivamente, apagar escopos ou aumentar
retenção para contornar falha. Mesmo uma repetição após o início não transforma
preparo perdido em válido. `--verify` de preparação válida continua sendo leitura.

## Cleanup isolado

**Única invocação aprovada para o futuro scheduler de retenção:**

```bash
python backend/manage.py analytics_monthly --cleanup-only
```

Não agendar `analytics_monthly` sem essa opção: seu modo histórico inclui tentativa
de publicação v4. `--cleanup-only --month` e combinações com `--check-retention` são
recusadas. Não usar `analytics_cohorts` em scheduler. Não há novo agendamento instalado.

A configuração é validada antes da limpeza; divergência no histórico operacional
interrompe a execução global. Falha de um escopo Institution/mês reverte apenas sua
transação, registra motivo agregado e continua os outros escopos seguros. Falha de
conexão na enumeração pode impedir continuação; os commits anteriores permanecem.
Status final parcial/falho e exit 1 impedem falso sucesso. Contadores tradicionais
são mantidos por compatibilidade; somente escopos confirmados entram nas contagens.

Cleanup não prepara coortes, não habilita v4/v5, não reserva orçamento e não altera
snapshots protegidos. Atribuição do consumidor, prazo mínimo persistido, NULL legado,
expiração monotônica e a correção HIGH F05 são preservados. Uma marca necessária a
coorte posterior não é eliminada pelo prazo de outra coorte. Repetir após corrigir
falhas, sem envolvimento em transação externa nem promessa de sucesso parcial global.

## Auditoria do ledger

```bash
python backend/manage.py audit_analytics_ledger --local-only
python backend/manage.py audit_analytics_ledger
python backend/manage.py audit_analytics_ledger --local-only --export-candidate CAMINHO_NOVO
```

O primeiro verifica consistência local e **não atesta atualidade**. O segundo também
exige checkpoint/journal externos. Ausência/divergência é achado e exit 1. O terceiro
cria arquivo candidato exclusivo; não sobrescreve arquivo existente, não configura
settings, não atualiza âncora e não reconcilia banco. Proteger diretório/ACL do arquivo.
Nenhum desses modos escreve no banco. Não executar dentro de uma transação externa.

Verifica evidência de releases, unicidade H/F/T, família/mês, digest/perfil/custo,
composição e teto, snapshots faltantes ou determinísticos incompatíveis, vínculos
v4 e triggers append-only habilitados. Releases legadas de custo desconhecido e
snapshots antigos ausentes são achados, sem inventar custo/material para recuperação.
Diferenças de qualquer coluna de release e dos metadados/payloads de snapshots
aparecem no confronto com a âncora. Coerência local não detecta sozinha um rollback
coerente de todo o banco, nem atesta um DBA/owner capaz de remover evidência.

Exportar em frota de writers drenada, uma única versão de código, backup consistente
e processo externo aprovado. A auditoria é deliberadamente conservadora e consulta
evidência de toda a instalação; medir custo/locks em clone representativo. Não há
resultado de throughput representativo nesta entrega.

## Âncora externa e journal de intenções

Dependências ainda **não configuradas operacionalmente**:

- `CLARUS_ANALYTICS_INTEGRITY_ANCHOR`: caminho de arquivo confiável independente.
- `CLARUS_ANALYTICS_INTEGRITY_ANCHOR_SHA256`: digest esperado entregue por autoridade
  externa ao banco, a partir do **último** checkpoint aceito, com proteção contra replay.
- `CLARUS_ANALYTICS_INTEGRITY_JOURNAL`: arquivo externo existente, durável e acessível
  ao processo autorizado, que jamais volte junto com restauração do banco.
- `CLARUS_ANALYTICS_INTEGRITY_JOURNAL_ID`: identidade estável do journal, protegida
  fora do banco e vinculada à âncora.

Não colocar isso em tabela do banco, argumento de request, flag de admin ou simples
confirmação humana. O implementador futuro deve comprovar a autoridade, ACL, caminho
mais recente, identidade do ambiente, exclusão mútua, atomicidade e durabilidade do
armazenamento, inclusive em crash/failover. O código não descobre nem provisiona
provedor, não garante semântica de lock em NFS/objeto e não atesta armazenamento real.
Sem essas garantias, manter publicação fechada mesmo com testes locais aprovados.

Formato `clarus.ledger-anchor.v1`: `schema`, `ledger_sha256`, `journal_id`, `entries`.
Cada entrada contém kind (v4/cohort), Institution administrativa, mês/família,
`release_sha256` canônico de todas as colunas e evidência de snapshots com
`definitions_version`, hash canônico do payload e `published_at` original UTC;
v4 também tem `policy_version`. O hash do ledger exclui a lista de snapshots para
permitir restaurar um snapshot ausente. Células, payloads e conteúdo privado não são
exportados: somente fingerprints e metadados operacionais. O pin cobre o arquivo
inteiro, inclusive os metadados necessários à reconstrução.

O journal precisa ser previamente provisionado pelo processo externo aprovado.
Cabeçalho JSONL: `schema=clarus.release-journal.v1` e `journal_id` configurado.
O programa não cria o arquivo nem inventa sua identidade. Cada linha posterior é
uma intenção permanente com kind/institution/month/family, head anterior e tentativa
opaca UUID. Locks de arquivo locais (POSIX flock / Windows msvcrt) serializam claims;
append + fsync ocorrem **antes do ruído**. Linha truncada, arquivo ausente, identidade
divergente, intenção repetida ou intenção que não consta no banco bloqueiam.

Uma tentativa abortada depois do claim **queima conservadoramente o período**;
não há comando de clear/retry-forçado. Não apagar linha, trocar journal ou produzir
novo checkpoint para contornar essa condição. Recuperar com evidência independente
suficiente e revisão própria; se a release/material não puderem ser recuperados,
publicação continua bloqueada. Isto sacrifica disponibilidade e exige procedimento
operacional externo para casos ambíguos, sem novo sorteio ou ledger fabricado.

Depois de uma nova release, o head anterior deixa de servir para outra publicação;
o processo externo deve registrar duravelmente o estado mais recente e entregar
novo pin confiável. Não automatizado aqui. Um journal de intenções impede o redraw
se houver crash/restauração **antes** desse avanço do checkpoint. Retroceder banco,
checkpoint e journal juntos invalida toda a premissa; backup do próprio banco nunca
basta. Não afirmar recuperação operacional real sem testar essas condições.

## Recuperação determinística restrita

```bash
python backend/manage.py recover_analytics_snapshot --institution ID --month YYYY-MM --family H
```

H/F/T são escolhas aceitas; isso é reconstrução interna de snapshot prévio, não
publicação nova nem autorização de exibição. Acesso ao processo e à role do banco
deve ser reservado ao operador; não existe endpoint nem switch de liberação.

Exige: release já contabilizada íntegra; células protegidas completas; W=7; head e
journal externos compatíveis; evidência externa do snapshot original; contrato
implementado de pós-processamento; hash e timestamp originais verificáveis. Executa
sob lock Institution/global e commit durável. Reconstrói exatamente o payload atual
ou o verificador histórico H/F explicitamente suportado, versão e timestamp da
publicação original. Não sobrescreve snapshot existente incompatível. Retry íntegro
retorna o mesmo registro e não cria nova release. IDs locais do snapshot não são
parte do contrato público e podem diferir após a reconstrução.

Sem ruído novo, leitura de dados brutos, célula fabricada, refund, nova cobrança ou
alteração de release. GET/HEAD continuam sem recuperação automática. Ledger v4 não
persiste vetor suficiente: snapshot v4 perdido **não é recuperável por este comando**.
Contratos desconhecidos, evidência incompleta e períodos nunca publicados falham.

## Eventos, heartbeat e alertas futuros

JSON por linha `clarus.operations.v1` em stdout: `operation`, `run_id` UUID aleatório,
`timestamp` ISO UTC terminado em Z, `state`, `duration_ms`, `period` ou null e totais
agregados documentados pelo comando. `started` abre uma execução; `completed`,
`partial` ou `failed` encerra. Duração usa relógio monotônico. Saída textual legada
de cleanup/publicação permanece; consumidor deve selecionar as linhas JSON pelo
schema e também verificar exit code. Não inferir sucesso apenas da última mensagem
textual. Exit 0 significa mecanismo concluído; exit 1 significa falha/incompletude,
inclusive auditoria divergente e recuperação recusada. Parser de argumentos também
pode terminar com erro antes de haver evento.

Operações: `retention_prepare`, `retention_verify`, `retention_cleanup`,
`ledger_audit`, `snapshot_recovery`, `cohort_publication`, `v4_publication`.
Motivos: `configuration`, `retention_integrity`, `infrastructure`, `concurrency`,
`operation_failed`, `deadline_missed`, `institution_unavailable`. SQLSTATE de deadlock,
serialization, lock-not-available e timeout é classificado como concorrência.
Auditoria usa `findings` estáveis como `external_ledger_mismatch`,
`external_spent_intent_missing`, `external_anchor_unavailable`,
`external_journal_unavailable`, `cohort_release_invalid` e `cohort_snapshot_missing`.

Nunca serializar `str(exception)`, traceback, SQL com parâmetros, perguntas, mensagens,
Feedback, credenciais/tokens, identidades externas, IDs de Conversation/Message,
vetores protegidos ou amostras de ruído. Os comandos convertem falhas em mensagens
fixas sem cadeia de exceções. Logs de banco/infra devem ser configurados e revisados
separadamente para não capturar parâmetros; essa configuração ainda não existe aqui.

| Condição | Contrato consumível pelo monitor futuro |
| --- | --- |
| Início | `started`, schema/operation/run_id válidos |
| Conclusão | Mesmo run_id, `completed`, failures=0 e exit 0 |
| Parcial | `partial`, failures>0 e exit 1; repetir apenas procedimentos seguros |
| Falha | `failed` ou exit não zero sem evento final; não considerar sucesso |
| Heartbeat perdido | Ausência de started na janela esperada ou falta de evento final |
| Prazo perdido | `deadline_missed` ou `--verify` falho no preflight antes de D |
| Ledger divergente | `ledger_audit` falho com achados; interromper publicação |
| Restore pendente | Âncora/journal ausente/divergente/intenção perdida; fail-closed |

Scheduler/monitor futuro precisa persistir heartbeat **fora deste banco**, correlacionar
run_id/exit code e alertar um canal formal ainda a escolher. A ausência de execução
não produz evento: precisa de detector externo independente. Definir timeout/SLO após
medição representativa, destinatário, responsabilidade e escalonamento antes da
ativação. Nenhum e-mail, webhook, Slack, telefone ou operador foi presumido.

## Preflight de implantação futura

Procedimento documentado, **não executado em produção**:

1. Registrar aprovação de implantação, versão exata, checksum dos artefatos e revisão
   independente. F08 é necessária para publicação; instalar código não habilita gates.
2. Inventariar ambientes/consumidores reais já conhecidos. A pesquisa nesta entrega
   não achou dependência externa confirmada, mas não atesta ambientes inacessíveis.
   Se surgir consumidor ativo v1, interromper o rollout afetado e obter autorização
   específica; não recolocar v1 em tráfego como atalho.
3. Verificar PostgreSQL suportado pela implantação escolhida, extensão `vector`,
   disponibilidade `gen_random_uuid()`, UTC/USE_TZ, sincronização de relógios, roles,
   privilégios de migration e capacidade de disco/WAL/índices. Não listar segredos.
4. `showmigrations`, `migrate --plan`, `check`, `makemigrations --check --dry-run`,
   integridade UUID/ledger e ausência de grants indevidos. Validar gates/perfis fechados.
5. Drenar writers/workers que compartilham tabelas; separar owner DDL e role da app.
   Configurar timeouts/limites após ensaio e inventariar inserts de escritores antigos.
6. Validar backup externo, journal, checkpoint mais recente e restore em clone
   descartável, conservando-os fora da fronteira de rollback. Sem evidência suficiente,
   não liberar publicação. Não executar manipulações destrutivas em banco persistente.
7. Registrar plano de locks/observação/abortagem, sem tempos fabricados.

Comandos futuros devem receber configuração do ambiente explicitamente autorizado;
as variáveis DB_* não podem apontar para banco persistente durante ensaios.

## Ordem de implantação e postflight

1. Ensaio representativo e backup/restauração demonstrados; drain de writers.
2. Aplicar migrations compatíveis. Somente após sucesso integral de backfill/contract
   servir o backend com UUIDs. Preservar PK/FK e sessões.
3. Instalar backend F07 e frontend/estáticos F06 compatíveis como unidade coordenada.
   Não servir um binário anterior vulnerável durante rolling update. Interromper ou
   drenar o rollout se a topologia não conseguir garantir isso.
4. Publicar estáticos e dependências `?v=f06`; expirar caches/CDN/service workers
   existentes conforme topologia escolhida e exigir recarga do cliente. Não há CDN
   presumida. HTML Chat/Widget não cacheável; não compartilhar payloads privados.
5. Conferir ausência de v1 em todos os ingressos, métodos, aliases e OpenAPI, inclusive
   sem slash. A ausência no código local não prova bloqueio externo em ambiente real.
6. Smoke autorizado v2: sessão existente e renovada, external_user_id inalterado,
   histórico UUID, nova pergunta com provedor simulado no ensaio, Feedback, erros
   uniformes, outra instituição/identidade sem acesso. Chat/Widget com UUIDs e histórico.
7. Confirmar migrations aplicadas, unicidade/non-null/UUIDv4, PK/FK/histórico preservados,
   ledger e snapshots íntegros. Não imprimir mapa PK↔UUID.
8. Preparar coortes futuras e verificar todas as instituições; somente depois instalar
   scheduler nativo e monitor com autorização operacional específica. Nunca agendar
   publicação. Comprovar backup/checkpoint/journal e alerta antes de operação.
9. Revalidar gates fechados, perfis não aprovados ausentes e inexistência de publicação
   durante deploy, medição, verificação ou monitoramento.

## Migrations 0015–0017 e medição

Não alteradas nesta entrega. Ver [runbook F06](bk-019-f06-runbook.md) para SQL e
limites exatos já implementados. `0015` faz expand nullable/unique, defaults Python
uuid4 e PostgreSQL gen_random_uuid. Inserts antigos que omitem coluna recebem UUID;
inserts que enviam NULL precisam de upgrade/drain antes do contract. `0016` faz
backfill não atômico em lotes de até 1000, cada UUID independente, lock de linha e
condição `IS NULL`; falha intermediária conserva lotes anteriores e retomada trata
somente NULLs. Colisão falha por constraint, sem sobrescrever UUID atribuído. `0017`
faz non-null/check UUIDv4/imutabilidade atomicamente; falha reverte esse estágio.

DDL unique/index, validações/NOT NULL e backfill podem aguardar locks e gerar WAL,
I/O, bloat e pressão de réplica. Não converter essas migrations em novas estratégias
por conveniência. Preservar índices e constraints; o PK/FK continua inteiro interno.
A reversão de 0017 com dados é bloqueada. Rollback de schema/população não é plano
para retorno de binário vulnerável.

Em staging/clone **representativo e descartável**, registrar:

| Medida | Procedimento / evidência a coletar |
| --- | --- |
| Volume | Contagens agregadas e pg_total_relation_size; nunca exportar conteúdo |
| Duração | Relógio monotônico em torno de migrate; resultado por estágio |
| Lock wait | Amostrar pg_stat_activity/pg_locks sem query text/params; wait_event e duração |
| Backfill | Volume real por lote e totais; null/duplicate/version checks agregados |
| Concorrência | Writers sintéticos omissão/NULL, interrupção e retomada; sem provedor real |
| Recursos | CPU/memória/I/O/WAL/disco pelo mecanismo disponível na infraestrutura escolhida |
| Preparação/cleanup | Eventos, duração, população ativa/inativa, falhas e retries |
| Ledger/recuperação | Auditoria, exclusão somente em clone, recuperação e confronto de hashes |
| Restore antigo | Banco anterior com checkpoint/journal preservados; comprovar bloqueio |

Não reduzir constraints/timeouts para esconder falha. Medições locais sintéticas não
aprovam capacidade, locks ou desempenho representativos. Resultados reais continuam
pendentes; tamanhos, tempos e throughput não são inventados.

## Stop conditions e correção para frente

Interromper o caminho afetado diante de migration incompatível, histórico corrompido,
ledger divergente, âncora/journal ausente ou obsoleto, intenção sem release, IDs públicos
inteiros, perda de autenticação/isolamento, preparação retroativa, cleanup publicando,
retenção prematura, tentativa de abrir gates ou retorno de versão vulnerável.
Outras operações independentes podem continuar se comprovadamente seguras.

O mínimo de código para servir tráfego após o corte é **a revisão F07 revisada contendo
retirada de v1 + contratos UUID F06 e suas migrations completas**. Ainda sem commit,
o identificador exato será fixado na revisão independente. `5ed9a21` sozinho preserva
v1 e não satisfaz esse mínimo. Nenhuma versão anterior que reexponha inteiros pode
voltar ao tráfego. Preferir correção para frente, suspender o serviço afetado ou servir
indisponibilidade segura, mantendo UUIDs, credenciais, sessões e ledger. Não existe
flag, adapter, redirect, resolver público ou mecanismo de reativação v1.

## Dependências e aprovação F08

Faltam infraestrutura escolhida, staging representativo, roles/ACL, scheduler nativo,
monitor/heartbeat/alertas, backup externo, durabilidade do journal e governança de
checkpoint atual, ensaio de restore real, política de cache/ingresso, inventário de
consumidores dos ambientes acessíveis e operadores formalizados. Falta certificação
humana independente F05. Aceitação dos riscos pessoa-vs-Conversation, Feedback exato,
metadados secundários, domínio e publicação permanece F08.

Código implementado, teste aprovado, infraestrutura configurada, operação validada,
deploy executado e publicação autorizada são estados distintos. Esta entrega só
pode atestar os dois primeiros nos limites registrados, nunca os quatro seguintes.
