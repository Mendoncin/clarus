# BK-019 — remediação isolada N2 / D8: retenção de KnowledgeGapMark

> Atualização F05 D-04: descrição histórica estendida com
> [responsabilidade por coorte consumidora](bk-019-f05-evaluation.md).
> Teto permanece no fechamento do mês do evento +45 dias; prazos históricos
> não são ampliados. O modelo exclusivamente mensal causava H01.

**Atualização N1 — oráculo de cobertura:** este documento preserva a evidência
histórica de D8/F2/F3. A dependência pública de CoverageFailure descrita nas
seções anteriores foi substituída pelo [histórico operacional independente](bk-019-n1-coverage-remediation.md). A migration `0008` não inventa cobertura
histórica. Prazos já encurtados e expurgos permanecem irreversíveis; não há
restauração de dados. Meses prospectivos usam a menor política registrada
independentemente do tráfego. Captura privada não avança o relógio operacional.
Configuração runtime incompatível impede a limpeza antes de mutações. O formato
F3 e `--check-retention` somente leitura permanecem. Agendamento externo e
autorização de publicação continuam pendentes.


Numeração desta revisão: **N1 = classificação insegura**, já corrigida;
**N2/D8 = acúmulo indefinido de marcas**, objeto desta entrega. O nome histórico
`bk-019-n2-remediation-report.md` refere-se à correção de classificação (N1).
Esta entrega não resolve R1, D10 ou autoriza Analytics sensível.

**Atualização F2/F3:** a remediação final está na seção 9. As seções 1–8 registram
a primeira entrega, anterior aos commits `39bd92f` e `65a1ed2`; a conclusão de que
os modelos existentes bastavam foi substituída pela análise de F2 abaixo.

## 1. Causa raiz confirmada

Na branch `feat/bk-019-product-analytcs`, HEAD inicial `bffc9a2`, a árvore estava
limpa. `capture()` persistia marcas sem uma autorização própria de captura.
`cleanup_marks()` percorria somente publicações da definição atual; sem publicação,
nenhuma expiração era aplicada. O comando ainda tentava publicar antes de limpar.
A combinação permitia crescimento indefinido mesmo com divulgação bloqueada.

A cobertura existente usa `KnowledgeGapCaptureEpoch` por versão, datas de domínio
e aprovação do N1 e `KnowledgeGapCoverageFailure` por instituição/mês/versão.
Os modelos existentes são suficientes: não foi criada migration nem campo novo.

## 2. Arquivos modificados

- `README.md`
- `backend/apps/conversations/knowledge_gap_retention.py`
- `backend/apps/conversations/knowledge_gaps.py`
- `backend/apps/institutions/management/commands/analytics_monthly.py`
- `backend/apps/institutions/monthly.py`
- `backend/config/settings/base.py`
- `backend/tests/knowledge_gap_fixtures.py`
- `backend/tests/test_analytics_v4_concurrency.py`
- `backend/tests/test_institution_activity_analytics.py`
- `backend/tests/test_knowledge_gap_retention.py`
- `backend/tests/test_knowledge_gap_retention_concurrency.py`
- `backend/tests/test_knowledge_gaps.py`
- `backend/tests/test_n2_publication_security.py`
- `docs/analytics-disclosure-decision.md`
- `docs/architecture/conversations.md`
- `docs/architecture/knowledge-gap-categories-proposal.md`
- `docs/bk-019-d8-retention-remediation.md`
- `docs/bk-019-n2-remediation-report.md`
- `docs/institutional-administration.md`

As funções `normalize`, `INTENTS` e `classify` do N1 mantêm AST idêntico ao HEAD
inicial; `knowledge_gap_domains.py`, as fixtures de perguntas e as travas de
publicação não foram alteradas. Testes de captura antigos agora solicitam uma
fixture explícita de autorização do servidor, em vez de presumir captura ligada.
A antiga expectativa de preservar meses sem publicação indefinidamente foi
substituída pelo novo limite, mantendo as verificações de integridade/idempotência.

## 3. Regras de retenção implementadas

Parâmetros **PROPOSED**, sujeitos à confirmação do proprietário antes do deploy:

| Configuração Django do servidor | Padrão | Intervalo aceito |
|---|---:|---:|
| `CLARUS_KNOWLEDGE_CAPTURE_ENABLED` | `False` | somente booleano `True` autoriza captura |
| `CLARUS_KNOWLEDGE_RETENTION_DAYS` | 30 | inteiro de 0 a 30 dias após publicação |
| `CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS` | 45 | inteiro de 0 a 45 dias após fechamento UTC |

O limite rígido é o fechamento do mês (primeiro dia do mês seguinte, 00:00 UTC)
mais 45 dias. Havendo publicação, aplica-se o menor prazo entre esse limite e a
primeira `published_at` mais 30 dias. Consideram-se todas as versões de publicação;
publicar tarde ou corrigir outra definição nunca estende retenção. Qualquer
publicação mensal associada pode apenas encurtar o prazo, mesmo se seus temas
estiverem retidos. Não se lê o payload para decidir a retenção.

Exemplo: outubro/2026 fecha em 01/11 00:00 UTC; sem publicação, vence em 16/12
00:00 UTC. Se publicado em 08/11, vence em 08/12. Se publicado somente em 10/12,
continua vencendo em 16/12. Não é TTL de 45 dias desde cada pergunta: a referência
é o mês UTC, conforme a política proposta. Expira exatamente em `now >= deadline`.
Configuração inválida aborta a limpeza sem excluir registros.

A limpeza considera marcas de todas as versões, inclusive instituições inativas,
sem depender de flags, publicação ou atividade atual. Para cada instituição/mês,
usa a mesma trava `SELECT FOR UPDATE` de captura/publicação. Registra cobertura
indisponível para todas as versões eliminadas e a versão atual, e exclui somente
KnowledgeGapMark na mesma transação. Se o marcador falhar, a exclusão é revertida.
Reexecução é idempotente. Conversation, Message, Feedback e snapshots são preservados.

Captura e consolidação também verificam o prazo. Um writer atrasado não recria
marcas vencidas depois da limpeza. Um primeiro acesso tardio não consolida temas
a partir de dados vencidos, mesmo que o expurgo físico ainda esteja pendente.

## 4. Comportamento com flags ligadas e desligadas

- Captura desligada: não chama o classificador nem cria KnowledgeGapMark. Mantém
  apenas um marcador de cobertura incompleta por instituição/mês/versão, sem
  pergunta, conversa, usuário ou sessão. Esse metadado evita que desligar/religar
  a captura oculte um turn não capturado; não é uma marca temática individual.
- Captura ligada por configuração autorizada: coleta a categoria definida pelo
  N1 apenas enquanto o mês não está vencido. A flag não vem de HTTP, do painel,
  de administradores institucionais nem de opção de comando. Strings/números não
  são tratados como autorização. Não há ativação por variável de ambiente nesta
  implementação; um módulo de configuração Django do servidor revisado deve
  definir explicitamente o booleano, quando autorizado para implantação.
- Publicação desligada: a limpeza funciona normalmente. Captura autorizada não
  habilita utilização, fallback ou temas; todas as travas anteriores permanecem.
- Publicação futuramente autorizada: meses vencidos, com perdas registradas ou
  sem cobertura ficam `not_classified` ou retidos pela política; não aparecem
  como zero/completos. Dados apagados não são reconstruídos de Messages antigas.
- Snapshots legítimos já consolidados continuam imutáveis. Expurgar as marcas
  não exige reescrever um agregado já concluído. Correções futuras não podem
  usar as marcas eliminadas como se ainda houvesse cobertura integral.

## 5. Testes executados e resultados

| Verificação executada | Resultado real |
|---|---|
| pytest focado D8 + BK-019/N1: arquivos de retenção, classificação, Analytics, concorrência, canais e testes legados `test_n2*` | **409 passed**, 36,02 s. |
| Fronteiras e concorrência após proteção de relógio atual: `pytest backend/tests/test_knowledge_gap_retention.py backend/tests/test_knowledge_gap_retention_concurrency.py -q` | **39 passed**, 9,65 s. |
| Suíte completa final: `python3 /tmp/clarus-run.py -m pytest -q` | **1840 passed, 1 deselected**, 249,80 s. Inclui regressões N1, Chat, Widget, Integration, Feedback, isolamento e migrations. |
| Node: `node.exe --test --test-timeout=30000 backend/tests/js/*.test.mjs` | **206 passed, 0 failed**. |
| `manage.py check` | **No issues (0 silenced)**. |
| `manage.py makemigrations --check --dry-run` | **No changes detected**; nenhuma migration nova necessária. |
| `manage.py spectacular --validate --fail-on-warn --file backend/.d8-schema-temp.yaml` | **Exit 0**, sem warnings; schema temporário removido. |
| `manage.py analytics_monthly --check-retention` | Parâmetros padrão conferidos; **schedule=external_not_verified**. |
| Ruff check e format | **All checks passed; 225 files already formatted**. |
| `git -c core.safecrlf=false diff --check` | **Exit 0**. |
| Comparação AST com HEAD inicial | `normalize`, `INTENTS` e `classify` **idênticos**; regras/corpus N1 intactos. |

Os comandos Django/pytest usaram `python3 /tmp/clarus-run.py`, que fornece o
ambiente isolado ao venv Windows existente sem imprimir credenciais. A suíte
padrão exclui um teste Redis opt-in não alterado nem executado nesta tarefa.
Chrome não foi executado nesta remediação; o frontend não sofreu alteração.
Os dois fixtures de relógio fixam as datas dos testes N1 para que a nova expiração
não torne exemplos históricos dependentes do dia real de execução.

A primeira rodada focada encontrou três expectativas baseadas em objetos Message
com timestamp em memória anterior a updates de fixture; os testes agora relêem o
registro persistido. Não se mudou o cálculo UTC para acomodar dados de teste.
Após a primeira suíte completa verde, o timestamp explícito foi impedido de
estender a validade enquanto uma requisição espera pela trava; a suíte completa
final acima foi repetida nessa versão.

Logs locais temporários: `/tmp/clarus-d8-focused.log`,
`/tmp/clarus-d8-boundaries-final.log`, `/tmp/clarus-d8-full-final.log`,
`/tmp/clarus-d8-node.log` e `/tmp/clarus-d8-openapi.log`.


As execuções usam o PostgreSQL/pgvector 18 isolado existente e bancos `test_*`.
Não foram feitas chamadas reais à OpenAI, nem operações de limpeza em produção.
Nenhum container alheio, PostgreSQL nativo ou scheduler de produção foi alterado.
A remediação N1 foi exercitada pelos corpora já versionados, sem mudar suas regras.

## 6. Riscos residuais

- Sem executar o comando periodicamente, não há garantia de expurgo físico no
  instante do vencimento. O código bloqueia reutilização de marcas vencidas, mas
  exclusão depende da execução bem-sucedida. Atraso inclui frequência do job,
  tempo de execução e indisponibilidade do banco. Não se promete SLA automático.
- Marcas já existentes e vencidas exigem executar a rotina após o deploy. Não foi
  feito expurgo destrutivo no banco de aplicação durante esta tarefa.
- Os marcadores mensais de cobertura permanecem: não possuem FK Conversation ou
  texto e são necessários para não fabricar histórico depois da exclusão.
- O tratamento best-effort de falhas de metadados durante turns é preservado do
  fluxo existente; falhas precisam de avaliação operacional antes de qualquer
  futura liberação temática. Na limpeza, marcador e exclusão são atômicos.
- Captura, publicação e limpeza compartilham uma trava curta por instituição;
  volumes muito grandes podem aumentar espera. Não foi medido SLA de carga.
- Os prazos são propostos, não aprovação definitiva. R1/D10 e decisões de
  divulgação continuam fora desta correção e não foram declarados resolvidos.

## 7. Procedimento operacional de limpeza

Não foi encontrado agendamento versionado no repositório e nenhum foi instalado
nesta execução. O host de produção não foi inspecionado. **A exclusão automática
não está comprovada.** Não foi acrescentado Celery Beat.

Depois de aprovar os parâmetros e preparar a configuração real do servidor:

```bash
python backend/manage.py analytics_monthly --check-retention --settings=config.settings.production
python backend/manage.py analytics_monthly --cleanup-only --settings=config.settings.production
```

O primeiro comando é somente leitura e não consulta dados. A configuração padrão
verificada no ambiente desta tarefa retornou:

```text
capture_enabled=false; published_retention_days=30; unpublished_retention_days=45; schedule=external_not_verified
```

Isso confirma parâmetros, **não confirma cron instalado ou execução periódica**.
`--cleanup-only` varre todos os meses/instituições, sem publicar ou exigir flags
ligadas. `--month` continua sendo filtro de publicação, não de expurgo. O comando
normal limpa antes de tentar publicar; falha posterior na publicação não desfaz
as transações de retenção já concluídas. Não existe `--enable-capture`/`--force`.

Exemplo **proposto**, não instalado, para host Linux com cron sob a conta do app
(ajustar caminhos e ambiente; garantir carregamento dos segredos normais do app):

```cron
*/10 * * * * cd /srv/clarus && /srv/clarus/venv/bin/python backend/manage.py analytics_monthly --cleanup-only --settings=config.settings.production >> /var/log/clarus/knowledge-gap-retention.log 2>&1
```

Verificação no host de implantação:

1. Executar `--check-retention` com o MESMO usuário/configuração/ambiente do job.
2. Conferir `crontab -l` e a linha `analytics_monthly --cleanup-only` instalada.
3. Executar manualmente a linha, confirmar exit code 0 e o registro de término.
4. Observar execuções posteriores e timestamps recentes do log; monitorar saída
   não zero e atraso da última execução pelo mecanismo operacional existente.
5. Escolher/validar frequência e atraso tolerável com o proprietário: dez minutos
   é exemplo operacional, não extensão aprovada de retenção nem garantia de SLA.

## 8. Avaliação final de N2/D8

**Correção técnica implementada e verificada; ativação de captura e divulgação
sensível continuam desligadas por padrão.** O finding deixa de depender de uma
publicação para calcular/elegibilidade/expurgo de marcas. A efetivação em produção
continua condicionada à confirmação dos prazos e instalação/verificação da rotina
periódica. Não declarar exclusão automática antes dessas evidências operacionais.

Estado Git final: branch `feat/bk-019-product-analytcs`, HEAD `bffc9a2`, sem
mudança de branch. **15 arquivos rastreados modificados + 4 novos = 19 arquivos**;
diff rastreado 178 adições / 50 remoções, com arquivos novos listados
separadamente por Git. Nenhum commit, push, merge, PR, rebase, amend, staging ou
reescrita de histórico foi realizado. Nenhuma flag sensível foi ativada em produção.



## 9. Remediação final F2/F3 — expiração irreversível e saída operacional

Estado inicial confirmado: branch `feat/bk-019-product-analytcs`, HEAD
`65a1ed246f45073f9862604ce5195b11a28d1993`, árvore limpa. Esta atualização é
pontual: não altera N1, fallback, contrato v4, R1, D10, RBAC, painel nem gates.
Os limites 30/45 dias continuam **PROPOSED**; não há aprovação de produto nova,
liberação de Analytics sensível nem ativação de captura em produção.

### F2: decisão durável por instituição/mês

Antes, `mark_deadline()` recalculava exclusivamente de configurações e snapshots
presentes. Aumentar um parâmetro ou apagar a primeira publicação podia adiar a
expiração, inclusive com marcas vencidas ainda existentes fisicamente.
`KnowledgeGapCoverageFailure` só tornava uma perda durável durante a limpeza,
por taxonomia; também representa falhas de captura, que não são expiração.
`KnowledgeGapCaptureEpoch` é global por taxonomia, não por instituição/mês.
Essas estruturas não preservavam um prazo anterior nem um limite entre versões.

A pequena migration `0007_knowledge_gap_retention_scope` acrescenta
`KnowledgeGapRetentionScope(institution, month, deadline)`, com unicidade por
instituição/mês, sem texto, categoria, usuário ou vínculo com conversa/snapshot.
O prazo UTC é estabelecido na primeira avaliação de captura, publicação ou
limpeza e só pode diminuir: `min(prazo_persistido, política_atual)`. A primeira
publicação também registra seu limite na mesma transação do snapshot, inclusive
com temas retidos; usa como referência conservadora o instante imediatamente
anterior à inserção. Uma nova definição ou taxonomia compartilha o mesmo limite.

A primeira expiração ocorre em `now >= deadline`. Não depende de observar o
instante exato: o prazo já persistido mantém as marcas inelegíveis mesmo após
reiniciar, aumentar configurações, remover publicações ou adiar a limpeza física.
A captura bloqueia antes de classificar; consolidação devolve `not_classified`,
com temas vazios; a publicação verifica novamente o prazo ao final do cálculo.
Snapshots legítimos existentes continuam imutáveis. O metadado de retenção
permanece após o expurgo para impedir recriação por qualquer versão.

Mudanças para prazos menores são incorporadas na próxima avaliação do escopo;
valores maiores só podem valer para escopos ainda sem prazo estabelecido.
Para aplicar uma redução a todos os registros existentes, executar a limpeza
com a nova configuração antes de substituí-la. Não é possível reconstruir
configurações históricas que nunca foram observadas/persistidas pelo sistema.

A migration preenche a união dos escopos de marcas, publicações e falhas de
cobertura com a configuração do deploy. Falhas antigas não distinguem perda por
expurgo de captura incompleta: esses meses recebem conservadoramente um prazo
já vencido, sem excluir marcas nem reconstruir perguntas. Implantar pelo
procedimento normal, com a configuração revisada e sem writers da versão antiga.

A reversão é permitida se não houver prazos persistidos. Com escopos preenchidos,
lança `IrreversibleError` antes de remover a tabela: descartar esses limites
violaria F2. Um rollback de código precisa preservar a migration/metadados e a
proteção de retenção; não apagar a tabela para contornar a trava.

Captura, publicação, cálculo temático e limpeza usam a mesma trava institucional.
A atualização do menor prazo é transacional sob essa trava, inclusive quando
chamada diretamente. Na limpeza, prazo, falhas de cobertura e exclusão são
atômicos por instituição/mês; erro reverte todo esse escopo. Escopos anteriores
já confirmados não são revertidos. Conversation, Message, Feedback e snapshots
não são excluídos nem modificados pela rotina.

### F3: contrato da saída de limpeza

O comando emite um bloco ao terminar a fase de limpeza, antes de publicar:

```text
Analytics retention cleanup completed
status=success
completed_at=<timestamp ISO 8601 UTC terminado em Z>
deleted_marks=<KnowledgeGapMark efetivamente excluídos>
processed_scopes=<escopos confirmados>
affected_scopes=<escopos confirmados com ao menos uma exclusão>
```

Um escopo é uma instituição/mês distinto encontrado na varredura das marcas,
independentemente da taxonomia. `processed_scopes` inclui os ainda elegíveis
que foram avaliados e os que outro cleaner já esvaziou após a varredura;
`affected_scopes` só inclui exclusões reais desta execução. Escopos sem marcas
na varredura não contam. As exclusões vêm do contador por modelo retornado pelo
ORM, não de uma estimativa nem do total de cascatas. Zero exclusões é sucesso.

Em falha da limpeza, o mesmo bloco vai para stderr com `status=failure`,
timestamp UTC e somente contagens de escopos anteriores já confirmados. O
comando termina com `CommandError`/exit code 1 e mensagem genérica, sem SQL ou
conteúdo privado. O escopo revertido não conta. Não há identificadores,
perguntas, categorias individuais ou exceções privadas no bloco.

No comando normal, uma falha posterior de publicação pode produzir saída não
zero após um bloco de limpeza com sucesso: o bloco descreve especificamente a
fase de retenção já confirmada. Para monitorar apenas retenção, usar
`--cleanup-only`; esse modo não publica snapshots. `--month` continua sendo
filtro exclusivo de publicação. `--check-retention` não grava nem consulta
registros e não atesta agendamento.

Para verificar a operação: conferir exit code 0 e `status=success`, validar o
`completed_at` UTC recente, acompanhar as três contagens e confirmar novas
execuções no log do job externo. Em falha, corrigir a causa e repetir: a limpeza
é idempotente. Não interpretar `deleted_marks=0` como ausência de execução.

**Production retention readiness permanece PENDING:** aprovar a política,
preparar a configuração, aplicar migration e instalar/verificar o agendamento
externo no host real. Nenhum scheduler foi instalado ou declarado ativo.

### Evidência desta atualização

Os resultados das seções anteriores são históricos, não testes novos desta
atualização. A rodada ampliada F2/F3 passou **198 testes em 32,17 s**, incluindo
retenção, migrations, publicação, N1 e concorrência PostgreSQL real. A rodada de
baseline, anterior às alterações, passou os **39 testes** existentes de retenção.
A suíte completa final passou **1853 testes, 1 deselected, em 258,28 s**; o excluído
é o opt-in Redis, não executado nesta remediação. Inclui regressões dos canais
Chat/Widget/Integration, isolamento institucional e gates de divulgação. Log:
`/tmp/clarus-f2-f3-full.log`. Node/Chrome não foram executados: não houve alteração
de interfaces. Nenhuma chamada externa à OpenAI foi realizada.

Smoke real do management command, em banco PostgreSQL temporário dedicado com
marcas sintéticas (banco criado e removido pelo harness, sem mudar dados locais
existentes), produziu:

```text
Analytics retention cleanup completed
status=success
completed_at=2026-11-03T03:57:35.823973Z
deleted_marks=3
processed_scopes=3
affected_scopes=2
```

A reexecução retornou `status=success`,
`completed_at=2026-11-03T03:57:35.843403Z`, `deleted_marks=0`,
`processed_scopes=1`, `affected_scopes=0`: apenas o escopo recente ainda tinha
marcas. Uma falha de banco sintética retornou `status=failure`,
`completed_at=2026-11-03T03:57:35.867057Z`, contagens zero e exit code 1,
sem vazar a exceção privada. Log: `/tmp/clarus-f2-f3-command.log`.

A validação AST confirmou `normalize`, `INTENTS` e `classify` idênticos ao HEAD
inicial. Django check passou sem problemas, `makemigrations --check --dry-run`
retornou `No changes detected`, e Ruff check/format passou em 227 arquivos.
`--check-retention` confirmou captura desabilitada, 30/45 dias e
`schedule=external_not_verified`; o teste exige zero queries nesse modo.

`git diff --check` passou. Estado Git final: mesma branch e HEAD inicial,
**11 arquivos rastreados modificados + 2 novos = 13**, sem staging ou commits.
A migration foi exercitada em bancos de teste/temporário, sem aplicação no host
de produção ou modificação do banco local existente. Nenhum commit, push, merge,
PR, rebase ou amend integra esta implementação.
