# BK-024 Fase 3: encerramento

Consolidação documental de 28/12/2026. Resultado da conferência:
**`APPROVED WITH DOCUMENTED LIMITATIONS`**.

O resultado encerra a preparação técnica da Fase 3. **Não autoriza produção,
provisionamento, início da Fase 4 nem o merge do PR #23**, que dependem de
autorização própria da coordenação. Nada foi provisionado na AWS.

## Referência qualificada

| Identidade | Valor |
|---|---|
| Branch e PR | `feat/bk-024-deploy-infrastructure`, [PR #23](https://github.com/Mendoncin/clarus/pull/23) |
| `pr_head` | `2d1c0db1d62fba441c84d684562be17b23f414f9` |
| `base_merged` | `277d5f25851871bd61e9d2114970577a5dedc8d5` |
| `tested_commit` (integração) | `88c770189809147114ba93a28e3ee3ff06a8e332` |
| `tested_tree` | `4a06c05b402cdd99ac4f624d841bfb0c8d487dc9` |

O commit de integração tem como pais a base e o `pr_head`. Sua árvore é igual à de
`2d1c0db`, conferido com `git rev-parse`.

| Execução em `pull_request`, tentativa 1 | Resultado |
|---|---|
| [Contratos](https://github.com/Mendoncin/clarus/actions/runs/52348479730) | 1 de 1 job |
| [Perfis R1 a R3](https://github.com/Mendoncin/clarus/actions/runs/52348479711) | 3 de 3 |
| [Merge gates](https://github.com/Mendoncin/clarus/actions/runs/52348479708) | 15 de 15, inclusive os sete grupos de `ops-host` |
| [IaC](https://github.com/Mendoncin/clarus/actions/runs/52348479806) | 1 de 1 |
| [Qualificação `all`](https://github.com/Mendoncin/clarus/actions/runs/52352071507), label `qualificacao-completa` | 21 de 21, em 22min49s |

Os 21 jobs são `plan`, nove lotes (`general-1` a `general-5`, `ef03`, `f07`, `moto`,
`postgres`), `consolidate`, `browser`, `valkey`, `deploy-artifact`, quatro grupos de
`deploy-interruptions` e `deploy` A, B e C.

### Validade para o commit que registra este documento

A execução `52352071507` atesta **somente** `2d1c0db`. O commit que registra este
documento não foi testado por ela, embora a label continue no PR.

- A [regra de requalificação](bk-024-f3-ci.md#quando-requalificar) permite manter o
  resultado após um commit só de documentação, se a coordenação registrar o diff
  entre os dois commits. O diff é `git diff --stat 2d1c0db <commit>` e deve listar
  somente arquivos `docs/*.md`.
- Nenhuma fonte protegida pelo `/7` está em `docs/`, e o `.dockerignore` exclui esse
  diretório da imagem. O rótulo de revisão da imagem muda a cada commit, e com ele o
  digest OCI. O artefato `unpublished-deploy-oci` não é uma imagem de release.
- Os checks da [OP-03 corrente](bk-023-operational-pendencies.md#op-03-corrente-pr-do-bk-024)
  não são reaproveitados. Precisam passar no novo commit.
- Qualquer outra mudança, no PR ou na base, exige nova qualificação `all`.

## Blocos e pacotes

| Bloco | Escopo | Aceite | Qualificação hospedada |
|---|---|---|---|
| [A, CI](bk-024-f3-ci.md) | T01 a T09 | Encerrado em 22/12/2026, com limitações (D-F3A-FINAL-01 a 05) | `711679f`; novamente em `2d1c0db` |
| [B, IaC](bk-024-f3-iac.md) | T10 a T12 | Encerrado para fins de desenvolvimento, com limitações (D-F3B-FINAL-01, D-F3C-01) | `5a791b2`; novamente em `2d1c0db` |
| [C, operação e deploy](bk-024-f3-operacao.md) | T13 a T20, pacotes C0 a C8 | Todos os pacotes aceitos com limitações | Ver abaixo; conjunto em `2d1c0db` |

| Pacote | Entrega | Aceite | Primeira qualificação |
|---|---|---|---|
| C0 | Condições de entrada, inventário e gates | Coordenação, 23/12/2026 | `782d68b` |
| C1 | Protocolo de disco, bootstrap do host, IMDS, IaC operacional | Coordenação, 23/12/2026 | `782d68b` |
| C2 | Imagem autocontida e `/7` | D-F3C-C4-FINAL-01 | `5778922` |
| C3 | Compose, Caddy e Valkey | D-F3C-C4-FINAL-01 | `5778922` |
| C4 | Segredos, banco, systemd e recuperação | D-F3C-C4-FINAL-01 | `5778922` |
| C5 | Cópia, restauração, rotinas, RV3-01 | D-F3C-R14, R31 | `fe2580a` |
| C6 | Release, manifesto e operador | D-F3C-R27, R31 | `fe2580a` |
| C7 | Handoff, ensaio N-1 → N, workflow desarmado | D-F3C-R40 | `3213c40`, [9 de 9 jobs](https://github.com/Mendoncin/clarus/actions/runs/52200067577) |
| C8 | Seis remediações, congelamento e consolidação | D-F3C-R47 | `2d1c0db`, 21 de 21 jobs |

## Tasks e entregas

A numeração de T10 a T20 vem da pré-análise da Fase 3, mantida fora do repositório.

| Task | Conteúdo | Entrega | Situação |
|---|---|---|---|
| F3-T01, T02 | Rótulos, actions e dependências fixadas | `dd568d4` | Concluídas |
| F3-T03 a T05 | Gates estáticos, migrations, grants (P1-F03) e imagem | `e91d276` | Concluídas |
| F3-T06 a T08 | Execução hospedada, PR #22 e reescrita da OP-03 | `711679f`, `3df8c15` | Concluídas. PR #22 por aceitação retroativa |
| F3-T09 | Suítes complementares sob pedido | `e91d276` | Concluída. F3A-04 residual |
| F3-T10 | Módulos e ambientes da IaC (P2-N02) | `e77fe0e`, `2edb2e5` | Concluída, sem provisionamento |
| F3-T11, T12 | Testes simulados, políticas e `iac.yml` | `9113d59`, `695f08f` | Concluídas, com exceções vigentes |
| F3-T13 | Stack, ingress, timers e host | C1, C3, C4, C5 | Concluída. Timers entregues desativados |
| F3-T14 | Identidade do artefato por digest | C2, C6 | Concluída. Registry na Fase 4 |
| F3-T15 | Reprodutibilidade (P2-N01) | C2 | Concluída no escopo limitado. RC2-07 aberto |
| F3-T16 | Labels e reconciliador na imagem | C2, `/7` | Concluída |
| F3-T17 | Operador de deploy | C6, C7, C8 | Concluída |
| F3-T18 | Ensaio N-1 → N | C7, cenários A, B e C | Concluída |
| F3-T19 | Workflow de produção desarmado | C7 (D-F3C-R33) | Concluída. Sempre recusa. RV8-05 na Fase 4 |
| F3-T20 | Runbooks, revisão independente e gates da Fase 4 | C8 e este documento | Concluída, exceto custos, que não foram medidos e seguem para a Fase 4 |

## Gates

Os gates do Bloco B (A7, B1 a B9) estão na [IaC](bk-024-f3-iac.md#gates). A coluna
hospedada indica os jobs aprovados em `2d1c0db` que exercitam o gate.

| Gate | Critério | Jobs hospedados | Falta provar no ambiente real |
|---|---|---|---|
| G1 | Disco com dados ou não reconhecido nunca é formatado nem montado | `validate` | EBS e NVMe |
| G2 | Dados e UUID preservados em ciclos e interrupções | `validate` | Reboot e troca da EC2 |
| G3 | Conteúdo do boot fixado, com mutações detectadas | `validate` | Cloud-init |
| G4 | Escolhas ratificadas parametrizadas, IaC completa | `validate` | Plano real (RV-05, RV2-04) |
| G5 | Contratos íntegros; `/7` difere em dois arquivos | `source-contracts` | Não se aplica |
| G6 | Imagem correta e builds comparados | `image`, `repro-a`, `repro-b`, `repro-compare` | Registry e promoção |
| G7 | Só o Caddy exposto; IMDS negado a quem não precisa | `ops`, `ops-host (entries)` | IMDS em EC2 |
| G8 | Cabeçalhos, limites, Chat e Widget pelo ingress | `ops` | DNS, ACME e ingress público |
| G9 | Banco com administrador limitado e TLS `verify-full` | `ops`, `grants` | RDS |
| G10 | Boot, parada e reinício do daemon na ordem prevista | `ops`, `ops-host` | Boot em EC2 e tempos |
| G11 | Banco e documentos restaurados de forma coerente | `ops` | S3, snapshot e PITR |
| G12 | Cenários A, B e C, com dados e fila preservados | `deploy` A, B e C | Deploy no destino real |
| G13 | Falha antes de `deploying` não migra; depois, não reverte sozinha | `ops-host (operator)`, `deploy-interruptions` | Operação no destino real |
| G14 | Workflow de produção recusa e não tem credencial | `static` | Environment `production` (RV8-05) |
| G15 | Nenhum segredo em repositório, log, artefato ou bundle | `static`, `validate`, `ops` | SSM, KMS, CloudWatch e R-08 |
| G16 | Nenhum recurso cloud, imagem publicada ou mudança na demo | Sem job. Declarado pelos executores | Não se aplica |

Todos os gates estão atendidos no escopo local e hospedado. G15 não abrange os bytes
dos artefatos hospedados, que não foram examinados.

## Contratos

`--historical-only` e `--current bk024` passaram em `2d1c0db`, localmente e no job
`source-contracts`.

| Contrato | SHA-256 do inventário | Estado |
|---|---|---|
| `/1` | `6d0ba7c863da98121a27119b9c43157d6d5ab1d2a319e10693dcc307f11e1ec9` | Congelado |
| `/2` | `8353d7a1cda4c0a55a8885495de30edcd6f6be6d2747919d4f057f6ce52f1e97` | Congelado |
| `/3` | `f1c9ab0da081468963bdaee466a429cf36d9f2239da6298899528c985950314d` | Congelado |
| `/4` | `d690da024c8ec91bf37f0a566014379db3734c141ead4b67a45c79b189d8e2a5` | Congelado |
| `/5` | `e0fa69996b4d41bc2dfd1d16531acd06928b8bfac62775a8b9de8cafe372d06a` | Congelado |
| `/6` | `c9e37d5ac4696f5153dac7ea0a6501ed4158a7480c4c69f9d83af75fc37252e6` | Congelado em `4f5a9e7` |
| `/7` | `565adb78a2d5da8eabacecae8d47373c210b3f468a9306101fff33b1f2744eab` | Congelado em `0bffa13`; corrente |

As baselines precisam continuar ancestrais de `main`. O PR só pode ser integrado por
**merge commit**.

## Classes de evidência

| Classe | O que abrange |
|---|---|
| Reproduzida | Revisão independente de C8: `c5c6.py`, restauração, política da CI, `rds-lab.sh`, `recover-api`, `entries` e reparo de grants. Neste encerramento, só os verificadores de contrato |
| Herdada | Os 392 testes direcionados, A, B e C, os demais grupos de host e o reboot real, sem repetição pelo revisor de C8. O reboot não tem job hospedado e vale pela evidência local de C7 |
| Observada na CI hospedada | Status, passos, duração, SHAs e metadados dos artefatos, pela API pública |
| Simulada | EBS, SSM, S3, RDS, snapshots, IMDS, CloudWatch e provider de IA. Não prova o comportamento na AWS |

Logs e artefatos hospedados exigem autenticação: o download respondeu HTTP 401.
**Os bytes dos artefatos não foram examinados nem auditados.** Os digests abaixo são
os publicados pelo GitHub.

## Artefatos hospedados

Qualificação `52352071507`:

| Artefato | ID | Bytes | SHA-256 publicado | Expira em |
|---|---|---|---|---|
| `bk023-r4` | 18073228119 | 33706 | `0f5daf4680b7ed9f0b0c32363437b5642f2d27d4d31cfd020044878ec869ba65` | 27/01/2027 |
| `deploy-A` | 18074622551 | 200755 | `8d6ae8a1439874312f5f33b50dc5ca2f1ada5d8c694f84743de7341ec74e3777` | 27/01/2027 |
| `deploy-B` | 18074064078 | 205414 | `b280f42e6e5040bf952df1dcaeb944f03e7b1de5dfcfe8a28d3c8496b017eda1` | 27/01/2027 |
| `deploy-C` | 18075011940 | 132999 | `1ab31d017b1a18eac688b57c8515151abb3c1739316dcb186c5b459f7c6cdc07` | 27/01/2027 |
| `deploy-interruptions-guard-ingress` | 18075385176 | 593 | `e6d74d6ec712d661ed57b3a73a8571c7414d0381da41f574e0ef127615930288` | 27/01/2027 |
| `deploy-interruptions-interruptions` | 18075481034 | 1121 | `6437dca26f8117684e22dc6b2eef720b704c80daf1c2f73553136caed6cbf6e5` | 27/01/2027 |
| `deploy-interruptions-recover-api` | 18074850995 | 1256 | `17309395f7536c6dc88a7ca960899ba16e55ed44cb3cb611188d369fbdf49faa` | 27/01/2027 |
| `deploy-interruptions-recover-docker` | 18073024927 | 726 | `ad594244f3efcb46f60837a524342301201bd163f4ba3e7aeaa791c7a8f7d7d5` | 27/01/2027 |
| `lot-ef03` | 18072199373 | 6545 | `4e6d701ab523d2e28ec0d0f6379a9b57349780fb9e2919caf14973875d839c90` | 27/01/2027 |
| `lot-f07` | 18073897614 | 8419 | `83dca4288e74c11218d93f6f487b8cc1e56d38228027b17f1da1918c40c595f5` | 27/01/2027 |
| `lot-general-1` | 18074017859 | 9829 | `89a59e7a1ebb228bcdb3505fed3ca21f83c277582559b85eae281a6582e7978f` | 27/01/2027 |
| `lot-general-2` | 18073293208 | 39829 | `424b4a331eb166ce581ec72971120d3cba784fe97ced2057619a17971df88220` | 27/01/2027 |
| `lot-general-3` | 18074961594 | 57655 | `aae1860061a14988f07aff088699dda0f5bb96cf0cd432eec106d5604c93ca00` | 27/01/2027 |
| `lot-general-4` | 18075295359 | 70954 | `d85249e9095af2c91c364f7360ca9d65160f5ef9f34adeb6c2d27c3363daa9b0` | 27/01/2027 |
| `lot-general-5` | 18074097882 | 56553 | `cca3e5d5b246da965344553106070e51ff471a67234de63b437c78d1f73aaaab` | 27/01/2027 |
| `lot-moto` | 18072444274 | 5756 | `f9ed1ac5d421fd94117a024821d65072f25e66d766137c5a5f23f6d44e4a7f94` | 27/01/2027 |
| `lot-postgres` | 18073522106 | 4355 | `c448c71220850f6c9ba1a1a7ed44d1d2b63f58e836cd2221a1c41a051f0752ac` | 27/01/2027 |
| `tested-reference` | 18074056838 | 406 | `a361405b8f3fec31a73408284f6a487d4b522e46c482e87ed7f5a710a0b22402` | 27/01/2027 |
| `unpublished-deploy-oci` | 18075250036 | 100760723 | `4230422fb310d75b79a3cb90ea9108aab740cbb10a00691d1b05d6f922b74751` | 11/01/2027 |
| `valkey-tls-acl` | 18074945918 | 13143 | `d36a4bd6da102af363629904e89dbe4a534ebac8574a5d6bcc6ac7b4bf968ef2` | 27/01/2027 |

Checks obrigatórios em `2d1c0db`:

| Artefato | ID | Bytes | SHA-256 publicado | Expira em |
|---|---|---|---|---|
| `bk023-r1` | 18072631377 | 85400 | `27b7c8c888b800e672ea95ab70ec1a4bcad65051af7fd5990188465ef7a1b3e3` | 27/01/2027 |
| `bk023-r2` | 18072506711 | 60305 | `8b94d4d809eabd8dff75a4166bc56aa10ec882f8cc1dcc6036bb1677255d99da` | 27/01/2027 |
| `bk023-r3` | 18070829639 | 37577 | `f356aaebaf0e405c2dec901bb8a36a5358a840090a483927bbe24810e3ae586e` | 27/01/2027 |
| `grants-log` | 18070874265 | 4387 | `754e8c4e1d6a29bfd9e28f50a08ba4a2452d0b68fc66ebad328a74a98d963315` | 11/01/2027 |
| `iac-validation` | 18071929227 | 279776 | `a778d75a8dca06117d574962d8fb440c6cb27237f1a5beb4ef275c1af9cb1f2f` | 27/01/2027 |
| `image-contents` | 18072003574 | 13915 | `afdbb554e413a1dc6f6d30ee5695437cc1af5c2ea4f86c779f1172e67f6f81f8` | 11/01/2027 |

Os arquivos só existem no GitHub. Para preservá-los, é preciso baixá-los com acesso
autorizado antes da expiração e conferir os digests. As respostas da API estão fora
do repositório, em `clarus-c8-evidence/encerramento`.

## Pendências transferidas

Nenhum item desta seção está resolvido. O detalhe de cada um está nos documentos dos
blocos.

| Condição | Itens |
|---|---|
| Antes de ativar o timer de backup | F-01, F-02 e a parte de retenção de F-04; medir o tempo de cópia |
| Antes do uso real de `recover-handoff` e `repair-handoff-grants` | Partes de owner e reparo de F-04 |
| Antes de adotar `extends` ou `include` no Compose | Parte correspondente de F-04 |
| Antes do primeiro `apply` | RV-05 e RV2-04: validar o plano da configuração autorizada e aplicar exatamente esse plano; escopo, conta e identidade aprovados |
| Antes do RDS real | RC2-06 |
| Ao habilitar SMTP | RV2-06, provedor e destino autorizados. Até lá, convites por e-mail não funcionam |
| Antes de dados institucionais reais | Reavaliar SSE-KMS (`EX-PROD-SSE-S3`, `EX-STG-SSE-S3`) |
| Antes da produção | R-08, Flow Logs, P2-F01, Valkey TLS/ACL no ambiente definitivo e as pendências de pré-produção do [P7](bk-024-p7.md) |
| Decisão e qualificação na Fase 4 | RC2-05 e RV8-05 |
| **Aberto**, sem data | **RC2-07**: pin do BuildKit e atribuição da divergência OCI a arquivos |
| Residuais não bloqueantes | F3A-04, RV2-02, RV2-03, R-11, RV9-03, RL-02 a RL-05 |
| Pendências do BK-023 | OP-01, OP-02 e OP-04 abertas |

As [limitações operacionais aceitas](bk-024-f3-operacao.md#limitações-operacionais-aceitas)
continuam em vigor.

## Fase 4

**Adiada até autorização específica da coordenação, associada à perspectiva de adoção
comercial.** Ficam para ela todas as qualificações em AWS real: EBS, EC2, reboot e
troca da VM, IMDS, IAM, SSM, KMS, SNS, DLM, RDS, PITR, S3 e CloudWatch; DNS, ACME,
registry, filtragem por domínio e apt por HTTPS no primeiro boot; capacidade em 4 GiB,
latência do AOF, tempos de parada e recuperação, e custos.

Condições para abri-la:

1. autorização expressa, com escopo, orçamento e responsável;
2. PR #23 integrado por merge commit e contratos verdes em `main`;
3. conta, região, identidade de execução e configuração por ambiente aprovadas;
4. processo de validação do plano definido antes do primeiro `apply`;
5. exceções do scanner reavaliadas para a configuração autorizada;
6. critérios de aceite, custos, reversão e descarte definidos para cada ensaio.

Abrir a Fase 4 não autoriza produção.

## Antes do merge do PR #23

- [x] Blocos A, B e C e pacotes C0 a C8 aceitos com limitações.
- [x] `/1` a `/7` congelados e verificados.
- [x] OP-03 corrente e qualificação `all` aprovadas em `2d1c0db`.
- [ ] Checks da OP-03 aprovados no último commit do PR.
- [ ] Coordenação registra o diff documental desde `2d1c0db`, ou requalifica.
- [ ] Base ainda em `277d5f2` e PR sem conflitos.
- [ ] Coordenação autoriza o merge, exclusivamente por merge commit.
