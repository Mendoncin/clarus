# BK-024 Fase 3, Bloco B: infraestrutura como código

Estado em 22/12/2026: **encerrado para fins de desenvolvimento**, com limitações documentadas (D-F3B-FINAL-01 e D-F3C-01). A infraestrutura não está qualificada nem autorizada para produção. Nada foi provisionado. Uso e módulos: [infra/README.md](../infra/README.md).

Em 28/12/2026, o gate `validate` passou em `2d1c0db`. As pendências e exceções abaixo
continuam em vigor. Ver o [encerramento da Fase 3](bk-024-f3-encerramento.md).

## Histórico

1. A implementação de T10 a T12 terminou como `PARTIAL`. O Trivy reprovou o
   critério A7 com oito achados HIGH ou CRITICAL: seis AWS-0104 e dois AWS-0132.
2. A revisão independente reproduziu a reprovação e **reteve o aceite**. Ela provou
   que defeitos de rede, IMDS, snapshots e KMS passavam nos testes e que um
   comentário inline silenciava o scanner.
3. A coordenação aprovou as decisões D-F3B-R01 a R06, implementadas na primeira
   remediação.
4. A reverificação independente considerou a infraestrutura correta, mas **reteve o
   aceite** porque os controles aprovavam defeitos graves: recursos em módulos com
   `count` ou `for_each` e tipos não previstos (RV-01), e um statement aberto na
   trust policy do role de cópia (RV-02).
5. A coordenação aprovou D-F3B-R07 a R11, implementadas na segunda remediação. A
   infraestrutura declarada não mudou.
6. A reverificação final confirmou a correção de RV-01 e RV-02, com o veredito
   `APPROVED WITH DOCUMENTED LIMITATIONS` e seis findings novos não bloqueantes.
7. A coordenação aceitou o veredito e aprovou D-F3B-FINAL-01 a 05.

## Decisões da implementação

Resumo conforme o relatório de implementação.

| Decisão | Conteúdo |
|---|---|
| D-F3B-01 | Bucket de documentos sem versionamento nem expiração; recuperação em bucket e identidade separados |
| D-F3B-02 | RDS mantém `clarus_local`, `clarus_admin`, `clarus_owner` e `clarus_app` |
| D-F3B-03 | Um role para a VM, IMDSv2 com hop limit 2 e filtro para contêineres não autorizados |
| D-F3B-04 | TFLint e Trivy fixados por versão e SHA-256 |
| D-F3B-05 | `db.t4g.small`, parametrizável |
| D-F3B-06 | Cópias de documentos retidas por 30 dias, provisoriamente |
| D-F3B-07 | Contas AWS separadas preferidas; `allowed_account_ids` obrigatório |
| D-F3B-08 | pgvector 0.8.6 como referência; P2-F01 continua aberto |

## Decisões da remediação

| Decisão | Conteúdo | Aplicação |
|---|---|---|
| D-F3B-R01 | Remover a saída TCP 80 | Regra removida. O cloud-init usa só repositórios Ubuntu em HTTPS. A entrada 80 do Caddy continua |
| D-F3B-R02 | Exceção para a saída TCP 443 | Regra própria, só TCP 443. Exceção por ambiente |
| D-F3B-R03 | SMTP desabilitado por padrão | `smtp_egress = null` nas duas raízes: nenhuma regra existe |
| D-F3B-R04 | Manter SSE-S3 | Exceção por ambiente, só para os dois buckets. RDS, EBS e SNS não são abrangidos |
| D-F3B-R05 | Corrigir R-02, R-03, R-04 e R-06 | Ver [Controles](#controles) |
| D-F3B-R06 | Novo critério A7 | Ver abaixo |
| D-F3B-R07 | Revisar a estrutura do inventário e da validação do plano | Ver [Inventário aprovado](#inventário-aprovado) |
| D-F3B-R08 | Conferir as políticas de identidade por inteiro | Trust e permissões dos três roles, buckets e KMS, em todos os statements |
| D-F3B-R09 | Manter R-08 na Fase 4, com critérios | Ver [Critérios de R-08](#critérios-de-r-08) |
| D-F3B-R10 | Validar o plano da configuração autorizada antes do primeiro `apply` | Ver [Configuração efetiva](#configuração-efetiva-antes-do-apply) |
| D-F3B-R11 | Nenhum commit ou publicação antes de nova reverificação e autorização | Cumprida: reverificação aceita e publicação autorizada por D-F3B-FINAL-01, 04 e 05 |

**A7, texto vigente:** nenhum achado HIGH ou CRITICAL permanece sem tratamento ou
exceção específica aprovada pela coordenação, com justificativa, escopo, risco
residual e condição de reavaliação. O critério anterior era "scanner sem achados
altos". **Uma exceção não resolve o risco: ela registra que ele foi aceito.**

## Decisões finais

Decisões da coordenação, registradas em 22/12/2026:

| Decisão | Conteúdo |
|---|---|
| D-F3B-FINAL-01 | Aceitar o veredito `APPROVED WITH DOCUMENTED LIMITATIONS`. B9 atendido para fins de desenvolvimento. B6 pendente até a observação da execução hospedada |
| D-F3B-FINAL-02 | Transferir RV2-01 ao Bloco C, como [tarefa obrigatória](#tarefa-obrigatória-do-bloco-c-rv2-01) |
| D-F3B-FINAL-03 | Encaminhar os [findings residuais](#findings-residuais), sem declará-los resolvidos, e preservar as pendências e os gates anteriores |
| D-F3B-FINAL-04 | Atualizar a documentação e criar os quatro commits locais planejados |
| D-F3B-FINAL-05 | Publicar na branch existente e qualificar o conteúdo no PR #23, sem merge |

**Independência da revisão.** A coordenação a aceitou. Permanece a limitação: não foi
possível comprovar externamente que as ferramentas usadas na implementação e na
revisão são distintas.

## Qualificação local final

Resultados da reverificação final, sobre `711679f` mais a árvore de trabalho
auditada (67 arquivos):

| Verificação | Resultado |
|---|---|
| Comparação independente dos recursos | 63 por raiz, sem divergências contra o plano e contra o inventário |
| Alterações sistemáticas do plano | 4.838 casos examinados; nenhuma diferença semântica em membro declarado foi aceita |
| Mutações | 86 de 86 detectadas |
| Política da CI | 118 testes aprovados |
| `tofu test` | 17 de 17 em cada raiz |
| Configurações incompatíveis, pelo gate completo | 24 de 24 recusadas |
| Trivy | Quatro achados brutos, todos abrangidos por exceções autorizadas |
| `iac.sh` | 15 de 15 etapas, em 2min15s, com 16 CPUs |

- A comparação independente foi uma segunda leitura contra as decisões, feita por
  quem já conhecia o código. Não foi uma derivação às cegas.
- Em sondas à parte, 9 de 46 configurações válidas e incompatíveis **foram
  aceitas**. Os findings RV2 as explicam.
- O limite hospedado de 45 minutos foi observado na execução descrita abaixo. A duração local pertence à reverificação anterior.

## Qualificação hospedada

Execução [51186623189](https://github.com/Mendoncin/clarus/actions/runs/51186623189), evento `pull_request`, SHA `5a791b25abfd97dbceddddbe337a1fd3d181b9c9`, primeira tentativa. `validate` aprovado em 3min32s, contra o limite de 45 minutos. Em `push`, 4min53s.

| Observado pela API pública | Não examinado |
|---|---|
| Conclusão, duração, etapas e SHA | Log do job (HTTP 403 sem autenticação) |
| Nome, tamanho, digest e validade do artefato `iac-validation` | Conteúdo do artefato (HTTP 401) |

O sucesso implica que `iac.sh` terminou com exit 0. As contagens internas (86 mutações, 17 testes por raiz, 15 etapas), a memória e o uso do caminho `sudo` no ensaio IMDS **não foram conferidos** na execução hospedada. O artefato expira em 21/01/2027.

## Escolhas ratificadas

| Escolha | Ratificação | Valor implementado em `5a791b2` | Situação |
|---|---|---|---|
| KMS para SNS | Provisória, custo na estimativa final | Chave própria por ambiente, rotação ativa, exclusão em 30 dias | Conforme |
| Horário do DLM | Compatível com a janela operacional | Diário, 03:00 UTC (00:00 em Brasília) | Ajuste por D-F3C-03 no Bloco C |
| Retenção em staging | Parametrizável e compatível com ambientes efêmeros | 7 dias, fixos em `stack/main.tf` | Ajuste no Bloco C |
| Limiares dos alarmes | Iniciais, sujeitos a carga | Ver abaixo | Conforme |
| Monitoramento detalhado | Configurável, ativação na Fase 4 | Ligado, fixo em `host/main.tf` | Ajuste no Bloco C |
| Multipart incompleto | Abortar após sete dias | 7 dias nos dois buckets | Conforme |

**Valores não apresentados individualmente à coordenação no Bloco B**, registrados como implementados e sem ratificação individual naquele marco: rotação e prazo de exclusão da chave KMS, hora exata do DLM, retenção de 30 dias do DLM em produção, status da VM ≥ 1, crédito de CPU < 10, espaço livre no RDS < 5 GiB, CPU do RDS > 80%, conexões > 80, dois períodos de 300 s, ausência de dados tratada como `missing`.

## Gates

| Gate | Critério | Situação |
|---|---|---|
| B1 | `fmt`, `validate`, `test` e `tflint` nas duas raízes, sem credenciais | Atendido localmente |
| B2 | Asserções da pré-análise | Atendido localmente, com a limitação RV2-01 |
| B3 | Mutações reprovadas e controle aprovado | Atendido localmente, 86 de 86. Ver RV2-02 |
| B4 | Versões, hashes e lockfiles | Atendido localmente |
| B5 | Nenhum segredo, state, conta real ou e-mail | Atendido localmente |
| B6 | Política da CI aprovada e `iac / validate` verde em runner hospedado | Atendido em `5a791b2` (D-F3C-01) |
| B7 | Contratos `/1` a `/6` íntegros | Atendido |
| B8 | Diff restrito ao escopo e nenhum recurso cloud | Atendido quanto ao diff. A ausência de operação cloud é declarada pelos executores |
| B9 | Revisão independente | Atendido para fins de desenvolvimento (D-F3B-FINAL-01) |
| A7 | [Texto vigente](#decisões-da-remediação) | Atendido localmente, com as quatro [exceções](#exceções-vigentes) |

## Rede

| Regra | Antes | Agora |
|---|---|---|
| Entrada 80 e 443 na VM | Pública | Sem mudança |
| Entrada 5432 no RDS | Só da VM | Sem mudança |
| Saída 5432 | Só para o RDS | Sem mudança |
| Saída 443 | Qualquer destino | Qualquer destino, por exceção |
| Saída 80 | Qualquer destino | **Removida** |
| Saída 587 | Qualquer destino | **Removida**; opcional e restrita |

**Para habilitar SMTP:** avaliar o destino do provedor, obter autorização
específica e qualificar os fluxos de e-mail. `smtp_egress` só aceita as portas 465
ou 587 e faixas IPv4 /16 ou mais estreitas. **Esses limites são técnicos e não
autorizam nenhum destino.** O /16 vale por faixa, não no total, e também aceita
faixas privadas. O inventário efetivo recusa a regra até ser atualizado junto
com a decisão. Enquanto isso, **convites por e-mail não funcionam** nessa
infraestrutura.

## Exceções vigentes

O registro completo está em
[infra/scanner-exceptions.json](../infra/scanner-exceptions.json).

| Exceções | Regra | Escopo | Risco residual | Reavaliar |
|---|---|---|---|---|
| `EX-PROD-HTTPS-EGRESS`, `EX-STG-HTTPS-EGRESS` | AWS-0104 | Saída TCP 443 da VM | Exfiltração por HTTPS para qualquer destino, sem registro de rede | Flow Logs antes da produção; filtro por domínio na Fase 4 |
| `EX-PROD-SSE-S3`, `EX-STG-SSE-S3` | AWS-0132 | Os dois buckets de cada ambiente | Sem chave própria: sem controle, auditoria ou revogação separados | Antes dos primeiros dados institucionais reais |

Cada exceção vale para uma regra, um recurso e um ambiente, com a configuração
aprovada. O gate falha se o achado sumir, se repetir, mudar de recurso ou se a
configuração mudar. Incluir uma exceção exige decisão da coordenação, o registro e
a atualização de `test_ci_policy.py`.

## Controles

| Finding | Controle |
|---|---|
| R-02, rede; RV-01 | Asserções completas por regra e comparação do plano inteiro com o [inventário aprovado](#inventário-aprovado) |
| R-03, scanner | `iac-scan.py` preserva o relatório bruto e gera `consolidated.json`. `iac-policy.py` recusa supressões inline, arquivos de configuração do scanner e formatos que o esconderiam |
| R-04, IMDS | `iac-imds.py` executa o filtro real em namespaces de rede descartáveis e testa conexões. O HCL confere a ligação com o Docker |
| R-06, snapshots e KMS; RV-02 | Trust e permissões de todos os roles, políticas dos buckets e da chave conferidas por inteiro, nos testes e no inventário |
| RV-03, buckets e RDS | Políticas de bucket só podem negar. Rotas e grupo do RDS conferidos pelo inventário |
| RV-04, `provisioner` | `iac-policy.py` o recusa, junto com `dynamic`, `ignore_changes`, `import`, `moved` e `removed`, que o plano simulado não mostra por completo |
| R-05, recuperação | Expiração ativa e ausência de versionamento conferidas |
| R-07, AMI | Imagem restrita ao proprietário Canonical |

## Inventário aprovado

[tools/ci/iac_inventory.py](../tools/ci/iac_inventory.py) lista os 63 recursos de
cada ambiente, com endereço completo e atributos. Ele foi escrito a partir da
arquitetura e das decisões. **Nenhuma ferramenta o gera ou atualiza.** Uma
divergência é um defeito ou uma mudança que exige revisão e aprovação.

`iac-effective.py` planeja a raiz inteira, com os valores padrão, e compara:

| Aspecto | Regra |
|---|---|
| Recursos | Todos os recursos geridos, de qualquer tipo ou módulo, com índices. Ausente, inesperado ou duplicado reprova |
| Blocos sem instância | Só os previstos: SMTP e os recursos do outro ambiente |
| Atributos | Todos os que a configuração declara. Um atributo novo ou removido reprova. `description` é ignorado |
| Vínculos | Cada recurso referenciado recebe um identificador simulado único, que revela a ligação real |
| Políticas | Por significado. Ordem, `Sid` e valor único dentro ou fora de lista não importam. Qualquer outra diferença reprova |
| Provider e fontes de dados | Só os aprovados, com `allowed_account_ids` |
| Estrutura desconhecida | Valor não resolvido, ação, modo ou campo não previsto reprova com código próprio |

Os valores têm três origens:
- **fixos**, definidos pela arquitetura;
- **parametrizáveis**, marcados com `param` e conferidos no valor de referência;
- **definidos pelo provider**, conferidos como vínculo. Os que ninguém declara não
  são comparados.

No Bloco B, o cloud-init foi conferido por `HOST_BOOTSTRAP` e `HOST_PACKAGES`: chaves, arquivos,
permissões, comandos e pacotes. O texto do script de montagem e da unidade systemd vinha dos próprios arquivos e dependia de revisão (RV2-01). Em C1, o inventário passa a fixar a identidade dos arquivos do protocolo de disco. O filtro IMDS tem ensaio próprio.

## Configuração efetiva antes do apply

O gate qualifica as **configurações de referência** de staging e produção. Isso não
autoriza outras combinações de variáveis: um `tfvars` usado no `apply` não passa por
ele. Antes do primeiro `apply` real de cada ambiente, é obrigatório:

1. identificar a configuração autorizada: SHA, ambiente, conta e variáveis;
2. gerar e validar o plano correspondente a ela;
3. compará-lo com a arquitetura e os controles aprovados;
4. avaliar se as exceções vigentes se aplicam e se bastam;
5. recusar qualquer divergência não autorizada;
6. preservar as evidências antes do `apply`, sem expor valores sensíveis.

O `apply` deve usar exatamente o plano validado. Esse processo ainda **não existe**:
será definido e autorizado na Fase 4. O `iac-effective.py` atual só lê planos
simulados.

## Critérios de R-08

R-08 trata da leitura do Parameter Store pela VM. `GetParametersByPath` pode exigir
permissão no próprio caminho `/runtime`, além de `/runtime/*`. Nada foi ampliado por
suposição. O finding só fecha, obrigatoriamente antes da produção, com:

1. acesso apenas aos parâmetros necessários a cada componente;
2. recusa comprovada aos parâmetros de outros ambientes;
3. compatibilidade com o provisionamento e a inicialização efetivos;
4. nenhum segredo exposto em state, logs ou evidências;
5. permissões qualificadas no ambiente real, com o role da VM;
6. resultados registrados e autorização explícita da coordenação.

## Findings encerrados

| Origem | Encerrados |
|---|---|
| Revisão independente | R-01, por decisão do critério A7 e exceções; R-02 a R-07 e R-09, corrigidos; R-10, informativo, sem ação |
| Reverificação | RV-01 a RV-04 e RV-06, corrigidos; RV-07, corrigido nos casos conhecidos |

R-08, R-11 e RV-05 continuam abaixo.

## Findings residuais

Situação histórica no encerramento do Bloco B. O encaminhamento dos RV2 é o da
D-F3B-FINAL-03, com a reclassificação de RV2-01 por D-F3C-01. RV2-01 e RV2-05 foram corrigidos em C1 e aceitos localmente. Ver [Aceite local de C0 e C1](#bloco-c-aceite-local-de-c0-e-c1).

| ID | Finding | Encaminhamento |
|---|---|---|
| RV2-01 | Defeito demonstrado na pré-análise: a ausência de assinatura era interpretada como disco vazio. O boot formataria ext4 com superbloco primário danificado ou dados sem assinatura, e montaria ext4 de outra instalação. A cobertura do script e da unidade também era insuficiente | **Correção obrigatória no Bloco C** (D-F3C-01) |
| RV2-02 | Uma mutação sintaticamente inválida pode ser contada como detecção. As 86 atuais são válidas | Aperfeiçoamento futuro dos testes |
| RV2-03 | Uma tag padrão extra no provider e outputs novos passam. Uma segunda conta permitida só é barrada pela política da CI | Limitação documentada aceita |
| RV2-04 | O gate não impede que um valor fixo vire variável, se o valor de referência for mantido | Validação do plano efetivo antes da implantação (D-F3B-R10) |
| RV2-05 | `ignore_changes` escrito com um comentário antes do `=` escapa da busca textual | **Correção obrigatória antes do primeiro provisionamento** |
| RV2-06 | Os testes da regra SMTP desabilitada não conferem o grupo de segurança | Correção na qualificação de SMTP |

Anteriores:

| ID | Situação |
|---|---|
| R-08 | Aberto, não comprovado. Fecha na Fase 4, pelos [critérios](#critérios-de-r-08) |
| RV-05 | Aberto. Tratado como condição do primeiro `apply` por D-F3B-R10 |
| R-11 | Aceitável. No download direto, o `init` avisa que o lock não traz hashes de outras plataformas. Só linux_amd64 é usado |
| P2-F01, F3A-04 | Abertos, com critérios próprios |

O gate avalia HIGH e CRITICAL. A ausência de VPC Flow Logs é MEDIUM no Trivy e por
isso não o bloqueia, mas é requisito anterior à produção por D-F3B-R02.

## Tarefa obrigatória do Bloco C: RV2-01

O escopo inclui, no mínimo:

1. validar o script de montagem e a unidade systemd;
2. preservar os dados em inicializações sucessivas;
3. identificar e tratar com segurança volumes existentes;
4. testar reinicialização e idempotência;
5. diagnosticar e recusar estados incompatíveis.

A qualificação real em EC2 continua na Fase 4.

## Limites dos testes

- O provider simulado não prova que a AWS aceita a configuração.
- O ensaio do IMDS usa `iptables` real, mas não usa Docker nem EC2.
- O cloud-init não foi executado. A disponibilidade dos pacotes por HTTPS na VM é
  prova da Fase 4.
- Em runners que restringem namespaces sem privilégio, o ensaio do IMDS usa `sudo`
  para criar namespaces isolados. Esse caminho ainda não foi observado.

## Pendências

- **Bloco C:** RV2-01 corrigido em C1, com aceite local. A entrega C5 corrige RV3-01 antes da restauração local. A qualificação do novo conteúdo hospedado continua exigível a cada commit.
- **Antes do primeiro `apply`:** validar o plano da configuração autorizada (RV-05 e
  RV2-04). RV2-05 foi antecipado e corrigido em C1, com aceite local.
- **Ao habilitar SMTP:** corrigir RV2-06.
- **Antes da produção:** fechar R-08; decidir e qualificar Flow Logs; reavaliar SSE-KMS antes de
  dados reais; escolher e autorizar o provedor SMTP.
- **Fase 4:** R-08; montagem, reboot e recuperação do volume em EC2, com o tempo medido em volume real; filtragem por domínio; primeiro boot com apt em HTTPS; IMDS com Docker,
  reboot e restart; IAM, DLM, KMS com SNS, RDS e S3 reais; restauração; custos.

## Bloco C: aceite local de C0 e C1

Decisões da coordenação em 23/12/2026, depois da revisão e da reverificação
independentes:

1. C0 e C1 aceitos localmente, com o veredito `APPROVED WITH DOCUMENTED LIMITATIONS`.
2. RV3-01 documentado. A correção é **obrigatória antes do ensaio de restauração de C5**.
3. Limitações de EC2, Ubuntu 24.04 e tempo de recuperação registradas abaixo.
4. Publicação na branch do PR #23, sem merge.

O aceite não qualifica nem autoriza a infraestrutura para produção. O Bloco C
continua aberto e C2 a C8 não foram iniciados. O contrato `/6` não mudou.

Essa era a situação em 23/12/2026. C2, C3 e C4 foram aceitos localmente em
24/12/2026: ver [bk-024-f3-operacao.md](bk-024-f3-operacao.md).

Na consolidação de C5 e C6, D-F3C-R11 autorizou a correção de RV3-01 e
D-F3C-R12 autorizou a atualização dos dois hashes correspondentes de G3.
Os resultados históricos de C1 abaixo se referem à árvore aceita em 23/12.

| Decisão | Situação |
|---|---|
| D-F3C-01, encerrar o Bloco B | Atendida |
| D-F3C-02, disco inicializado por comando manual; o boot nunca formata | Atendida localmente |
| D-F3C-03, janelas operacionais | Atendida, com valores iniciais sujeitos a confirmação |
| D-F3C-04, `/7` restrito a `Dockerfile` e `.dockerignore`, com `ops/` fora do contrato | Atendida em C2. O `/7` está congelado desde o encerramento local de C8 |

### Findings da revisão de C1

| ID | Finding | Situação |
|---|---|---|
| RC1-01 | Journal pendente impedia o boot e a adoção de cópia de volume em uso | Corrigido |
| RC1-02 | Comentários escondiam `dynamic`, `removed`, `moved`, `import` e `provisioner` da política. Mesma classe de RV2-05 | Corrigido por inspeção da estrutura HCL em `iac_hcl.py` |
| RC1-03 | Dez de 17 defeitos injetados no protocolo de disco passavam na suíte | Corrigido: 17 de 17 detectados por asserção |
| RC1-04 | Um processo morto durante a conferência deixa montagem somente leitura; a tentativa seguinte recusa com 24 | Documentado no README |
| RC1-05 | Marcador com JSON inválido retorna 20, não 26 | Informativo. A recusa é segura |
| **RV3-01** | Após queda no fim da adoção, a primeira repetição recusa com 26 e a segunda conclui | Corrigido em C5. A primeira repetição aceita apenas a transição de identidade autorizada |
| RV3-02 | Journal ilegível retorna 20, não 27 | Informativo. A recusa é segura |

### Qualificação local

| Verificação | Resultado |
|---|---|
| `iac.sh` | 17 de 17 etapas |
| `tofu test` | 20 em produção e 21 em staging |
| Mutações da IaC | 99 de 99 |
| Protocolo de disco | 37 testes em imagem e 37 em loop |
| Política da CI | 137 testes |
| Configurações incompatíveis | 24 de 24 recusadas pelo gate completo |
| Trivy | Quatro achados, todos nas exceções já autorizadas |
| Recursos declarados | 63 por ambiente |

**Correção sobre os códigos do `e2fsck`.** O relatório da remediação afirmava que
todo retorno do exame somente leitura diferente de 0 ou 4 impede o reparo. Isso só
vale com o superbloco limpo. Com journal pendente ou estado não limpo, o exame não
é executado. A descrição validada está em
[infra/README.md](../infra/README.md#primeiro-volume-e-boot-d-f3c-02-rv2-01).

### Limitações

- **EC2:** NVMe e EBS reais, reboot, troca da VM, cloud-init e desligamento
  ordenado não foram exercitados. A qualificação é obrigatória na Fase 4.
- **Ubuntu 24.04:** a versão aceita foi ensaiada com os utilitários do Debian 12.
  O ensaio local com os do Ubuntu 24.04 cobriu só a versão anterior à recuperação
  de journal.
- **Tempo de recuperação:** pode haver até três exames completos do filesystem
  dentro dos 600 segundos de `clarus-data.service`. Os ensaios usaram imagens de
  até 64 MiB. O tempo em volume real precisa ser medido na Fase 4.
- **CI hospedada:** o conteúdo de C0 e C1 foi qualificado em `782d68b`. A execução mais recente é a de `2d1c0db`. Commits posteriores exigem nova execução.
