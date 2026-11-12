> **Atualização vinculante F08 / D-N1(a):** v5 é canônica; v4 é somente leitura
> histórica. `monthly.publish_month` e `privacy_accounting.reserve_release`
> foram retirados incondicionalmente. Nenhum gate, perfil, tarefa ou CLI reabre v4.
> Os trechos de protocolo v4 descrevem evidências históricas, sem autorização para
> produzir novas releases. Cleanup permanece independente. Nenhuma produção
> existe; este runbook prepara operação futura. Ver [aceitação F08](bk-019-f08-acceptance.md).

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
- O writer v5 H/F/T consulta checkpoint, journal e posição externos antes de novo sorteio. O writer v4 está retirado pela F08; sua evidência histórica continua auditável.
  Depois da trava Institution, o writer v5 adquire a trava global de cobertura F05
  e então a trava global de publicação `1900701`, preservando a ordem histórica.
  A leitura HTTP não publica, prepara, limpa, reconcilia nem cobra.
- `audit_analytics_ledger` adquire o advisory de sessão `1900701` antes de abrir
  sua transação PostgreSQL REPEATABLE READ / READ ONLY (RV1/F-01, abaixo).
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

Não agendar `analytics_monthly` sem essa opção: seu modo histórico percorre tentativas recusadas pelo writer v4 retirado, sem reserva ou publicação. `--cleanup-only --month` e combinações com `--check-retention` são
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

### Serialização da auditoria — RV1/F-01

O comando exige autocommit inicial e conexão direta ao PostgreSQL ou pool de
sessão. O backend precisa permanecer o mesmo entre as duas transações e o unlock;
**pool de transação/statement não é suportado** para este comando. A configuração
Django atual usa conexão direta, sem pool configurado. Não presumir que uma futura
topologia com proxy preserva essa condição. Locks de sessão sobrevivem a rollback.

Ordem dos writers e recuperação: transação → lock Institution → advisory de cobertura
`(190019, 1)` → advisory transacional `1900701` → consultas do ledger → arquivo journal
→ arquivo posição. Os arquivos são liberados entre as chamadas; `1900701` permanece
até o commit/rollback da transação mais externa. Intent e receipt são duráveis antes
do draw; resultado e receipt são duráveis antes do commit PostgreSQL.

Ordem do comando de auditoria: transação curta READ ONLY com `lock_timeout` local
→ `pg_advisory_lock(1900701)` de sessão → commit da transação de aquisição → nova
transação REPEATABLE READ READ ONLY → ledger → journal → posição → commit/rollback
da leitura → `pg_advisory_unlock(1900701)` em `finally`. A auditoria não adquire locks
Institution nem de cobertura, e nunca segura arquivo enquanto aguarda PostgreSQL.
O candidato é materializado sob a mesma leitura, mas gravado em arquivo novo apenas
após liberar o advisory. Aquisição transitória de locks não modifica dados/evidências.

O snapshot de REPEATABLE READ é estabelecido na primeira consulta que precisa dele.
Nesta sequência, o SELECT de configuração local da transação de leitura já ocorre
depois da obtenção do advisory e do descarte da transação de aquisição. O writer
anterior já terminou; novos writers não podem avançar o journal enquanto esse
advisory estiver retido. O snapshot permanece estável em todas as leituras do ledger.
Adicionar apenas `pg_advisory_xact_lock` dentro da antiga transação REPEATABLE READ
seria incorreto: o SELECT fixa snapshot antes da espera. O controle negativo RV1
demonstrou em PostgreSQL 18.6 release count=0 após o commit, contra count=1 na
sequência corrigida. A alternativa READ COMMITTED foi descartada para preservar
o isolamento aprovado, inclusive perante mudanças fora do protocolo.

Espera padrão por lock PostgreSQL: 5000 ms. O argumento operacional
`--lock-timeout-ms N` aceita 1..60000 ms, inclusive em `--local-only` e exportação.
O limite vale por aquisição; cada SQL da leitura tem também `statement_timeout=60s`.
Ambos são locais às transações e não persistem na conexão reutilizada. Não há retry
interno de publicação, intent ou resultado. O lock de arquivo mantém a recusa imediata
existente; não foi adicionada espera nem alterada sua classificação fail-closed.
Não há limite global de duração da auditoria: muitas consultas/arquivos grandes
podem prolongar a posse do advisory. Medir em clone representativo, controlar a
frequência e cancelar auditorias excessivas antes de operação futura. Os limites
SQL não garantem prazo de I/O do armazenamento ou de detecção de queda de rede.

| Situação | Resposta e procedimento |
| --- | --- |
| Writer ativo, contenção resolvida no limite | Auditoria espera sem tocar no journal; lê o estado após commit/rollback; nenhuma quarentena por espera |
| Timeout/cancelamento SQL | Evento `failed`, `code=concurrency`, exit não zero; sem findings de integridade fabricados e sem atestar conclusão |
| Exceção/rollback da leitura | Liberação em `finally`; não modifica releases, snapshots, custos, intents ou quarentena |
| Falha/cancelamento na aquisição, commit de aquisição incerto ou falha de unlock | Conexão fechada para impedir que lock de sessão retorne ao pool; nova auditoria exige sessão válida |
| Queda do processo | Encerramento da sessão libera advisory; arquivos liberados pelo SO. Queda de rede depende da detecção do servidor/topologia |
| Arquivo disputado apesar do advisory | Holder fora da serialização/armazenamento indisponível: comportamento anterior de `external_evidence_invalid`, sem retry ou liberação; investigar. Não equivale ao timeout PostgreSQL |
| Divergência real de base/cadeia/posição/conteúdo | Finding e bloqueio existentes preservados; escalar ao procedimento externo aprovado |
| Intent sem resultado ou resultado sem release após abort real | Quarentena institucional conservada; nenhum reaproveitamento, refund, redraw ou clear |

Para inspecionar contenção, consultar `pg_stat_activity`/`pg_locks` na instalação
autorizada, correlacionando sessão, `wait_event_type=Lock`, advisory `1900701` e
`granted`; evitar exportar query text/params. Espera não é evidência de corrupção.
Só repetir uma auditoria após resolver a causa operacional, com gates fechados.
Não executar force/clear, não repetir draw e não declarar reconciliação com base
apenas no banco. A função interna `audit_ledger` continua sendo um leitor de baixo
nível: writers/recovery já a chamam sob lock; diagnóstico concorrente deve usar o
comando serializado. Não invocá-la isoladamente para atestar um writer em andamento.

Ensaios e limites desta correção: [relatório RV1](bk-019-f07-rv1-remediation-report.md)
e [B17 atualizado](bk-019-f07-r01-r02-adversarial-matrix.md#b17--rv1f-01).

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

## Base externa, journal v2 e posição atual (remediação R-01/R-02)

Contrato atualizado em 2026-11-11. A evidência histórica v1 permanece nos relatórios
anteriores; resultados novos estão no [relatório da remediação](bk-019-f07-r01-r02-remediation-report.md)
e na [verificação desta rodada](bk-019-f07-r01-r02-verification.json).
Nenhum armazenamento confiável real foi escolhido/provisionado ou certificado.

Configuração de servidor exigida, sem defaults autorizadores:

| Setting | Autoridade e conteúdo |
| --- | --- |
| `CLARUS_ANALYTICS_INTEGRITY_ANCHOR` | Arquivo-base `clarus.ledger-anchor.v1`, aceito independentemente |
| `CLARUS_ANALYTICS_INTEGRITY_ANCHOR_SHA256` | Pin dos bytes integrais dessa base, protegido contra substituição |
| `CLARUS_ANALYTICS_INTEGRITY_JOURNAL` | Journal previamente existente `clarus.release-journal.v2` |
| `CLARUS_ANALYTICS_INTEGRITY_JOURNAL_ID` | UUIDv4 canônico provisionado e vinculado à base |
| `CLARUS_ANALYTICS_INTEGRITY_INSTALLATION_ID` | UUIDv4 canônico da instalação, vinculado pelo provisionamento |
| `CLARUS_ANALYTICS_INTEGRITY_POSITION` | Testemunho `clarus.release-position.v1`, com retenção independente do rollback do journal |

O pin autentica apenas bytes em relação ao valor configurado; a legitimidade do
pin/configuração vem da autoridade de provisionamento futura. UUID não autentica
armazenamento. Arquivo separado não demonstra independência. O adaptador local usa
locks de arquivo/append/fsync; não fornece imutabilidade física, WORM ou frescor se
a configuração e todos os arquivos retrocederem juntos.

A base continua contendo fingerprints de todas as colunas das releases e hashes,
versões e timestamps originais dos snapshots. Seu ledger digest exclui snapshots;
o pin integral os cobre. A base pode permanecer antiga enquanto TODA a cadeia
posterior e sua posição atual confiável estiverem disponíveis. Não repinar após
cada release. Não aceitar uma base antiga sem seu sufixo obrigatório.

O cabeçalho v2 vincula instalação/journal, `base_sha256`, `base_head`,
`legacy_sha256` (null quando não existe migração v1) e `legacy_claims` preservadas.
Cada evento tem `seq`, `previous`, `event_id`, `attempt`, `type`, `sha256`.
Intent contém a chave de divulgação, perfil original completo, `charge_ratio`
racional canônico e cobertura. Resultado preparado contém a entrada completa do
manifest, incluindo fingerprint da release e proveniência do snapshot.
A gramática/serialização executável está em `external_evidence.py` e
`publication_journal.py`; não editar evidência manualmente para liberar operação.

O arquivo de posição tem cabeçalho vinculado ao digest do cabeçalho do journal e
às identidades. Cada receipt contém `seq` e `event_sha256`; os tails devem ser
iguais, completos e contíguos. Essa posição deve vir de retenção confiável que não
possa retroceder com o journal. Ela detecta remoção de sufixo com JSON válido,
inclusive journal reduzido ao cabeçalho, SOMENTE quando preservada como testemunho
posterior. Não é um número mínimo livremente redefinível pela aplicação.

Sequência operacional: Institution → cobertura → publicação → lock de arquivo;
validar base/cadeia/posição e contabilidade local; no protocolo v4 histórico havia
reserva válida antes da intent (retirada incondicionalmente na F08); para v5,
append+fsync da intent e receipt antes de qualquer ruído; criar release
e snapshot; append+fsync do resultado preparado e receipt antes de retornar;
commit PostgreSQL externo; resposta. Não existe confirmação externa pós-commit.
O resultado preparado fixa conteúdo e não afirma commit. Duas escritas externas
não constituem uma transação atômica com o banco ou entre si.

### Provisionamento futuro e migração, ainda não executados

1. Manter gates/perfis fechados. Identificar autoridade responsável por aceitar a
   base, administrar retenção e fornecer identidade/posição atuais. Nenhuma pessoa,
   conta ou fornecedor real é presumido aqui.
2. Drenar writers e impedir clones/failover antigos de escrever. Conferir inventário
   independente da instalação, histórico de divulgação e cópias externas originais.
   Banco vazio, por si só, não comprova instalação nova.
3. Auditar globalmente o banco; exportar candidato em arquivo novo. Comparar contra
   evidências externas completas. Aceitar a base em procedimento externo autorizado;
   a aplicação não aceita seu próprio candidato nem altera pins automaticamente.
4. Em migração v1, preservar os bytes originais, conferir as claims e vincular seu
   SHA-256 e a lista original no cabeçalho v2. Uma release presente só entra na nova
   base após conferência independente do conteúdo; a claim v1 nunca vira confirmação.
   Claims sem release permanecem sem custo/perfil inventado e bloqueiam a instituição.
   Não omitir claims, apagar, truncar ou substituir o arquivo v1 para desbloquear.
5. Provisionar explicitamente identidades, base, journal e posição vinculados, com
   registro externo da continuidade e da aceitação. Cabeçalhos novos não são
   fabricados pelo runtime. Sem essas pré-condições, migração/publicação recusadas.
6. Validar permissões e comportamento do armazenamento na topologia escolhida antes
   de qualquer habilitação F08. Não há comando de bootstrap/migração neste patch.

Journal v1 permite diagnóstico e recuperação determinística com base íntegra e
proveniência original; auditoria sinaliza `external_protocol_migration_required`
e não atesta frescor. Novos draws v1 são recusados, inclusive journal vazio.
Misturas v2/base/posição incompatíveis falham globalmente; não há fallback permissivo.
Rotação/compactação futura requer novo procedimento externo de continuidade,
preservação de todas as chaves consumidas e evidências necessárias; não é automática
nem autorizada pela exportação de candidato.

### Pendências, isolamento e recuperação

Com protocolo global íntegro, intent sem resultado, release ausente ou claim v1
sem release em base aceita põe TODA a instituição em quarentena. Chave, outras
famílias e outros períodos dessa instituição continuam bloqueados. O orçamento
fica conservado por bloqueio integral do domínio, sem reserva numérica fictícia.
Não se soma intent+release como duas divulgações: resultado e release íntegra
representam a mesma chave e o gasto local validado é contado uma vez.

Outra instituição pode publicar porque suas Conversations/inputs/contabilidade
são independentes, depois da validação global de base/cadeia/posição. Divergência de
conteúdo de releases, corrupção de identidade/cadeia, arquivo/posição ausente, append parcial ou efeito de
alcance incerto bloqueia globalmente. `external_institution_quarantined` distingue
perda localizada de `external_evidence_invalid`; não imprimir conteúdo privado.
Auditoria global continua reportando as pendências, mesmo que outro tenant opere.

Não existe clear, cancelamento, expiração, refund, force, tombstone liberador ou
comando para declarar uma intent segura. A reconciliação implementada é validação:
release local original + resultado externo original + snapshot íntegro deixam de
ser ambíguos; repetir a validação não escreve. Caso falte release, a aplicação não
a reconstrói. Só restauração técnica de evidência original, verificada contra seu
fingerprint, pode permitir nova avaliação; aprovação humana não substitui bytes.
Intent sem resultado verificável pode permanecer definitivamente bloqueada.
Snapshot cohort ausente admite somente o procedimento restrito abaixo.

Append/fsync incerto interrompe o draw. Não truncar uma linha parcial ou inventar
receipt para fazer os tails concordarem. Preservar os arquivos e drenar writers;
recuperar somente a partir de evidência original independente tecnicamente
verificável. Sem ela, manter bloqueio. Retomada exige revalidar toda a evidência.
Não existe fallback para DB/cache/arquivo recriado.

### Contrato e ensaios obrigatórios do armazenamento futuro

Exigir append autorizado sem reescrita do passado pela aplicação; confirmação
durável antes do ruído; proteção contra exclusão/substituição/rollback; identidade
vinculada à instalação; leitura consistente da posição mais recente; exclusão
mútua real; semântica documentada de crash/failover; retenção por todo o tempo em
que as evidências são necessárias; separação dos restores do banco e do journal;
privilégios administrativos separados e fiscalizados. Append-only real, WORM ou
equivalente pode atender ao contrato; nenhum fornecedor foi selecionado.

Ensaios futuros, com credenciais e topologia reais ainda pendentes:

- Confirmar durabilidade do append/receipt antes do primeiro sampler; matar processo
  e perder resposta durante cada confirmação.
- Tentar reescrita, exclusão, substituição e truncamento usando credenciais da app.
- Apresentar posição antiga e remover sufixo completo, inclusive todas as linhas.
- Restaurar banco preservando evidência; restaurar cópia antiga do armazenamento
  mantendo testemunho independente posterior; verificar a recusa.
- Exercitar concorrência real entre hosts, crash/failover e fenciamento dos antigos
  writers. Advisory PostgreSQL não protege duas cópias independentes do banco.
- Conferir identidade, obtenção da posição mais recente, retenção e privilégios
  dos operadores, inclusive backups/configuração/pins.

Resultados locais não aprovam esses ensaios. Rollback conjunto de TODAS as fontes,
sem testemunho independente, não é detectável pelo código: permanece
**EXTERNAL OPERATIONAL DEPENDENCY**. Na ausência do armazenamento exigido, nenhum
gate deve ser habilitado.

## Recuperação determinística restrita

```bash
python backend/manage.py recover_analytics_snapshot --institution ID --month YYYY-MM --family H
```

H/F/T são escolhas aceitas; isso é reconstrução interna de snapshot prévio, não
publicação nova nem autorização de exibição. Acesso ao processo e à role do banco
deve ser reservado ao operador; não existe endpoint nem switch de liberação.

Exige: release já contabilizada íntegra; células protegidas completas; W=7; base, cadeia e
posição externos compatíveis; evidência externa do snapshot original; contrato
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
`operation_failed`, `ledger_integrity`, `deadline_missed`, `institution_unavailable`. SQLSTATE de deadlock,
serialization, lock-not-available e timeout é classificado como concorrência.
Auditoria usa `findings` estáveis como `external_evidence_invalid`,
`external_institution_quarantined`, `external_anchor_unavailable`,
`external_protocol_migration_required`, `cohort_release_invalid` e `cohort_snapshot_missing`.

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
