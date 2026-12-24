# BK-024 Fase 3, Bloco C: imagem, stack e operação (C2 a C4)

Estado em 24/12/2026: **aceito localmente**, com o veredito
`APPROVED WITH DOCUMENTED LIMITATIONS`. A qualificação hospedada é obrigatória
antes do merge e ainda não havia sido observada quando este texto foi escrito. O
Bloco C continua aberto, C5 a C8 não foram iniciados e nada está autorizado para
produção.

Uso, segredos e procedimentos: [ops/README.md](../ops/README.md). Infraestrutura
e C1: [bk-024-f3-iac.md](bk-024-f3-iac.md).

| Pacote | Entrega | Situação |
|---|---|---|
| C2 | Imagem autocontida e contrato candidato `/7` | Aceito localmente. P2-N01 pendente |
| C3 | Compose, Caddy e Valkey | Aceito localmente |
| C4 | Segredos, bootstrap do banco, systemd e recuperação | Aceito localmente, inclusive o gate G10 |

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
| D-F3C-R04 | O Docker não religa contêineres. A recuperação automática é só da operação coordenada, supervisionada pelo systemd |
| D-F3C-R05 | A parada tem limite global e diagnostica quando fica incompleta, inclusive com o daemon indisponível |
| D-F3C-R06 | A qualificação hospedada executa `prepare`, `maintenance.py` e `distribute.py` de fato |
| D-F3C-R07 | A recuperação pode reiniciar a stack inteira, com limite inicial de seis partidas em duas horas. A indisponibilidade observada é aceita provisoriamente, até a medição no ambiente real |
| D-F3C-R08 | Contêiner `unhealthy` fica sob diagnóstico, sem reinício indiscriminado. O estado degradado precisa ser identificado e permanecer visível |
| D-F3C-R09 | `Wants=` no lugar de `Requires=`, desde que as precondições obrigatórias continuem verificadas |
| D-F3C-R10 | Aceita a limitação do daemon indisponível com contêineres ainda ativos. Estado desconhecido nunca equivale a parada concluída |

### Encerramento da revisão

| Decisão | Política |
|---|---|
| D-F3C-C4-FINAL-01 | Aceitar C2, C3 e C4 com `APPROVED WITH DOCUMENTED LIMITATIONS`. A qualificação hospedada continua obrigatória antes do merge |
| D-F3C-C4-FINAL-02 | Transferir RC3-03 para C8, na consolidação final dos controles da CI |
| D-F3C-C4-FINAL-03 | Manter como requisitos obrigatórios de C6 os itens [abaixo](#c6) |
| D-F3C-C4-FINAL-04 | Autorizar os quatro commits planejados |
| D-F3C-C4-FINAL-05 | Autorizar a publicação na branch existente e a conferência hospedada, sem merge |

## Findings

### Resolvidos

| ID | Finding | Resolução |
|---|---|---|
| RC2-01 | Após perda abrupta do host, o Docker religava parte da stack mesmo com deploy pendente | `restart: "no"` e recuperação só pela unidade. Conferido com queda e boot reais de um host descartável |
| RC2-02 | A queda do daemon prendia a parada até o timeout | Sondas do daemon e orçamento global de 480 s. Aceito com a limitação de D-F3C-R10 |
| RC2-03 | A CI não executava os scripts que operam o host | `ops-host.py` executa as entradas reais. Aceito localmente; execução hospedada pendente |
| RC2-08 | Falha transitória no boot deixava a stack parada | Coberto pelas novas tentativas da unidade |
| RC3-01 | `ops-lab.py` dependia do Compose 5 e falharia com a versão do runner | Declaração de `env_file` conferida no arquivo de produção. Ensaio completo aprovado com Compose 2.38.2 e 5.8.1 |

### Abertos

Nenhum destes está tecnicamente resolvido.

| ID | Finding | Encaminhamento |
|---|---|---|
| RC2-04 | Versão mínima do Compose não documentada nem verificada. A 2.24.6 recusa o arquivo; 2.38.2 e 2.40.3 funcionam | C6, junto da instalação |
| RC2-05 | Modo de entrega do `awslogs` não definido. O padrão do Docker é bloqueante | Exige decisão; qualificar na Fase 4 |
| RC2-06 | O bootstrap termina com sucesso mesmo quando só avisa que não revogou `CONNECT` nos bancos de manutenção | Decidir antes do RDS real |
| RC2-07 | Se os digests OCI divergirem, os jobs mostram a camada, não o arquivo. A imagem do BuildKit não está fixada | Tratar com P2-N01 |
| RC3-02 | Uma partida avulsa da unidade pode parar os contêineres de uma operação que detém a trava | **C6, obrigatório** |
| RC3-03 | A conferência textual de `env_file` em `ops-lab.py` aceitaria um segundo documento YAML ou um bloco homônimo antes de `services`. Nenhum dos dois existe hoje | **C8** |
| P2-N01 | Reprodutibilidade OCI: digest igual em dois runners independentes | Pendente da execução hospedada de `repro-a`, `repro-b` e `repro-compare` |

## Limitações operacionais aceitas

- **Daemon caído que não volta.** Contêineres e regras de rede existentes podem
  continuar atendendo, inclusive o ingress. O estado é declarado `UNKNOWN`.
- **Recuperação da stack inteira.** A queda de um processo reinicia tudo: cerca
  de 90 s nos ensaios, mais o encerramento do trabalho em curso, até 415 s.
- **Limite de tentativas.** Esgotadas as seis partidas em duas horas, a unidade
  fica em `failed` e só volta por ação do operador.
- **`systemctl stop` pode devolver 0** com parada incompleta ou desconhecida.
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

## Pendências

### C5

- RV3-01, correção obrigatória antes do ensaio de restauração.

### C6

1. Corrigir RC3-02.
2. Respeitar a trava de deploy, sem interferir em operação concorrente.
3. Verificar a parada efetiva dos serviços. O retorno de `systemctl stop` não é,
   sozinho, prova: usar `stack stop` igual a 0 ou conferir também
   `systemctl is-failed`.
4. Recusar operações que dependam de parada confirmada enquanto o estado for
   `UNKNOWN`.
5. Definir a retomada após o limite de tentativas e após `systemctl stop docker`.
6. Fixar a versão mínima do Compose (RC2-04).

### C8

- Corrigir RC3-03 e decidir o congelamento do `/7`.

### CI hospedada, antes do merge

- Todos os checks da [OP-03 corrente](bk-023-operational-pendencies.md#op-03-corrente-pr-do-bk-024)
  verdes no último commit, inclusive `ops` e os cinco grupos de `ops-host`.
- P2-N01.
- Qualificação complementar, conforme a [regra de requalificação](bk-024-f3-ci.md#quando-requalificar).

### Fase 4

EBS, SSM, KMS, IAM, IMDS, RDS e CloudWatch reais (inclui R-08); DNS e ACME;
registry; capacidade em 4 GiB; latência do AOF em EBS; indisponibilidade durante a
recuperação e tempos de parada sob carga; RV-05 e RV2-04 antes do primeiro `apply`.
