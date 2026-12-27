# BK-024 Fase 3, Bloco C: imagem, stack e operação (C2 a C6)

C2 a C4 seguem com o aceite `APPROVED WITH DOCUMENTED LIMITATIONS`.
A qualificação hospedada da publicação passou no SHA
`5778922f9ba5069175a3060f4eb217494341d8c9`, com a mesma árvore do merge
de teste do PR #23. O Bloco C continua aberto e a publicação não autorizou
merge ou produção. C5 e C6 têm aceite local
`APPROVED WITH DOCUMENTED LIMITATIONS`, e sua qualificação hospedada é exigida
no SHA publicado (D-F3C-R30). C7 e C8 não foram iniciados.

Uso, segredos e procedimentos: [ops/README.md](../ops/README.md). Infraestrutura
e C1: [bk-024-f3-iac.md](bk-024-f3-iac.md).

| Pacote | Entrega | Situação |
|---|---|---|
| C2 | Imagem autocontida e contrato candidato `/7` | Aceito localmente e qualificado no SHA publicado. P2-N01 encerrado no escopo abaixo |
| C3 | Compose, Caddy e Valkey | Aceito localmente e qualificado no SHA publicado |
| C4 | Segredos, bootstrap do banco, systemd e recuperação | Aceito localmente e qualificado no SHA publicado, inclusive G10 |
| C5 | Cópia e restauração, rotinas, diagnóstico e RV3-01 | Aceito localmente. RV6-11 e RV6-12 seguem para C8 |
| C6 | Release, manifesto e operador de deploy | Aceito localmente após a reverificação independente. RV7-01 e RV7-02 seguem para C7 |

## Contrato candidato `/7`

`clarus.capture-source/bk-024/7`, manifesto
`565adb78a2d5da8eabacecae8d47373c210b3f468a9306101fff33b1f2744eab`, com 256
arquivos. Em relação ao `/6`, mudam só `Dockerfile` e `.dockerignore`
(D-F3C-04). `/1` a `/6` estão preservados. O `/7` **não está congelado**: segue
candidato até C8.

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
| RV7-03 | Os registros não traziam as decisões recentes e citavam cinco grupos de `ops-host` | Documentos atualizados por D-F3C-R29 |
| RC3-01 | `ops-lab.py` dependia do Compose 5 e falharia com a versão do runner | Declaração de `env_file` conferida no arquivo de produção. Ensaio completo aprovado com Compose 2.38.2 e 5.8.1 |

### Abertos

Os itens desta tabela continuam abertos.

| ID | Finding | Encaminhamento |
|---|---|---|
| RC2-05 | Modo de entrega do `awslogs` não definido. O padrão do Docker é bloqueante | Exige decisão; qualificar na Fase 4 |
| RC2-06 | O bootstrap termina com sucesso mesmo quando só avisa que não revogou `CONNECT` nos bancos de manutenção | Decidir antes do RDS real |
| RC2-07 | Se os digests OCI divergirem, os jobs mostram a camada, não o arquivo. A imagem do BuildKit não está fixada | Continua aberto após o encerramento limitado de P2-N01 |
| RV6-11 | Uma mudança na origem durante a cópia de documentos descarta a geração, sem nova tentativa até a execução diária seguinte | **C8**, antes de ativar o timer de backup (D-F3C-R23 e R25) |
| RV6-12 | O estado local da cópia guarda um inventário privado por execução e não tem poda | **C8**, antes de ativar o timer de backup (D-F3C-R24 e R25) |
| RV7-01 | Um segundo Ctrl-C durante o smoke interrompe o fechamento do ingress, que fica aberto com o plano em `deploying` | **Início de C7**, antes do ensaio integrado (D-F3C-R28). Até lá, vale a [limitação](#limitações-operacionais-aceitas) |
| RV7-02 | Um sinal entre a gravação de `completed` e o pedido de partida da unidade deixa a stack no ar sem supervisor. `resume` responde que não há operação pendente | **Início de C7**, antes do ensaio integrado (D-F3C-R28). Até lá, vale a [limitação](#limitações-operacionais-aceitas) |
| RC3-03 | A conferência textual de `env_file` em `ops-lab.py` aceitaria um segundo documento YAML ou um bloco homônimo antes de `services`. Nenhum dos dois existe hoje | **C8** |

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
- **Ctrl-C repetido no smoke (RV7-01).** Pressione uma vez e aguarde o término do
  operador. Se o ingress ficar aberto em `deploying`, use `resume`, que começa
  por uma nova parada comprovada.
- **Interrupção no fim do deploy (RV7-02).** Se o operador informar interrupção e
  o plano estiver em `completed`, confira `systemctl is-active clarus-stack`. Com
  a unidade inativa, use `systemctl start clarus-stack`: ela assume os contêineres
  se as identidades e a saúde conferirem.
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
de log foram simulados. O resultado é local: a execução hospedada no SHA
publicado é conferida à parte.

## Pendências

### C7

A aprovação independente exigida por D-F3C-R18 foi obtida. O início depende da
qualificação hospedada de C5 e C6 e de autorização própria.

1. Corrigir RV7-01 e RV7-02 (D-F3C-R28).
2. Ensaio integrado N-1 → N, incluindo os cenários A, B e C da pré-análise.
3. Workflow de produção, sob autorização própria.

### C8

- Corrigir RV6-11 e RV6-12 em pacote complementar de C5, antes de ativar o timer
  de backup (D-F3C-R23 a R25).
- Corrigir RC3-03 e decidir o congelamento do `/7`.

### CI hospedada, antes do merge

- Todos os checks da [OP-03 corrente](bk-023-operational-pendencies.md#op-03-corrente-pr-do-bk-024)
  verdes no último commit, inclusive `ops` e todos os grupos de `ops-host`.
- Qualificação complementar, conforme a [regra de requalificação](bk-024-f3-ci.md#quando-requalificar).

### Fase 4

EBS, SSM, KMS, IAM, IMDS, RDS e CloudWatch reais (inclui R-08); DNS e ACME;
registry; capacidade em 4 GiB; latência do AOF em EBS; indisponibilidade durante a
recuperação e tempos de parada sob carga; RV-05 e RV2-04 antes do primeiro `apply`.
