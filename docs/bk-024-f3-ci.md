# BK-024 Fase 3, Bloco A: CI

Estado: **encerrado documentalmente em 22/12/2026**, com limitações registradas. A
qualificação complementar mais recente e os checks obrigatórios, incluindo IaC, valem
para `2d1c0db`, com o contrato `/7` congelado. Uma nova publicação segue a regra de
[requalificação](#quando-requalificar). Ver [Encerramento](#encerramento-do-bloco-a) e
o [encerramento da Fase 3](bk-024-f3-encerramento.md).

## Workflows

| Workflow | Job | Push | PR | Manual ou label |
|---|---|---|---|---|
| `bk022-contracts.yml` | `source-contracts` | Sim | Sim | Sim |
| `bk023-systemic.yml` | `r1` | Sim | Sim | Sim |
| `bk023-systemic.yml` | `r2`, `r3` | — | Sim | Sim |
| `ci-gates.yml` | `static`: Ruff, formatação, espaços no delta, política da CI | Sim | Sim | Sim |
| `ci-gates.yml` | `migrations`, `image`, `grants` | — | Sim | Sim |
| `ci-gates.yml` | `ops`, `ops-host` (sete grupos), `repro-a`, `repro-b`, `repro-compare` (Bloco C) | — | Sim | Sim |
| `iac.yml` | `validate` (Bloco B) | Sim | Sim | Sim |
| `qualification.yml` | lotes, `consolidate`, `browser`, `valkey`, artefato de deploy, interrupções e A/B/C | — | — | Sim |

Em C5 e C6, `ops` passa a exercitar a máquina de estados, as falhas de
backup, o manifesto e a restauração coordenada em PostgreSQL e Moto.
`repro-a` importa a imagem OCI que construiu e verifica o bundle com o
inventário efetivo de migrations dessa imagem. `repro-compare` compara
os digests dos builds independentes. Os grupos `operator` e
`contention` de `ops-host` executam o operador real e a disputa longa da
trava em hosts descartáveis. Esses acréscimos precisam de execução
hospedada no SHA da entrega.

### Inventário de `ops-host`

| Grupo | Executor | Cobertura |
|---|---|---|
| `entries` | `ops-host.py` | `prepare`, SSM ausente ou inalcançável, distribuição, entradas e jobs de manutenção, mutações e prova com pacotes do filtro IMDS na rede do Docker |
| `services` | `ops-host.py` | Política distribuída, queda de reconciler ou ingress, serviço degradado, parada intencional e deploy pendente |
| `dependencies` | `ops-host.py` | Serviços de dados, worker, falha em partida parcial e readiness negativa |
| `daemon` | `ops-host.py` | Reinício planejado, queda do Docker, falha na retomada e perda abrupta do host simulada |
| `shutdown` | `ops-host.py` | Operação administrativa, daemon sem resposta ou perdido durante a parada e orçamento global de parada |
| `operator` | `deployment-host.py` | Operador de deploy, retomada e revalidação de evidência, desligamento de ingress e autorização |
| `contention` | `deployment-host.py` | Disputa prolongada da trava compartilhada pelo operador e pelo systemd |

`backend/tests/test_ci_policy.py` verifica esta matriz, os pins, as permissões, a
concorrência, os locks e a divisão em lotes. Mudar um deles exige mudar o teste.

- **Concorrência.** Um push novo cancela só a execução anterior da mesma branch ou
  do mesmo PR. Pushes em `main` e execuções manuais têm grupo próprio e nunca são
  cancelados.
  Reaplicar a label substitui a qualificação anterior daquele PR.
- **Permissões.** A CI lê o conteúdo do repositório. O workflow manual de
  autorização produtiva tem `permissions: {}` e termina em recusa explícita.
- **Artefatos.** 14 dias para imagem e grants, 30 dias para os demais. Copie as
  evidências de um marco de release antes disso.
- **IaC.** O Bloco B acrescenta o gate local descrito em [infra/README.md](../infra/README.md).
  Decisões, critério A7 e exceções estão em [bk-024-f3-iac.md](bk-024-f3-iac.md).
  A publicação foi autorizada (D-F3B-FINAL-05). O check `iac / validate` foi qualificado em `5a791b2`, conforme D-F3C-01 e a [qualificação hospedada da IaC](bk-024-f3-iac.md#qualificação-hospedada).
  O ensaio de deploy pertence ao Bloco C.
- **Operação.** Os jobs do Bloco C e as pendências estão em [bk-024-f3-operacao.md](bk-024-f3-operacao.md).
- **Branch protection** não está configurada. Os nomes dos jobs acima são os que
  ela deve exigir.

## Dependências

| Lock | Uso | Conteúdo |
|---|---|---|
| `requirements.lock` | Imagem | Protegido pelo `/6`, sem mudança |
| `requirements-dev.lock` | Todos os jobs, menos Moto | Runtime mais pytest e Ruff, sem setuptools |
| `requirements-p5-test.lock` | Moto/P5 e inventário | O anterior mais Moto, com setuptools |

EF03 recusa o setuptools, que o Moto instala. Por isso há dois ambientes, e
`tools/ci/lab.py` recusa o lote no ambiente errado. `tools/ci/venv.sh` instala
sempre com `--require-hashes` em um ambiente novo e roda `pip check`.
Para executar `rds-lab.sh` localmente, use o ambiente do lock P5 no `PATH`.
O job `ops` já prepara esse ambiente antes da leitura da fonte YAML.

Para atualizar, edite o `.txt` e repita o comando registrado no cabeçalho do lock.
O `uv` mantém as versões já fixadas. Para trazer uma nova versão, use
`--upgrade-package`.

As actions são fixadas por SHA. Para atualizar, confira o commit da tag no
repositório oficial e troque o SHA e o comentário juntos.

## Qualificação complementar

Só um pedido explícito a inicia. Não há agenda, e abrir ou atualizar um PR não a
dispara.

| Pedido | Quando usar | O que roda |
|---|---|---|
| Label `qualificacao-completa` no PR | Antes do merge do BK-024 (D-F3A-01) | `all` |
| **Actions → Qualification → Run workflow** | Depois que o arquivo existir na branch padrão, exigência do GitHub | A suíte escolhida |

### Pela label

1. Uma vez, a coordenação cria a label `qualificacao-completa` no repositório. O
   nome é comparado por inteiro.
2. Espere os checks obrigatórios do último commit ficarem verdes. Confirme que o PR
   não tem conflito com a base: com conflito, o GitHub não executa workflows de PR.
3. Aplique a label. A execução aparece em **Actions → Qualification** como
   `Qualification: PR #N, label qualificacao-completa`.
4. Para repetir, remova a label e aplique de novo. Remover não dispara nada.

Outra label cria uma execução com todos os jobs ignorados. Ela não gasta minutos,
não cancela a qualificação em andamento e **não é um resultado**. Quem pode aplicar
labels pode iniciar a execução, que só tem leitura do repositório e dados sintéticos.

### O que foi testado

Em um PR, o GitHub testa a integração do HEAD com a base, não o HEAD sozinho. O
job `plan` publica a referência no resumo e no artefato `tested-reference`, e cada
job a repete no log:

| Campo | Significado |
|---|---|
| `tested_commit`, `tested_tree` | Commit de integração usado no checkout e sua árvore |
| `pr_head` | Último commit do PR quando a label foi aplicada |
| `base_merged` | Commit da base que entrou na integração |
| `base_in_event` | Base informada no evento, que pode ser mais antiga |

O job falha se o checkout não for o commit do evento ou se a integração não contiver
o HEAD do PR. No registro do marco, guarde o link da execução, `pr_head`,
`base_merged` e `tested_commit`.

### Quando requalificar

O resultado vale para aquele `pr_head` e aquela `base_merged`. A label continua no PR
depois de um push novo, mas **não** atesta o commit novo.

- Requalifique se mudar código, teste, dependência, migration, imagem, configuração
  de deploy ou workflow, no PR ou na base.
- Um commit só de documentação pode manter o resultado, se a coordenação registrar o
  diff entre os dois commits. Na dúvida, requalifique.

### Suítes

| Suíte | O que roda |
|---|---|
| `global` | Oito lotes disjuntos e a prova de que a união é igual ao inventário |
| `postgres` | Testes PostgreSQL especializados, em cluster descartável identificado |
| `moto` | Lote S3 com Moto e a prova P5 entre processos |
| `ef03`, `f07` | O lote correspondente |
| `browser` | R4 com o Chrome do runner |
| `valkey` | Overlay P4: TLS, CA, hostname, certificado expirado, ACLs e smoke |
| `deploy` | C7: artefato OCI único, regressões de interrupção e cenários A, B e C em hosts descartáveis |
| `all` | Todas |

Antes de o workflow chegar a `main`, a label `qualificacao-deploy` no PR
seleciona somente `deploy` (D-F3C-R39). Após autorização de publicação e
acionamento, aplique ou reaplique a label no SHA da revisão incremental e
registre o link, `pr_head`, `tested_commit` e `tested_tree`. Confira o
artefato OCI, os grupos de interrupção e os resultados dos três cenários.
A label `qualificacao-completa` continua selecionando `all` para o SHA
final de C8.

`tools/ci/consolidate.py` reprova teste não alcançado, repetido ou fora do
inventário, e qualquer skip que não seja PostgreSQL especializado ou controle do
Windows. Não há retry. O C01 original continua excluído pela OP-02.

O job `valkey` não cobre pressão de memória, SIGKILL nem perda de AOF. Isso
continua no [runbook P4](bk-024-p4-valkey-celery.md) e nos gates de pré-produção.

## Execução local

```bash
bash tools/ci/venv.sh requirements-dev.lock /tmp/clarus-venv
export PATH=/tmp/clarus-venv/bin:$PATH
python tools/ci/lab.py migrations
python tools/ci/lab.py lot f07 --output /tmp/clarus-lots
python tools/ci/lab.py profile R4 --output /tmp/clarus-r4
python tools/ci/image.py clarus:ci-local
```

As imagens fixadas precisam existir localmente, ou use `--pull`, que também recria
as tags `pgvector/pgvector:pg18` e `redis:7.4.11`. `image.py` exige árvore limpa.
`valkey.sh` recusa Docker rootless, que não lê as chaves privadas geradas no host.
Não altere permissões do host para contornar isso.

## Achados

| ID | Achado | Encaminhamento |
|---|---|---|
| F3A-01 | Os testes usavam `httpx2` e `httpcore2` 2.16.0, e a imagem usa 2.18.1 | Resolvido (D-F3A-02): os locks de teste têm as versões e os hashes do runtime. Só `pydantic` e `pydantic-core` divergem, no lock do Moto, que limita a versão |
| F3A-02 | Os workflows de `be781c7` usam actions escritas para Node 20, que o GitHub retirou dos runners em setembro de 2026. Agora elas rodam em Node 24 | Se a baseline hospedada falhar em um passo de action, a causa provável é essa, não o código. Os workflows atuais passaram em runner hospedado |
| F3A-03 | `workflow_dispatch` exige o arquivo na branch padrão, então não serve antes do merge | Resolvido (D-F3A-01): label `qualificacao-completa` no PR, comprovada na execução hospedada de 21/12/2026 |
| F3A-04 | Em uma execução local da R3, o C16 (reconexão do consumidor) falhou: um documento não foi indexado, a fila ficou vazia e a tarefa nunca começou | **Aberto, residual e não bloqueante (D-F3A-FINAL-04).** Causa não provada. Ver abaixo |

### F3A-04: C16 na R3

O primeiro resultado da R3 nesta complementação é 42 aprovados e 1 reprovado, e não
foi substituído. A mensagem se perdeu entre a publicação e o worker, antes de
qualquer chamada que use `httpx2`.

O Kombu retira a mensagem com `BRPOP` e só depois a registra em `unacked`. O
[runbook P4](bk-024-p4-valkey-celery.md) já prova perda nessa janela sob falta de
memória. Um corte de conexão nela explicaria a falha, mas as repetições não a
reproduziram:

| Ensaio | Resultado |
|---|---|
| C16 isolado com `MONITOR` do Redis | 12 de 12 com `httpx2` 2.16.0 e 12 de 12 com 2.18.1 |
| Sonda mínima com Celery e Redis, sem `httpx2` | 710 cortes de conexão, nenhuma perda |
| R3 completa, para diagnóstico | 47 de 47 com cada versão |

A R3 hospedada em `711679f` passou, 47 de 47. A falha não se manifestou, o que não
prova a causa nem a correção.

Se o C16 falhar na CI, preserve o artefato e registre a ocorrência aqui. Não repita o
job para obter verde.

## Qualificação local

Execução em 21/12/2026, sobre `be781c7` mais este bloco, em clone descartável, com
os dois locks e Python 3.13.18. **Não substitui a execução hospedada.**

| Verificação | Resultado |
|---|---|
| Suíte global, oito lotes | 5.544 selecionados, 5.476 aprovados, 68 skips previstos, 0 falhas |
| PostgreSQL especializado, à parte | 65 de 65 |
| R1, R2, R4 | 436, 209 e 122 aprovados |
| R3 | **42 aprovados, 1 reprovado** (F3A-04) |
| Moto e prova P5 entre processos | 85 aprovados e prova completa |
| Arquivos de teste ligados ao `httpx2` | 940 aprovados. Os 17 skips são de PostgreSQL especializado e rodam no lote `postgres` |
| Migrations | Banco vazio migrado, sem drift |
| Gatilhos | 14 eventos simulados; 12 alterações inseguras reprovadas pelo teste de política |
| Workflows | Esquema JSON do SchemaStore e `bash -n` |
| Grants e imagem | Aprovados na primeira entrega. Não repetidos: nada que usam mudou |
| Valkey TLS/ACL | **Não executado**: Docker local é rootless |

Não executado: `actionlint`. Nesta rodada local, nenhum workflow rodou em runner
hospedado. O resultado hospedado está na próxima seção.

## Qualificação hospedada

Execuções no [PR #23](https://github.com/Mendoncin/clarus/pull/23), conferidas pela
coordenação diretamente no GitHub.

| Referência | Valor |
|---|---|
| `pr_head` | `711679f7dd693ad8573a6f9f5ba3aea33bda4cf4` |
| `tested_commit` | `d6f87ed947db7cb84fcc5f39d6943fabf1b5eec3` |
| `tested_tree` | `e79de67d69498e6605a816bb6b886e333e0b1f4a` |
| `base_merged` | `277d5f25851871bd61e9d2114970577a5dedc8d5` |

A árvore testada é igual à árvore de `711679f`, conferido localmente com
`git rev-parse`. O conteúdo integrado e o do HEAD eram o mesmo.

| Execução | Resultado |
|---|---|
| [Contratos](https://github.com/Mendoncin/clarus/actions/runs/50949866626) | Históricos e `/6` corrente aprovados |
| [Perfis](https://github.com/Mendoncin/clarus/actions/runs/50949866655) | R1 436 de 436, R2 209 de 209, R3 47 de 47 |
| [Merge gates](https://github.com/Mendoncin/clarus/actions/runs/50949866755) | `static`, `migrations`, `image` e `grants` aprovados |
| [Qualificação complementar](https://github.com/Mendoncin/clarus/actions/runs/50952791664) | 13 jobs aprovados, 12 artefatos, primeira tentativa, 16m02s |

A qualificação complementar foi pedida pela label em 21/12/2026, às 23h19 (UTC-3):

| Lote | Aprovados | Skips |
|---|---|---|
| `general-1` | 193 | 0 |
| `general-2` | 1.166 | 9 |
| `general-3` | 943 | 17 |
| `general-4` | 1.076 | 1 |
| `general-5` | 1.767 | 39 |
| `ef03` | 111 | 2 |
| `f07` | 135 | 0 |
| `moto` | 85 | 0 |
| **Total** | **5.476** | **68** |

Zero falhas, zero skips inesperados e zero testes selecionados não alcançados. Os
totais são iguais aos da qualificação local. À parte: PostgreSQL especializado, 65
de 65, e R4, 122 de 122.

No Valkey TLS/ACL, todas as etapas passaram: `services`, `migrate`, `grants`,
`runtime`, `smoke`, `transport`, `defaults`, `cache-concurrency`, `queue-state`,
`expired-start`, `expired-refused`, `recovered-start` e `recovered-transport`. A
qualificação no ambiente produtivo definitivo continua obrigatória
(D-F3A-FINAL-03).

### Limitações da conferência dos artefatos

- A coordenação conferiu os resumos e os digests publicados dos 12 artefatos. O
  download dos arquivos compactados não foi concluído. **Os bytes não foram
  verificados de forma independente.**
- Em 22/12/2026, o repositório tornou-se público intencionalmente por decisão da coordenação. A API pública permite observar status, durações e metadados de artefatos. Logs e download de artefatos exigem autenticação. Os resultados complementares em `711679f` foram informados pela coordenação, sem exame independente dos bytes.
- Pela retenção configurada, imagem e grants expiram a partir de 04/01/2027, e os
  demais a partir de 20/01/2027. Baixe-os antes para preservar as evidências.
- Os minutos cobrados não foram registrados. A estimativa abaixo não foi medida.

## Encerramento do Bloco A

Decisões da coordenação, registradas em 22/12/2026:

| Decisão | Política |
|---|---|
| D-F3A-FINAL-01 | Aceitar a qualificação hospedada do PR #23 no estado testado |
| D-F3A-FINAL-02 | Encerrar a OP-03 histórica por aceitação retroativa documentada, sem eliminar a violação original |
| D-F3A-FINAL-03 | Aceitar o Valkey TLS/ACL hospedado e manter obrigatória a qualificação no ambiente produtivo definitivo |
| D-F3A-FINAL-04 | Manter F3A-04 como finding residual não bloqueante |
| D-F3A-FINAL-05 | Registrar as evidências, encerrar documentalmente o Bloco A e planejar o Bloco B |

O encerramento abrange F3-T01 a F3-T09 e **não autoriza o merge**. A aprovação não
se estende aos próximos commits, inclusive o que registrar este documento:

- os checks obrigatórios precisam passar de novo no último commit do PR
  ([OP-03 corrente](bk-023-operational-pendencies.md#op-03-corrente-pr-do-bk-024));
- a qualificação complementar segue a regra de [requalificação](#quando-requalificar).

## Estimativa de minutos

Estimativa a partir dos tempos locais, com 1 a 1,5 min de preparo por job e
arredondamento por job. O runner hospedado é mais lento. Medir antes de definir
periodicidade.

| Execução | Minutos cobrados |
|---|---|
| Push | 5 a 8 |
| PR, por atualização, além do push | 20 a 29 |
| `global` | 75 a 140 |
| `ef03` | 10 a 18 |
| `f07`, `valkey` | 4 a 7 cada |
| `postgres`, `moto`, `browser` | 3 a 5 cada |
| `all`, também pela label | 90 a 160 |
