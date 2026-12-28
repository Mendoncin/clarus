# BK-024 Fase 3, Bloco C — imagem, stack, operação e ensaio de deploy

C2 a C4 seguem com o aceite `APPROVED WITH DOCUMENTED LIMITATIONS`.
A qualificação hospedada da publicação passou no SHA
`5778922f9ba5069175a3060f4eb217494341d8c9`, com a mesma árvore do merge
de teste do PR #23. A publicação não autorizou
merge ou produção. C5 e C6 têm aceite `APPROVED WITH DOCUMENTED LIMITATIONS`.
A qualificação hospedada passou no SHA
`fe2580adc5a1c9f1a49e14e0baa6c42536314a32`, incluindo os sete grupos de
`ops-host`. Foram conferidos o status, os passos e os metadados pela API.
O aceite preserva a ressalva sobre os bytes dos artefatos, que ficaram fora da
verificação (D-F3C-R31). A [OP-03](bk-023-operational-pendencies.md#op-03-corrente-pr-do-bk-024)
registra as execuções. A coordenação ratificou C7 como
`APPROVED WITH DOCUMENTED LIMITATIONS` após a
[qualificação hospedada](#qualificação-hospedada-de-c7) no PR #23.
C8 tem aceite `APPROVED WITH DOCUMENTED LIMITATIONS` (D-F3C-R47). A
[qualificação hospedada](https://github.com/Mendoncin/clarus/actions/runs/52352071507)
passou em `2d1c0db1d62fba441c84d684562be17b23f414f9`, com 21 de 21 jobs. Ver o
[relatório C8](bk-024-f3-c8.md) e o [encerramento da Fase 3](bk-024-f3-encerramento.md).

Uso, segredos e procedimentos: [ops/README.md](../ops/README.md). Infraestrutura
e C1: [bk-024-f3-iac.md](bk-024-f3-iac.md).

| Pacote | Entrega | Situação |
|---|---|---|
| C0 | Condições de entrada, inventário, evidências e gates | Aceite local ratificado com limitações |
| C1 | Montagem, bootstrap de host, IMDS e IaC operacional | Aceite local ratificado com limitações. Qualificação em EC2 na Fase 4 |
| C2 | Imagem autocontida e contrato `/7` | Aceito localmente e qualificado no SHA publicado. P2-N01 encerrado no escopo abaixo |
| C3 | Compose, Caddy e Valkey | Aceito localmente e qualificado no SHA publicado |
| C4 | Segredos, bootstrap do banco, systemd e recuperação | Aceito localmente e qualificado no SHA publicado, inclusive G10 |
| C5 | Cópia e restauração, rotinas, diagnóstico e RV3-01 | Aceito e qualificado em `fe2580a`. RV6-11 e RV6-12 seguem para C8 |
| C6 | Release, manifesto e operador de deploy | Aceito após a reverificação independente e qualificado em `fe2580a` |
| C7 | Transferência ao systemd, recuperação em `handoff`, ensaio N-1 → N e workflow de produção desarmado | Aceite ratificado com limitações. Run hospedado `52200067577` aprovado em 9/9 jobs |
| C8 | Backup, recuperação em `handoff`, controles do laboratório e consolidação | Aceite ratificado com limitações após revisão independente. Checks do PR e os 21 jobs complementares aprovados em `2d1c0db` |

## Contrato `/7`

`clarus.capture-source/bk-024/7`, manifesto
`565adb78a2d5da8eabacecae8d47373c210b3f468a9306101fff33b1f2744eab`, com 256
arquivos. Em relação ao `/6`, mudam só `Dockerfile` e `.dockerignore`
(D-F3C-04). `/1` a `/6` estão preservados. O `/7`
está congelado (D-F3C-R49) em
`BK024_V7_BASELINE = 0bffa13fad2cad029740c52ec6429694cb1b68f0`, definido em
`backend/tests/verify_bk022_sources.py`. Mudar um arquivo protegido exige um
contrato sucessor. A integração do PR exige **merge commit**, porque squash ou
rebase quebraria as baselines.

## Decisões

### Operação

| Decisão | Política |
|---|---|
| D-F3C-07 | Cópia diária de documentos, retenção inicial de 30 dias |
| D-F3C-08 | Analytics e sessões entregues desativados; ativação sob autorização específica |
| D-F3C-09 | Snapshot RDS criado por operador ou pipeline com identidade própria |
| D-F3C-R04 | O Docker não religa contêineres. A recuperação automática é só da operação coordenada, supervisionada pelo systemd |
| D-F3C-R05 | A parada tem limite global e diagnostica quando fica incompleta, inclusive com o daemon indisponível |
| D-F3C-R06 | A qualificação hospedada executa `prepare`, `maintenance.py` e `distribute.py` de fato |
| D-F3C-R07 | A recuperação pode reiniciar a stack inteira, com limite inicial de seis partidas em duas horas. A indisponibilidade observada é aceita provisoriamente, até a medição no ambiente real |
| D-F3C-R08 | Contêiner `unhealthy` fica sob diagnóstico, sem reinício indiscriminado. O estado degradado precisa ser identificado e permanecer visível |
| D-F3C-R09 | `Wants=` no lugar de `Requires=`, desde que as precondições obrigatórias continuem verificadas |
| D-F3C-R10 | Aceita a limitação do daemon indisponível com contêineres ainda ativos. Estado desconhecido nunca equivale a parada concluída |
| D-F3C-R11 | Aplicar a correção qualificada de RV3-01 em `data_volume.py` e `init_data.py` |
| D-F3C-R12 | Atualizar somente os dois hashes de G3 afetados pela correção, com preservação das referências e evidências históricas |
| D-F3C-R13 | Encaminhar C5 e C6 consolidados para revisão independente conjunta |
| D-F3C-R14 | C5 aceito com limitações documentadas, incluindo RV3-01 e os dois pins de G3 |
| D-F3C-R15 | Remediar RV6-01 a RV6-05, RV6-07 e RV6-08 |
| D-F3C-R16 | Em `deploying`, admitir retomada com revalidação da prova original expirada e nova autorização explícita |
| D-F3C-R17 | Qualificar o operador real em ambiente descartável com systemd, Docker e PostgreSQL reais |
| D-F3C-R18 | Manter C7 bloqueado até a aprovação independente de C6 |
| D-F3C-R19 | Aceitar em `compose-version` o sufixo do pacote do Ubuntu (RV6-09), sem alterar o mínimo de 2.30.0 |
| D-F3C-R20 | Ratificar a correção de RV6-10: SIGHUP e SIGTERM durante a operação acionam a parada do ingress |
| D-F3C-R21 | Submeter RV6-11 e RV6-12 a decisão individual, sem aceite automático e sem modificar C5 nesta etapa |
| D-F3C-R22 | Aceitar que a recuperação automática termina com as seis partidas em duas horas. O retorno segue o [procedimento manual](../ops/README.md#recuperação-manual-após-o-limite), sem ampliar limites nem flexibilizar a exclusão mútua |
| D-F3C-R23 | Corrigir RV6-11 com até três novas tentativas, intervalos controlados, gerações independentes, preservação das cópias válidas e exclusão mútua. Falhas de integridade ou autorização não são repetidas indiscriminadamente |
| D-F3C-R24 | Corrigir RV6-12 com limpeza dos inventários locais próprios com mais de 30 dias, preservando evidências vinculadas a operações pendentes. Nenhum objeto dos buckets é excluído |
| D-F3C-R25 | Fazer as duas correções em um pacote complementar de C5 durante C8, obrigatoriamente antes de ativar o timer de backup. Não bloqueiam C6 nas condições conhecidas |
| D-F3C-R26 | Realizar a reverificação independente de C6 |
| D-F3C-R27 | Ratificar a independência da reverificação e aceitar C6 com limitações documentadas |
| D-F3C-R28 | Corrigir RV7-01 e RV7-02 no início de C7, antes do ensaio integrado |
| D-F3C-R29 | Corrigir RV7-03 e criar os cinco commits lógicos recomendados na revisão |
| D-F3C-R30 | Autorizar push normal para a branch existente e exigir CI hospedada verde no novo SHA |
| D-F3C-R31 | Aceitar a qualificação hospedada de C5 e C6 em `fe2580a`, com ressalva sobre os bytes dos artefatos hospedados |
| D-F3C-R32 | Autorizar C7 e tratar RV7-01 e RV7-02 antes do ensaio integrado |
| D-F3C-R33 | Entregar o workflow de produção desarmado, sem credenciais ou destino real |
| D-F3C-R34 | Reservar a consolidação, o congelamento e a qualificação complementar final ao C8 |
| D-F3C-R35 | Remediar o impasse de `handoff` degradado encontrado em RV8-01 |
| D-F3C-R36 | Ampliar a cobertura de RV8-02 a RV8-04 |
| D-F3C-R37 | Reservar o GitHub Environment `production` à Fase 4 (RV8-05) e aceitar a ressalva de RV8-06 |
| D-F3C-R38 | Submeter o delta a reverificação independente incremental |
| D-F3C-R39 | Exigir a qualificação hospedada específica de `deploy` antes de iniciar C8, após autorização de publicação e acionamento |
| D-F3C-R40 | Aceitar C7 com limitações documentadas |
| D-F3C-R41 | Transferir RV9-01 e RV9-02 para C8. RV9-01: verificar a disponibilidade da credencial owner antes de interromper os serviços, sem expor seu conteúdo. RV9-02: documentar e qualificar um procedimento autorizado de reparação de grants, sem correção automática |
| D-F3C-R42 | Aceitar RV9-03 como informativo e RV9-04 como sanado pela reverificação da árvore final |
| D-F3C-R43 | Autorizar os três commits lógicos recomendados e o push normal para a branch do PR #23 |
| D-F3C-R44 | Consolidar o aceite independente da remediação de rede do laboratório de C7, no escopo local, e registrar RL-01 a RL-05 |
| D-F3C-R45 | Encaminhar RL-01, cobertura do filtro IMDS, para C8 |
| D-F3C-R46 | Autorizar os commits e o push fast-forward no PR #23, preservando os cinco arquivos auditados. Falha hospedada é diagnosticada, sem retry automático. `qualificacao-deploy` só é reaplicada com todos os checks verdes no novo SHA |
| D-F3C-R47 | Aceitar C8 com limitações documentadas. O encerramento da Fase 3 depende dos 21 jobs complementares e do aceite final |
| D-F3C-R48 | Registrar F-01, F-02 e F-04 como pendências obrigatórias antes da ativação ou do uso real dos respectivos mecanismos, sem remediação nesta etapa |
| D-F3C-R49 | Criar os cinco commits lógicos, congelar o `/7` no quinto com referência ao quarto (F-03) e publicar por push fast-forward no PR #23 |
| D-F3C-R50 | Consolidar o encerramento documental da Fase 3 em um único commit só de documentação, sem merge. A qualificação `52352071507` atesta somente `2d1c0db` |
| D-F3C-R51 | Manter a Fase 4 adiada até autorização específica, associada à perspectiva de adoção comercial, e transferir a ela as qualificações em AWS real |

### Encerramento da revisão

| Decisão | Política |
|---|---|
| D-F3C-C4-FINAL-01 | Aceitar C2, C3 e C4 com `APPROVED WITH DOCUMENTED LIMITATIONS`. A qualificação hospedada continua obrigatória antes do merge |
| D-F3C-C4-FINAL-02 | Transferir RC3-03 para C8, na consolidação final dos controles da CI |
| D-F3C-C4-FINAL-03 | Manter como requisitos obrigatórios de C6 os itens então pendentes, tratados na [entrega conjunta](#entrega-conjunta-c5-e-c6) |
| D-F3C-C4-FINAL-04 | Autorizar os quatro commits planejados |
| D-F3C-C4-FINAL-05 | Autorizar a publicação na branch existente e a conferência hospedada, sem merge |

## Publicação de C2 a C4

A coordenação ratifica os cinco commits publicados, na ordem `dfda53b`
(imagem), `6d48619` (stack), `c417433` (operação), `9e79700`
(qualificação) e `5778922` (consolidação documental). Os jobs de
contratos, perfis, IaC e merge gates do PR passaram no SHA publicado,
incluindo `ops`, os cinco grupos de `ops-host` e os três jobs de
reprodutibilidade. A observação conferiu status, passos e digests
fornecidos pela API. Logs completos e bytes dos artefatos hospedados
não foram examinados independentemente.

P2-N01 fica encerrado no escopo de dois builds independentes, sem cache,
de digest OCI igual em `linux/amd64`, em execuções temporalmente próximas.
A atribuição de divergências a arquivos e o pin do BuildKit continuam
abertos em RC2-07.
[Merge gates da publicação](https://github.com/Mendoncin/clarus/actions/runs/51633431826)

## Findings

### Resolvidos

| ID | Finding | Resolução |
|---|---|---|
| RC2-01 | Após perda abrupta do host, o Docker religava parte da stack mesmo com deploy pendente | `restart: "no"` e recuperação só pela unidade. Conferido com queda e boot reais de um host descartável |
| RC2-02 | A queda do daemon prendia a parada até o timeout | Sondas do daemon e orçamento global de 480 s. Aceito com a limitação de D-F3C-R10 |
| RC2-03 | A CI não executava os scripts que operam o host | `ops-host.py` executa as entradas reais. Aceito localmente e repetido na qualificação hospedada de 5778922 |
| RC2-08 | Falha transitória no boot deixava a stack parada | Coberto pelas novas tentativas da unidade |
| RV6-09 | `compose-version` recusava o Compose do pacote do Ubuntu por causa do `~` na versão | Sufixo de build aceito; versões abaixo do mínimo e pré-releases continuam recusadas. Qualificado com `2.40.3+ds1-0ubuntu1~24.04.1` real |
| RV6-10 | A perda do terminal no smoke deixava o ingress aberto em `deploying` | SIGHUP e SIGTERM fecham o ingress, e a repetição desses sinais depois do primeiro não interrompe o fechamento. Regressão no grupo `operator`. SIGKILL ou queda do host continuam exigindo retomada. Ctrl-C repetido é tratado em RV7-01 |
| RV7-01 | Um segundo Ctrl-C durante o fechamento podia deixar o ingress aberto em `deploying` | C7 protege o fechamento e registra a prova ou o estado indeterminado em `ingress_stop`. Regressão no grupo `interruptions` |
| RV7-02 | Uma interrupção após `completed` podia deixar a stack sem supervisor | C7 persiste `handoff` e só confirma o deploy após a adoção pelo systemd |
| RV7-03 | Os registros não traziam as decisões recentes e citavam cinco grupos de `ops-host` | Documentos atualizados por D-F3C-R29 |
| RV8-01 | Um plano em `handoff` não tinha saída quando os contêineres paravam | `recover-handoff`, com autorização explícita e a mesma release. Aceito com as limitações de RV9-01 e RV9-02 |
| RV8-02 | Três proteções de C7 não tinham teste que detectasse sua remoção | Cada remoção isolada é detectada pela asserção correspondente |
| RV8-03 | O ensaio não verificava o isolamento entre instituições | Dados distintos, resposta dependente do RAG e recusas cruzadas em A, B e C |
| RV8-04 | O ensaio não reiniciava o Docker durante o deploy | Reinício real durante o smoke no grupo `interruptions` |
| RV8-06 | A evidência original de A e C reunia tentativas e retomadas | Ressalva aceita em D-F3C-R37. Os três cenários passaram desde zero nas duas revisões |
| RV9-04 | Parte dos logs da remediação veio de uma versão intermediária de `deployment-host.py` | Sanado pela reverificação da árvore final (D-F3C-R42) |
| RC3-01 | `ops-lab.py` dependia do Compose 5 e falharia com a versão do runner | Declaração de `env_file` conferida no arquivo de produção. Ensaio completo aprovado com Compose 2.38.2 e 5.8.1 |

### Resolvidos em C8

Remediações confirmadas pela [revisão independente](bk-024-f3-c8.md#revisão-independente).

| ID | Remediação |
|---|---|
| RV6-11 | Até três novas tentativas de cópia para alterações concorrentes, sob a mesma trava e com gerações independentes |
| RV6-12 | Poda de inventários locais elegíveis aos 30 dias, com reserva da última geração e das evidências necessárias |
| RV9-01 | Prova de sessão owner por TLS antes da interrupção dos serviços |
| RV9-02 | Ação separada de reparação de grants, com autorização, parada comprovada e a mesma release |
| RC3-03 | Leitura de um único documento YAML com verificação dentro de `services` e rejeição de chaves duplicadas |
| RL-01 | Sonda de pacotes em `entries`, com metadados sintéticos nas rotas da rede do laboratório |

### Abertos e limitações registradas

Os itens desta tabela mantêm os encaminhamentos registrados.

| ID | Finding | Encaminhamento |
|---|---|---|
| RC2-05 | Modo de entrega do `awslogs` não definido. O padrão do Docker é bloqueante | Exige decisão; qualificar na Fase 4 |
| RC2-06 | O bootstrap termina com sucesso mesmo quando só avisa que não revogou `CONNECT` nos bancos de manutenção | Decidir antes do RDS real |
| RC2-07 | Se os digests OCI divergirem, os jobs mostram a camada, não o arquivo. A imagem do BuildKit não está fixada | Continua aberto após o encerramento limitado de P2-N01 |
| F-01 | A última geração só é reconhecida por `last-completed.json`. Sem ele, ou com ele atrasado, a poda remove o inventário local da geração concluída mais recente após 30 dias. A cópia remota não é afetada | Baixa. **Obrigatório antes de ativar o timer de backup** (D-F3C-R48) |
| F-02 | Um erro de sistema na poda, como `EPERM`, interrompe a execução antes da cópia e se repete nas seguintes | Baixa. **Obrigatório antes de ativar o timer de backup** (D-F3C-R48) |
| F-04 | Os testes não detectam nove mutações: retenção de 1 dia, identidade ignorada, symlink de arquivo, três pré-condições isoladas do reparo, resultado da sonda owner, `extends` e `include` | Baixa, cobertura. **Obrigatório** antes de ativar o timer (retenção), antes do uso real de `recover-handoff` e `repair-handoff-grants` (owner e reparo) e antes de adotar `extends` ou `include` no Compose (D-F3C-R48) |
| RV8-05 | O workflow de produção não usa o GitHub Environment `production` | **Fase 4** (D-F3C-R37) |
| RV9-03 | `ingress_stop` permanece `UNKNOWN` no plano concluído | Aceito como informativo (D-F3C-R42). Não altera as decisões do operador |
| RL-02 | A imagem N dos ensaios locais de A, B e C foi construída de `fe2580a`, não de `0edde47`, e o relatório da remediação não informa isso | Baixa, evidência. Registrado, não bloqueante. Impacto local nulo: o operador exercitado é o de `0edde47` e, no backend, só muda um teste |
| RL-03 | Os logs originais da remediação não registram o hash de `lab-network.sh` | Baixa, evidência. Registrado, não bloqueante. Os logs da revisão registram o hash |
| RL-04 | A afirmação de que o controle negativo falha com a mesma pilha da CI não pôde ser verificada, porque o log hospedado não foi localizado nos pacotes consultados | Informativa. Registrado, não bloqueante |
| RL-05 | Se o `ExecStart` do Docker tiver mais de uma linha, `lab-network.sh` termina com erro e sem mensagem | Informativa. Registrado, não bloqueante |

## Limitações operacionais aceitas

- **Daemon caído que não volta.** Contêineres e regras de rede existentes podem
  continuar atendendo, inclusive o ingress. O estado é declarado `UNKNOWN`.
- **Recuperação da stack inteira.** A queda de um processo reinicia tudo: cerca
  de 90 s nos ensaios, mais o encerramento do trabalho em curso, até 415 s.
- **Limite de tentativas.** Esgotadas as seis partidas em duas horas, a unidade
  fica em `failed` e só volta por ação do operador. Aceito em D-F3C-R22, com
  [procedimento manual](../ops/README.md#recuperação-manual-após-o-limite).
- **`systemctl stop` pode devolver 0** com parada incompleta ou desconhecida.
- **Contenção com a API fora do ar.** Se outra operação já detém a trava quando a
  API cai, a recuperação é adiada e o ingress pode continuar ativo.
- Em C7, consulte `ingress_stop` depois de uma interrupção e use `resume` com
  o mesmo destino. Em `handoff`, a retomada confirma a adoção dos mesmos seis
  contêineres, conforme o [procedimento do operador](../ops/deploy/README.md).
- **`handoff` sem supervisor.** Com o daemon sem resposta ou SIGKILL no smoke, o
  ingress pode continuar atendendo até uma intervenção autorizada.
- **`recover-handoff` não troca de release.** Se ela não passar no smoke, o plano
  fica em `handoff`. Não há rollback nem restauração automáticos.
- Após `systemctl stop docker`, iniciar só o Docker não traz a stack de volta.
- Se `maintenance.py` for morto à força, a trava é liberada com o contêiner
  possivelmente ativo. A inspeção é manual.

## Qualificação local

| Verificação | Resultado |
|---|---|
| Ensaio integrado `rds-lab.sh` | Aprovado com Compose 2.38.2 em Docker 28.0.4 e 29.10.1, e com Compose 5.8.1 em Docker 29.10.1 |
| Cinco grupos de `ops-host.py` | Aprovados com Docker 29.1.3 e 28.0.4 |
| Regressões injetadas nas entradas do host | 14 de 14 detectadas |
| Política da CI | 137 testes |
| Contratos `/2` a `/7` | 116 testes |

SSM, S3, PostgreSQL, montagem do EBS e o driver de log foram simulados conforme o
ensaio. Docker aninhado não equivale ao runner hospedado.

## Entrega conjunta C5 e C6

RV3-01 foi corrigido nos dois arquivos de C1 autorizados e os respectivos
hashes de G3 foram atualizados. A primeira repetição da adoção verifica
a transição de identidade após a recuperação do journal. RC2-04 exige
Compose 2.30.0 e é conferido em `prepare`. RC3-02 usa a
trava e a identidade da invocação para proteger os contêineres da operação
autorizada. O operador persiste a parada, recusa `UNKNOWN` e protege a
transição a `deploying`. Os procedimentos de backup, diagnóstico e deploy
estão em [Operação](../ops/README.md). A primeira revisão independente
aceitou C5 e apontou os findings RV6 para C6. Depois da remediação, a
reverificação independente de 27/12/2026 aceitou C6 com o veredito
`APPROVED WITH DOCUMENTED LIMITATIONS`, ratificado por D-F3C-R27.

Ela reproduziu os sete grupos de `ops-host` com systemd, Docker e PostgreSQL
reais em hosts locais descartáveis, os 379 testes de contratos e de política da
CI e os gates G9, G10, G11, G13, G15 e G16. G1 a G8 foram mantidos por
identidade das entradas. O esgotamento das seis partidas foi aceito como
evidência herdada. SSM, S3, snapshot do RDS, EBS, canal de evidências e driver
de log foram simulados. O aceite hospedado de R31 se aplica à publicação de
C5 e C6.

## Pendências

### C7

R32 autorizou as duas remediações e o ensaio N-1 → N nos cenários A, B e C.
O workflow `Qualification` seleciona `deploy` manualmente e inclui os
cenários em `all`, também acionado pela label `qualificacao-completa`
(D-F3C-10). A execução complementar que vale para encerramento fica no SHA
final de C8. R33 mantém o workflow produtivo restrito à validação manual
em `main`, seguida de recusa explícita. A Fase 4 tem autorização própria.

A revisão independente deu `CHANGES REQUIRED` para C7.1 e para o
consolidado, e `APPROVED WITH DOCUMENTED LIMITATIONS` para C7.2 e C7.3.
Em RV8-06, a evidência original de A e C reúne tentativas e retomadas
nos mesmos hosts. O revisor executou A, B e C continuamente desde zero
em hosts separados e registrou os três resultados positivos.

R35 autoriza `recover-handoff` para restabelecer a mesma release instalada
quando os contêineres anteriores já não permitem adoção. A partida normal
da unidade conserva sua política de recuperação e seus limites. R37 mantém
o GitHub Environment `production` reservado à Fase 4. O gate hospedado de
R39 usa a label `qualificacao-deploy` no PR, conforme a
[política da CI](bk-024-f3-ci.md#suítes).

A reverificação independente de 27/12/2026 deu `APPROVED WITH DOCUMENTED
LIMITATIONS` a C7, ratificado por D-F3C-R40. Ela reproduziu, em hosts systemd
locais e descartáveis:

- a recuperação após queda da API, reinício do Docker e reinício do host, com
  cortes durante a própria recuperação;
- os três mutantes de RV8-02 e o reinício do Docker durante o smoke;
- A, B e C desde zero, com isolamento institucional;
- os 392 testes de contratos e de política da CI.

G11, parte de G9 e seis grupos de host de G10 foram mantidos por identidade das
entradas. O reinício do host é de laboratório e não qualifica EC2. A suíte
`deploy` hospedada não inclui esse caso.

#### Rede do laboratório

A [suíte `deploy`](https://github.com/Mendoncin/clarus/actions/runs/52136620343)
em `8dc9309` falhou no cenário C, pelo limite de partidas do Docker, tratado em
`0edde47`. Nesse SHA, os
[merge gates](https://github.com/Mendoncin/clarus/actions/runs/52180717440)
falharam em `ops-host (dependencies)` e `ops-host (contention)`. O diagnóstico
aponta um processo do runner que já ocupa `127.0.0.2:443` e impede o ingress de
usar a porta. Esse processo ainda não foi identificado no runner.

A remediação põe o Docker e o laboratório em uma rede própria, sem mudar
produto, operador, compose, contratos ou workflows. A revisão independente
aprovou-a no escopo local, sem achado bloqueante. Os arquivos aceitos em
`tools/ci/` são:

| Arquivo | SHA-256 |
|---|---|
| `lab-network.sh` | `5d53f33d00fcb4c15e137a06577af1326cd6af0807caee9c5dfa2495c5e5b0b5` |
| `ops-host.py` | `cd9dde664b19082aa4ad4b847fd95b8d939d9f06d49ca9208d99a693f1c0eca7` |
| `deployment-host.py` | `5cc06fd6933c02a8bec5043d077d55dca7c27cc787b2750a92b5c664ee1484f6` |
| `deploy-lab.py` | `d06cfcd381b88ad987102790c099f45f4272cf98c1508387973479221570a956` |
| `deploy.sh` | `716a8c3e761cea45dc36e4ce7b55a1c1d788485a08c1bd091868447f92a80ea1` |

O revisor comprovou a prova de fechamento do ingress, o filtro IMDS com pacotes
reais, a preservação do ocupante da porta e a recuperação após dois reinícios do
host. Ele não repetiu A, B e C completos nem todos os grupos. Três dos mutantes
usaram blocos de asserções copiados do harness, não o cenário C completo.

Os merge gates de `3213c40` passaram nos sete grupos de host, inclusive
`dependencies` e `contention`. Na qualificação `deploy`, A, B e C e os quatro
grupos de interrupção passaram, com artefatos registrados. Esse resultado
comprova a execução hospedada da remediação. A identidade do ocupante e os
detalhes do proxy e DNS do runner continuam sem verificação específica. A
faixa `10.213.0.0/30` é fixa, e um conflito idêntico segue sem ensaio. A unidade
`clarus-stack` fica na rede do host. Reavalie isso se ela passar a verificar portas.

#### Qualificação hospedada de C7

PR #23 em `feat/bk-024-deploy-infrastructure`, HEAD
`3213c4054fc07bd3d4b93344e7e99126d15f6a76`. A tentativa 1 do run
`52200067577` passou em 21min22s, com 9/9 jobs previstos aprovados e nove
artefatos disponíveis. A referência testada foi
`2a1dae0e1ebae19c6e58f4aa7947134954a425f8`, com árvore
`e3fd61fad667a17152990e24632034e09d87e98c`, idêntica à árvore do HEAD.
A conferência abrangeu status, referência e metadados dos artefatos.
Os bytes dos artefatos seguem fora do escopo conferido.
[Run de qualificação](https://github.com/Mendoncin/clarus/actions/runs/52200067577)

### C8

O [relatório de implementação](bk-024-f3-c8.md) registra o delta, os ensaios, a
matriz de qualificação final, a revisão independente, o congelamento do `/7` e o
checklist de encerramento. O timer de backup só pode ser ativado depois de
resolvidos F-01, F-02 e a parte de retenção de F-04.

### CI hospedada, antes do merge

- Todos os checks da [OP-03 corrente](bk-023-operational-pendencies.md#op-03-corrente-pr-do-bk-024)
  verdes no último commit, inclusive `ops` e todos os grupos de `ops-host`.
- Qualificação complementar, conforme a [regra de requalificação](bk-024-f3-ci.md#quando-requalificar).

### Fase 4

EBS, SSM, KMS, IAM, IMDS, RDS e CloudWatch reais (inclui R-08); DNS e ACME;
registry; capacidade em 4 GiB; latência do AOF em EBS; indisponibilidade durante a
recuperação e tempos de parada sob carga; RV-05 e RV2-04 antes do primeiro `apply`; GitHub
Environment `production` (RV8-05).
