# BK-019-F07 — R-01, R-02 e integridade externa

Data: 2026-11-11. Escopo: código e ensaios isolados; não existe produção.
Evidência executada: [verification.json](bk-019-f07-r01-r02-verification.json).
Cenários: [matriz local](bk-019-f07-r01-r02-adversarial-matrix.md).
Operação futura: [runbook vigente](bk-019-f07-operations-runbook.md).

## 1. Baseline, autoridade e limites do levantamento

Confirmados antes de editar: diretório Clarus informado no briefing, branch
`feat/bk-019-product-analytcs`, HEAD
`aaea74410dd7f640d89ce5803bf4fc58872e1a69`. Histórico imediato:
`aaea744`, `52fcec7`, `3348d69`, `bb50979`, `5ed9a21`, `3aeb209`,
`4c41fe5`, `4343944`. Sem staged ou untracked. Única alteração preexistente:
`backend/apps/web/static/web/js/activation.js`, SHA-256 dos bytes
`281df6eb9682afca373fe879f5e39297ac3efcdb8c5e17948372031f4a66a123`.
Nenhum AGENTS.md aplicável foi encontrado nos ancestrais ou no repositório.

A investigação, o desenho e a matriz esperada foram apresentados na conversa antes
da primeira edição. A revisão independente integral e a pré-análise não foram
fornecidas no repositório; não se inventam seus conteúdos ou a associação individual
D-01–D-17. O veredito APPROVED WITH DOCUMENTED OPERATIONAL DEPENDENCIES, PR-02 e os
números históricos 2.815/224/25 são fatos fornecidos pelo briefing, não validação
desta rodada. Os documentos F05/F06/F07 consultados são evidências locais históricas.
As propriedades descritas como executadas abaixo dependem dos registros novos.

Não houve publicação real, configuração de serviços externos, habilitação de gate,
instalação de perfil, commit, push, merge, PR, rebase ou reescrita de histórico.

## 2. Diagnóstico e fluxo anterior, confirmado no código

Os únicos callers operacionais de releases são `analytics_monthly.Command.handle`
e `analytics_cohorts.Command.handle`. Cada tentativa usa `atomic(durable=True)`;
`monthly.publish_month` e `cohort_reporting.publish_family` usam atomic interno.
Leitores retornam publicações persistidas; recuperação cria apenas snapshot.
`privacy_accounting.reserve_release` é o writer do ledger v4; cohort cria a release
no próprio writer. Backfills de migrations históricas são caminhos distintos,
sem novo draw autorizado por esta remediação.

v4: gates/calendário → Institution lock → snapshot existente e validação →
elegibilidade/ausência de release → `require_publication_integrity` →
coverage advisory `(190019,1)` → publicação advisory `1900701` → igualdade de head,
auditoria, intent append/fsync → reserva → contexto/inputs → ruído → revalidação →
snapshot → savepoint → commit da transação externa → resposta do comando.

v5: gates/perfil/W/calendário → Institution lock → release existente validada →
elegibilidade e composição exata/barreira v4 → contexto T → mesmos locks/checkpoint/
intent → inputs → uma execução `protect_vector` → revalidação de gate/perfil/T →
release/snapshot → savepoint → commit externo → resposta.

A trava de arquivo terminava antes do draw; as travas transacionais permaneciam
até o commit externo. Nenhum retorno de writer ou encerramento de savepoint
comprovava o commit. Não existia confirmação externa posterior do conteúdo.

R-01: o digest ordenado das releases, excluindo snapshots, precisava ser igual à
única âncora. Uma release legítima mudava esse digest, impedindo a seguinte até
repin. Auditoria e recuperação tinham a mesma limitação.

R-02: intent sem release podia ser abort antes do RNG, draw parcial/completo com
rollback ou perda posterior por restore. O v1 gravava chave/head/attempt, sem
perfil/custo/resultado. `journal_findings` examinava essencialmente presença e
unicidade de chaves; `anchor_head` e `attempt` não provavam continuidade de conteúdo.
A ambiguidade virava bloqueio global. No v4, uma reserva recusada podia deixar
intent mesmo sem qualquer ruído.

Triggers da migration 0005 impedem UPDATE/DELETE/TRUNCATE ordinários de releases;
não atestam frescor nem resistem ao owner que desabilita triggers. A fixture genérica
`external_checkpoint` isolava testes downstream mediante auto-manifest e journal
neutralizado; nunca foi prova de restore. A suíte nova não usa essa autorização.

## 3. Identidades, dependências e invariantes

- Divulgação: `(kind, institution_id, mês canônico, family)`. Para v4 a família é
  `v4`; cohort usa H/F/T. Perfil, código, definitions_version e tentativa não alteram
  essa identidade. Nenhum namespace de perfil abre nova oportunidade de draw.
- Tentativa: UUIDv4 `attempt`, estável entre intent e resultado.
- Evento: UUIDv4 `event_id` e sequência global estritamente contígua.
- Instalação e armazenamento: `installation_id` e `journal_id` UUIDv4 canônicos,
  vinculados à configuração governada, ao pin integral da base e à posição.
- Composição: Institution/coorte para cohort; cobertura conservadora universal
  institucional para histórico v4. Ambiguidade externa bloqueia integralmente a
  instituição, sem alegar que períodos ou famílias nela são livres.

Conversation permanece a unidade. `cohort_inputs` atribui a coorte ao primeiro USER
UTC e filtra Conversation e Assistant pela mesma Institution; o histórico e a
composição também são institucionais. Isso fundamenta continuar outra instituição,
não apenas a diferença de IDs. A atribuição mensal única permite composição paralela
entre coortes no contrato cohort, mas transições de perfil e histórico v4 impõem
barreiras adicionais. Não se usa só a diferença entre datas como prova.

Preservados: W=7, H=3 células/sensibilidade 1, F=2/1, T=5/L1=60; custo
`(1/q(família)) ** sensibilidade`; multiplicação racional de exp(epsilon), tetos e
regras históricas; P2; coortes, contribuições, elegibilidade e incompatibilidades
v4→cohort e cohort→v4. Uma execução vetorial não é confundida com suas várias
chamadas ao sampler. `composed_cost` continua inalterado.

Não existe refund por rollback, snapshot/release perdida, prazo ou declaração
humana. Intent+release vinculadas são uma divulgação, contabilizada uma vez.
Se falta evidência para compor, o domínio inteiro fica bloqueado; não se inventa
um custo conveniente nem uma release com células artificiais.

## 4. Arquiteturas consideradas

| Alternativa | Garantia/falhas toleradas | Falhas não toleradas/infraestrutura | Concorrência, migração e custo |
| --- | --- | --- | --- |
| Rotação sequencial de checkpoints | Comparação exata; continuidade sob autoridade que aceita cada avanço | Não remove repin por release; crash antes da aceitação deixa bloqueio | Exige writers coordenados, rotação externa, testes de crash/replay; pouca alteração, disponibilidade baixa |
| Base + evidência monotônica | Avanços sucessivos e conteúdo pós-base verificáveis; crash/restore preservando evidência | Não detecta rollback de todas as fontes; exige posição atual independente e retenção | Cadeia/receipts estritos, serialização global; migração governada; complexidade moderada |
| Reservas/quarentena fina por chave/coorte | Pode continuar famílias/períodos independentes com gasto potencial exato | v1 não tem perfil/custo; transições/histórico v4 exigiriam prova adicional | Nova camada contábil e testes de cobertura, deduplicação e tetos; não escolhida |
| Quarentena institucional + bloqueio global quando necessário | Conserva gasto sem estimá-lo; outra instituição pode continuar sob evidência global íntegra | Instituição afetada pode permanecer bloqueada indefinidamente | Sem entidade/migration nova; reutiliza locks; testes de isolamento e corrupção global |

Escolha: base + eventos monotônicos, resultado preparado pré-commit e quarentena
institucional. Resolve a limitação single-head no protocolo v2 e reduz R-02 entre
instituições demonstravelmente independentes. Não promete disponibilidade dentro
da instituição ambígua, nem remove a dependência externa PR-02.

## 5. Protocolo e pontos de linearização

`external_evidence.py` define JSON estrito (sem chaves duplicadas/NaN/Infinity),
campos exatos, inteiros sem bool/coerção, UUIDv4 canônico, digest hexadecimal
minúsculo, mês ISO no primeiro dia e timestamp UTC canônico. Serialização é
`json.dumps(sort_keys=True, separators=(",",":"), allow_nan=False)`, UTF-8,
escaping ASCII padrão. Hash SHA-256 sobre esses bytes; eventos excluem somente seu
próprio campo `sha256` no cálculo. Arquivos JSONL exigem newline final.

Base continua `clarus.ledger-anchor.v1`, com pin sobre bytes integrais. O digest de
ledger mantém seu significado histórico; não foi renomeado como cadeia de eventos.
Journal v2 referencia esse pin, head e identidades. Seu digest de cabeçalho inicia
a cadeia. `seq` começa em 1; cada `previous` referencia o digest anterior. IDs de
evento e tentativas de intent não se repetem. Cada chave tem uma intent e no máximo
um resultado com o mesmo attempt. Não se permite intent para uma chave da base ou
do histórico legado copiado. Resultado exige exatamente uma proveniência de snapshot.

O cabeçalho de posição `clarus.release-position.v1` vincula identidades e digest do
cabeçalho do journal. Receipts `(seq,event_sha256)` devem corresponder a TODOS os
eventos, na ordem, sem sufixo excedente/ausente. Não se aceita apenas um prefixo.
A fonte confiável de omissão de sufixo é esse testemunho posterior preservado fora
do rollback do journal; não é a própria sequência no material restaurado.

1. Institution → cobertura F05 → publicação global; validar base/estado externo e
   contabilidade local da instituição. No v4, obter a reserva válida antes da intent,
   usando o manifest anterior à reserva para o confronto externo.
2. Lock de journal/posição, validar novamente a visão externa, append intent + fsync,
   append receipt + fsync. Esse consumo durável precede o primeiro sampler.
3. Soltar os locks de arquivo; manter locks PostgreSQL. Consultar inputs, executar
   mecanismo, revalidar contrato e criar release/snapshot.
4. Sob locks de arquivo, validar novamente o protocolo e fixar fingerprint integral
   da release e proveniência original, conferindo perfil/custo contra a intent.
   Append resultado + fsync e receipt + fsync antes de retornar do writer.
5. Commit PostgreSQL efetivo na transação externa. Só então resposta operacional.

Não há callback `on_commit` nem confirmação externa pós-commit. O resultado é
**prepared**, não commit receipt. Crash entre resultado e commit deixa a chave
consumida e o domínio bloqueado se a release não aparecer. Crash depois do commit
não depende de efeito externo adicional. Append e receipt são efeitos distintos;
uma falha entre eles deixa evidência inconsistente e bloqueia globalmente.

Auditoria compara base + resultados contra conteúdo local, sem escrever. Candidato
continua arquivo criado exclusivamente, não aceito pelo runtime. Recuperação obtém
proveniência da base OU do resultado pós-base validado, sem exigir igualdade do
head total. Release/snapshot existentes continuam validados e não são redesenhados.

## 6. Estados, observabilidade e recuperação

| Estado | Evidência durável/distinção | Ação e orçamento | Bloqueio/recuperação |
| --- | --- | --- | --- |
| Não iniciada | Sem tentativa externa, visão atual completa | Nova tentativa sob todas as guardas | Nenhum bloqueio adicional |
| Intent não escrita | Mesmo estado externo, comprovado por leitura completa confiável | Pode tentar; sem gasto externo registrado | Falha antes de I/O é distinguível; ausência no DB sozinha não basta |
| Append/fsync incerto | Pode haver linha/receipt parcial, excedente ou persistido | Nenhum draw nessa chamada; não supor ausência de gasto passado | Global se tails inconsistentes; evidência original independente necessária |
| Intent durável antes do ruído | Chave/perfil/custo/cobertura externos | Conserva possível gasto; não repetir | Instituição inteira; nenhuma liberação por tempo |
| Draw parcial/completo sem resultado | Mesma evidência anterior | Indistinguível de abort pré-ruído; mesmo tratamento | Instituição inteira |
| Rollback depois da intent | Intent sobrevive ao rollback | Não devolve orçamento | Instituição inteira; sem declaração administrativa liberadora |
| Resultado preparado, DB não confirmado | Fingerprint/proveniência externos originais | Pode representar rollback, commit pendente ou restore | Ausência da release conserva quarentena |
| Commit incerto ao chamador | Prepared pode existir; DB pode ou não ter commit | Conferir release/snapshot originais; nunca inferir falha pela resposta perdida | Existentes íntegros: retry idempotente; ausentes: quarentena |
| Release/snapshot confirmados | Conteúdo local coincide com evidência externa e contabilidade | Uma cobrança por chave, sem redraw | Novas chaves elegíveis permitidas |
| Snapshot cohort perdido | Release/células íntegros e proveniência externa original | Reconstituir somente pós-processamento original | Lock/commit de recuperação; sem inputs/RNG |
| Snapshot v4 perdido | Metadados insuficientes para payload original | Não reconstruir nem devolver gasto | Instituição não publica; recusa explícita |
| Release perdida por restore | Base/intent/resultado sobrevivem fora do DB | Não criar release substituta; gasto conservado | Instituição; restaurar apenas original tecnicamente verificável, depois reauditar |
| Intent aparentemente abandonada | Nenhuma prova suficiente de ausência de ruído | Não expira nem libera chave | Pode ficar definitivamente bloqueada |
| Evidência global inválida/ausente | Não se delimita completude/identidade/frescor | Nenhum novo draw, sem fallback | Global, até revalidação técnica externa |

A reconciliação neste patch é validação determinística, não uma nova transição de
estado autorizada por humano. Intents sem resultado não ganham confirmação retroativa.
Não há comando de cancel/clear/force/refund, tombstone liberador ou endpoint de escrita
no ledger. Claims legadas sem custo continuam desconhecidas, mesmo com perfil atual
configurado. Quarentena integral conserva o domínio em vez de subtrair estimativas.

## 7. Argumento de segurança e concorrência

Indução sobre eventos: base previamente aceita fixa as releases iniciais. Uma
intent nova só acrescenta uma chave inédita após validar toda a cadeia/posição e o
domínio local; consumo precede RNG. Resultado só sucede a intent da mesma tentativa
e fixa conteúdo/proveniência, sem remover gasto. Um próximo writer aceita releases
presentes somente se o fingerprint coincide; ausências permanecem externamente
representadas e bloqueiam a instituição. Releases sem origem externa conhecida e
conteúdo divergente bloqueiam globalmente. Assim, restaurar só o DB não devolve
chaves nem orçamento quando as evidências externas atuais são preservadas.

Os custos reais continuam no ledger append-only validado, com composição racional
original. Gasto potencial sem release nunca é descartado nem cobrado novamente:
impede qualquer nova execução no domínio inteiro. Isso é deliberadamente mais
restritivo do que uma reserva fina. Não altera contratos de DP para ganhar disponibilidade.

Ordem de locks preservada; locks transacionais cobrem até o commit externo. A trava
de arquivo impede concorrência de append e é revalidada em cada operação. Nenhuma
otimização removeu o lock global. F05/capture/cleanup mantêm seus contratos. Ensaio
multiprocesso usa ready/go, timeouts e cleanup; os testes de locks F05 existentes
continuam pertinentes. Métricas de throughput representativo não foram demonstradas.

Advisory PostgreSQL não coordena clones. Operação/failover precisa de um conjunto
exclusivo de writers autorizados, armazenamento com locks consistentes na topologia
real e fencing dos writers antigos. Testes locais não certificam locks distribuídos.

## 8. Confiança externa e limite PR-02

| Propriedade | O código verifica | Premissa externa que não cria |
| --- | --- | --- |
| Integridade de bytes | Pin/base, hashes encadeados, conteúdo/proveniência | Proteção contra substituição de bytes e pins pela mesma autoridade hostil |
| Autenticidade | Identidades coerentes com configuração | Origem/legitimidade da autoridade de provisionamento |
| Continuidade | Sequências/transições/digests contíguos | Retenção obrigatória do sufixo por armazenamento real |
| Completude | Journal e TODOS os receipts concordam | Fonte independente que conhece a posição posterior |
| Frescor | Confronto com posição fornecida atual | Posição/configuração resistentes a rollback e replay |
| Durabilidade | Append completo e fsync antes de RNG/retorno | Semântica real de armazenamento/crash/failover |
| Independência de restore | Nada é inferido de diretórios diferentes | Separação administrativa e técnica de backups/restores |

Não há criptografia ornamental ou segredo restaurado com dados. Hash não autentica
origem; UUID não cria imutabilidade; fsync não cria independência; O_APPEND não
impede um owner de truncar. O testemunho separado é requisito de protocolo, não
infraestrutura resistente a rollback entregue por este patch.

C18 modela explicitamente o limite com perda privilegiada de rows e replay dos dois
arquivos (não um restore físico conjunto): retroceder DB, journal e posição sem outra
fonte permite um segundo draw; o código não tem observação que distinga isso de
uma instalação que não avançou. Não se apresenta esse teste como proteção aprovada.
A solução operacional exige append-only real/WORM/equivalente e posição mais recente
confiável fora desse domínio de rollback. Ensaios reais e governança permanecem
**EXTERNAL OPERATIONAL DEPENDENCY**. Na falta deles, gates continuam fechados.

## 9. Compatibilidade e migração

| Evidências/estado | Leitura/auditoria | Nova publicação | Recuperação | Migração/evidência exigidas |
| --- | --- | --- | --- | --- |
| Checkpoint v1 sem journal | Local permitida; externa falha | Recusada | Recusada | Journal/posição provisionados e histórico independente |
| Journal v1 vazio + base exata | Diagnóstico legado, sem frescor atestado, finding/exit 1 | Recusada | Somente cohort com proveniência original e base íntegra | Drain, aceitação independente da base, identidades e posição v2 |
| Journal v1 com releases presentes | Mesmo diagnóstico; chaves não provam conteúdo posterior | Recusada | Mesmas exigências | Conferência independente do conteúdo; claims preservadas, sem inventar confirms |
| Journal v1 com intent sem release | Quarentena institucional identificada; protocolo antigo não autoriza operação | Recusada em v1 | Chave ausente irrecuperável pelo app | Copiar claims originais/digest para header v2 aceito; conservar quarentena |
| Base v1 + v2/posição válidos | Confronto completo da cadeia, achados locais reportados | Permitida só para domínio íntegro/elegível e gates autorizados | Base ou resultado original válido | Sem repin por release |
| Formatos/identidades/base/posição misturados | Auditoria externa falha globalmente | Recusada | Recusada | Continuidade técnica original, sem fallback |
| Banco novo comprovado | Depende de provisionamento explícito | Só após contrato e gates futuros | Apenas publicações originais existentes | Banco vazio não prova novidade; autoridade externa aceita base |
| Banco restaurado, evidência atual | Ausências conservam quarentena; divergência global falha | Somente instituições comprovadamente independentes, nunca a chave perdida | Snapshot cohort com release original | Revalidar toda a evidência; sem auto-pin |
| Evidência ausente/incompleta | Local não atesta atualidade; externa falha | Recusada | Recusada | Recuperar evidência original confiável |
| Todas as fontes retrocedidas | Não detectável sem testemunho | Garantia não sustentada; operação deve impedir condição | Sem atestação de frescor | Dependência externa; não aprovada por simulação |

A aplicação não migra/provisiona automaticamente. Uma conversão estrutural não cria
frescor. Preservar v1; drenar writers; auditar globalmente; conferir histórico
independentemente; aceitar base; provisionar identidades e registrar continuidade
fora do DB. Claims sem release/custo permanecem intactas e bloqueadoras. Rotação
não pode apagar chaves, gasto potencial ou proveniência necessária.

## 10. Arquivos e escopo preservado

Núcleo: `external_evidence.py` (novo), `publication_journal.py`,
`ledger_integrity.py`, `monthly.py`, `cohort_reporting.py`.
Operação: `audit_analytics_ledger.py`, `operational_events.py`, settings base
(somente caminhos/identidade, defaults vazios). Testes: fixture downstream explícita,
fixture de provisionamento simulado, worker independente, suíte de remediação e
atualização dos testes F07 anteriores. Documentos: runbook vigente, notas de
supersessão nos registros históricos e três artefatos novos desta remediação.

Sem modelos/migrations novos: não é necessário estado DB adicional para representar
uma reserva quando todo o domínio permanece bloqueado pela própria evidência externa.
0005 e migrations UUID 0015–0017 preservadas. Sem alterações em matemática DP, P2,
contribuições, F05, retenção, identificadores públicos, contratos Chat/Widget/BK-016
v2; BK-016 v1 continua retirado. `activation.js` excluído da tarefa.

## 11. Validação desta rodada e mutações

Resultados, comandos completos, duração, exit code, contagens, hashes dos logs e
artefatos JUnit estão no JSON específico desta rodada. As reproduções iniciais,
antes de editar, executaram três testes do baseline: single-head, rollback pós-intent
e perda de release com journal preservado; 3 passed, 15 deselected, 7,96 s.
A primeira suíte nova executou 50 casos aprovados em 109,95 s; execuções posteriores
registram a ampliação e o estado final, sem reutilizar números históricos.

PostgreSQL real 18.6/pgvector 0.8.7 no container dedicado `clarus-bk012-postgres`,
loopback 127.0.0.1:55432; namespaces descartáveis `clarus_f07_remediation*` e seus
`test_*`. O container já existia parado e foi iniciado; não foi criada infraestrutura
produtiva/staging. Python 3.13.15 do venv Windows; Node v24.14.0. Docker CLI WSL
indisponível; usado docker.exe. Primeiras tentativas de setup ocorreram durante
startup/recovery do PostgreSQL e falharam; só se testou após pg_isready aceitar.

A suíte nova usa base fixa e journal/posição reais temporários, com autoridade
simulada separada do banco. A fixture downstream isola somente I/O externo e conserva
locks/auditoria local; não serve de evidência R01/R02/TRUST. Probes de perda por
DELETE privilegiado são identificados como tais. O teste de pg_dump/pg_restore faz
backup real anterior à release, restaura em OUTRO banco descartável, mantém os
arquivos atuais, troca a conexão para o clone, confirma recusa sem novo sampler e
remove somente esse clone. Não repina o banco restaurado.

M01–M08 são execuções de mutações temporárias separadas, descritas exatamente no JSON.
M03 e M08 removem a mesma guarda de tamanho dos tails e exercitam ameaças distintas;
não são oito mecanismos de proteção independentes. Somente
falhas de asserção/comportamento contam como detecção; implementação restaurada por
bytes salvos apenas dos arquivos da tarefa, com conferência de hashes. Não há mutantes
no diff final. Teste final limpo consta da mesma evidência.

O pytest padrão exclui `integration`, dependente de Redis dedicado. Não há alegação
de aprovação desses testes se não executados. Navegador não é requerido: não houve
alteração de interface/contrato frontend. Ensaios de armazenamento real continuam
pendentes, independentemente dos testes locais.

## 12. Aceitação, riscos residuais e F08

A tabela final por AC, com evidências e status, está em verification.json. As
classificações distinguem código isolado e pré-condições operacionais: não se
aprova armazenamento real por simulação. Estado principal do código R-01: depende
da cadeia/posição v2 válida; R-02 reduz bloqueio entre instituições, conservando
bloqueio integral do domínio ambíguo. Fronteira externa continua dependência operacional.

Pendências F08: validar armazenamento/ACL/posição atuais na topologia real; governança
de base/pins/identidades e continuidade de migração; fencing/failover; retenção de
evidências; medição representativa de locks/latência; revisão independente posterior
(a cargo do chat 03, não executada aqui); aprovações de publicação/F05 humanas reais.
Eventual disponibilidade dentro de uma instituição em quarentena requer desenho
contábil adicional e prova específica; não há bypass nem aprovação implícita.

A conclusão desta rodada deve ser lida junto da verificação final. Nenhuma pendência
operacional é declarada resolvida apenas por runbook, checksum ou teste local.

## 13. Resultado final rastreável desta rodada

| Verificação | Resultado efetivamente executado |
| --- | --- |
| Pytest completo, seleção padrão | **2.896 passed**, 1 integration/Redis deselected, 5 avisos `record_property`/JUnit xunit2; exit 0; 814,36 s de pytest / 822,244 s do launcher |
| Protocolo na execução completa | 81 casos com validadores reais, sem fixture autoautorizadora |
| Suplemento de processos após a execução completa | **9 passed**, incluindo 2 casos novos de morte real do processo; 32,78 s / 37,354 s do launcher; 7 modos de processo/restart/locks revalidados |
| Cobertura combinada da versão final | 2.898 casos backend distintos exercitados entre execução completa e suplemento; 83 da suíte de protocolo. Não se apresenta isso como 2.898 em um único comando |
| Mutações | M01–M08 detectadas, fontes restauradas; 8 alvos limpos aprovados em 13,84 s / 20,263 s |
| Node | **224 passed**, zero falhas/skip, exit 0; 2,779 s do launcher |
| Ruff / format --check | Aprovados; nenhuma formatação global foi aplicada |
| Django check / makemigrations --check --dry-run | Sem problemas / sem mudanças |
| Migrate / showmigrations / migrate --plan | Migrations existentes aplicadas em base descartável; todas aplicadas, nenhum plano pendente |
| Spectacular --validate --fail-on-warn | Exit 0, sem warnings |
| git diff --check | Exit 0 |
| Gates/perfis | Todos os settings/code gates inspecionados falsos; perfis ausentes |

Os avisos do pytest se referem ao formato JUnit escolhido por esta execução e às
propriedades registradas por testes existentes. Não são falhas de propriedade nem
foram ocultados. O único teste deselecionado exige broker Redis dedicado; permanece
**NOT VERIFIED**. Não houve teste de navegador, pois interfaces/contratos frontend
não foram alterados. Não houve chamada real a provedor de IA.

Nos dois ensaios novos, o processo foi encerrado realmente (árvore do processo no
Windows): após a intent durável e após o prepared, ainda dentro de atomic. A conexão
foi encerrada e o PostgreSQL reverteu as linhas; intent/resultado sobreviveram, H/F
na instituição afetada continuaram bloqueados e outra instituição pôde publicar.
Isso complementa injeções de exceção, não atesta crash/failover de armazenamento real.

O suplemento final pausa após a intent e antes da leitura de inputs, fora do
sampler: o estado intent tem zero chamadas ao sampler; o estado prepared tem três.
A primeira pausa exploratória dentro do sampler foi substituída para evitar
ambiguidade de contagem; os nove casos foram reexecutados com essa correção.

### Critérios individuais

| AC | Estado principal | Evidência e condição |
| --- | --- | --- |
| AC-R01-01 | **RESOLVED** | A01–A04/A08/A09: base fixa e avanços sem repin. Código isolado sob base/cadeia/posição confiáveis e escritores exclusivos; infraestrutura futura não aprovada |
| AC-R01-02 | **RESOLVED** | C01–C17: continuidade, conteúdo e posição. Código isolado sob base/cadeia/posição confiáveis e escritores exclusivos; infraestrutura futura não aprovada |
| AC-R01-03 | **RESOLVED** | A05–A07/B10/D01/D13: retry, processos independentes, espera de lock e commits. Código isolado sob base/cadeia/posição confiáveis e escritores exclusivos; infraestrutura futura não aprovada |
| AC-R02-01 | **RESOLVED** | B02–B12/D04/D07: nenhuma liberação por ausência/rollback. Chave/domínio permanecem bloqueados enquanto faltar evidência |
| AC-R02-02 | **RESOLVED** | B04–B17/D05–D07/D18 e M02/M04: hold conservador sem refund/duplicação. Não há reserva fina numérica; o domínio inteiro é bloqueado |
| AC-R02-03 | **RESOLVED** | B13/D15, intent v1 e v2: outra instituição íntegra continua. Independência pelos inputs/atribuição/histórico institucionais; nunca inferida só por IDs |
| AC-R02-04 | **RESOLVED** | B14/B15/D03/D07/D16: outros períodos/famílias bloqueados sem prova suficiente. R-02 permanece PARTIALLY RESOLVED: não há liberação dentro da instituição ambígua |
| AC-TRUST-01 | **RESOLVED** | C01: DELETE privilegiado separado de pg_dump/pg_restore real; M06 e contraprova limpa. Evidência externa atual preservada fora do DB descartável |
| AC-TRUST-02 | **RESOLVED** | C05–C17: ausências, identidades, truncamento válido, posição preservada; M03/M05/M07/M08. Garantia de protocolo local; a posição mais recente precisa de autoridade/retenção externa real ainda pendente |
| AC-TRUST-03 | **EXTERNAL OPERATIONAL DEPENDENCY** | C18 demonstra segundo mecanismo se todas as testemunhas retrocedem. Não detectável sem evidência independente posterior; proteção operacional não aprovada por teste local |
| AC-REG-01 | **RESOLVED** | backend_full + process_crash supplement, Node, checks Django/Ruff/migrations/OpenAPI; seleção padrão documentada. Redis integration excluído e não aprovado; nenhuma alteração de interface requer browser |
| AC-GATE-01 | **RESOLVED** | gates: todos os settings/code gates falsos, perfis None; diff final. Sem publicação, configuração externa real ou habilitação |

### Finding e fronteira de confiança

| Item | Estado principal | Alcance exato |
| --- | --- | --- |
| R-01, código | **RESOLVED** | Publicações sucessivas/lote, auditoria e recuperação funcionam com base antiga + cadeia completa/posição atual; sem repin por release |
| R-02 | **PARTIALLY RESOLVED** | Ambiguidade não bloqueia instituições demonstravelmente independentes; toda a instituição afetada permanece em hold, inclusive outros períodos/famílias |
| Validação do protocolo TRUST, código | **RESOLVED** | Campos/tipos/identidades, base, sequência, digests, resultado original e testemunho de sufixo validados sob as premissas declaradas |
| PR-02 / armazenamento confiável | **EXTERNAL OPERATIONAL DEPENDENCY** | Resistência física a rollback, autoridade/posição atual, ACL, retenção, governança e exclusividade/failover reais não foram demonstrados/provisionados |
| Redis integration | **NOT VERIFIED** | Excluído pela seleção padrão, sem broker dedicado exercitado |
| Decisão estrutural bloqueadora nesta tarefa | Nenhuma | Não foi introduzido serviço novo nem liberação contábil fina; futuras escolhas F08 estão documentadas |

C18 NÃO é uma proteção aprovada: os 6 samples observados correspondem a dois
mecanismos para a mesma chave após violação deliberada de todas as testemunhas.
O teste demonstra o limite do modelo. A dependência operacional não é resolvida
por checksum, hash chain, UUID, fsync, diretório separado ou simulação local.

### Alterações somente desta tarefa

- `backend/apps/institutions/cohort_reporting.py`
- `backend/apps/institutions/external_evidence.py`
- `backend/apps/institutions/ledger_integrity.py`
- `backend/apps/institutions/management/commands/audit_analytics_ledger.py`
- `backend/apps/institutions/monthly.py`
- `backend/apps/institutions/operational_events.py`
- `backend/apps/institutions/publication_journal.py`
- `backend/config/settings/base.py`
- `backend/tests/conftest.py`
- `backend/tests/f07_evidence_fixtures.py`
- `backend/tests/f07_remediation_worker.py`
- `backend/tests/test_f07_ledger.py`
- `backend/tests/test_f07_remediation.py`
- `docs/bk-019-f07-decisions.md`
- `docs/bk-019-f07-implementation-report.md`
- `docs/bk-019-f07-operations-runbook.md`
- `docs/bk-019-f07-r01-r02-adversarial-matrix.md`
- `docs/bk-019-f07-r01-r02-remediation-report.md`
- `docs/bk-019-f07-r01-r02-verification.json`

O inventário não inclui `activation.js` como alteração da tarefa: seus bytes foram
preservados com o SHA-256 inicial. HEAD e branch permanecem os do baseline; staging
vazio. Modelos, migration append-only, matemática/perfis DP, contribuições,
contabilidade original, migrations UUID 0015–0017 e contratos fora do escopo não
foram alterados. Nenhum commit/push/merge/PR/rebase/amend ou gate habilitado.
O status e os fingerprints finais constam no JSON; logs/XML temporários têm
caminhos e hashes para confronto. A revisão independente posterior não foi executada.

O container dedicado foi parado ao término, após confirmar ausência de outras
conexões, restabelecendo seu estado inicial. Os dois bancos-base descartáveis
identificados foram preservados; os clones pg_restore criados pelos testes foram
removidos nos blocos finally. Nenhum volume ou banco preexistente foi descartado.

## 14. Consolidação de encerramento para revisão independente

Esta consolidação continuou o estado já implementado. Não houve reimplementação,
ampliação de escopo ou alteração adicional de código/testes. Os dois ensaios que
haviam sido informados como em execução já estavam completos. Foram confrontados
os logs, seus SHA-256 e o JUnit original; nenhum teste precisou ser reexecutado.

| Encerramento real | Resultado JUnit | Chamadas ao sampler antes da morte | Estado comprovado depois |
| --- | --- | --- | --- |
| Após intent durável, antes de inputs/RNG | PASS, 3,053 s | 0 | Zero releases confirmadas; intent preservada; H/F bloqueados na instituição; retry com zero sampler; outra instituição publica |
| Após prepared, antes do commit efetivo | PASS, 3,107 s | 3 para o vetor H | PostgreSQL reverte a release/snapshot; intent e prepared preservados; H/F bloqueados; retry com zero sampler; outra instituição publica |

Foi encerrada a árvore real do processo Windows, com sincronização observável e
limites de tempo. O segundo resultado não é uma confirmação de commit: o processo
morre ainda dentro de `atomic(durable=True)`. O sampler é simulado e os arquivos
externos são adaptadores locais mutáveis; essa distinção permanece obrigatória.

Os 16 logs de checks, 8 logs de mutações e 5 XMLs JUnit foram conferidos por hash;
os fingerprints dos arquivos da implementação também coincidiam integralmente com
a entrega anterior. Os 80 cenários da matriz têm testes referidos efetivamente
aprovados; 79 representam propriedades locais sob premissas explícitas e C18 continua
**EXTERNAL OPERATIONAL DEPENDENCY**. Esse total não soma casos sobrepostos nem
certifica armazenamento real. A tabela individual de AC da seção 13 permanece o
veredito: 11 critérios atendidos no escopo declarado e AC-TRUST-03 operacionalmente
pendente. R-02 continua **PARTIALLY RESOLVED** apesar do atendimento às regras
conservadoras: nenhuma liberação fina dentro de instituição ambígua foi demonstrada.

Confirmados os comportamentos: publicação sequencial/lote sem repin por release no
v2; isolamento institucional de intents ambíguas; composição racional original
preservada e hold integral para gasto potencial; ausência de refund e redraw após
rollback/restore com evidência atual; recuperação determinística de snapshot cohort
com release/proveniência originais. Release perdida não é recriada; snapshot v4 sem
material suficiente é recusado. Divergência global de evidência continua fail-closed.

O ensaio pg_dump/pg_restore foi real em clone descartável, com evidência fora do
banco. DELETE privilegiado e replay dos arquivos são probes/simulações separados.
Rollback de todas as fontes sem testemunho posterior permanece não detectável.
Privilégios/imutabilidade física, posição atual autêntica, retenção, fencing,
concorrência entre hosts e crash/failover do armazenamento futuro seguem pendentes.
O único integration/Redis deselecionado permanece **NOT VERIFIED**.

Veredito de encerramento: **implementação técnica consolidada e pronta para a
revisão final independente do Claude Code**, sob as premissas e limitações aqui
registradas. Isso não constitui aprovação daquela revisão, autorização F08 ou
prontidão de produção. Nenhum novo gate/perfil, commit, push, PR ou merge foi criado.
Os totais permanecem: 2.896 no comando backend completo; 9 no suplemento (2 novos,
7 revalidados), formando 2.898 casos backend distintos; 224 Node; M01–M08 detectadas
e 8 contraprovas limpas aprovadas. As mesmas guardas compartilhadas por M03/M08
continuam explicitadas, sem alegar oito mecanismos independentes.
