# Clarus BK-024 Fase 3 · Infraestrutura de referência

Esta configuração descreve duas instalações AWS independentes. A execução local
desta etapa é limitada a validação de configuração e testes com providers
simulados. A região de referência é sa-east-1.

## Validação

Em Linux amd64, use um diretório descartável fora do repositório.

    bash tools/ci/iac-install.sh /tmp/clarus-iac-tools
    bash tools/ci/iac.sh /tmp/clarus-iac-tools /tmp/clarus-iac-logs

Os downloads têm versão e SHA-256 exatos. O OpenTofu usa dois locks idênticos
com o provider AWS 6.75.0. O script cria um HOME e uma configuração de CLI
isolados dos do operador, desativa IMDS, inicializa com backend desativado e
lock readonly, valida, testa, executa TFLint e Trivy e mutações descartáveis.
O Trivy utiliza os checks embutidos no binário fixado. Sua avaliação e a
qualificação hospedada são gates da revisão do Bloco B. Para reusar arquivos
oficiais já baixados, o instalador aceita IAC_RELEASE_ARCHIVES apontando
para os arquivos com seus nomes de release e reverifica os hashes. O
validador aceita IAC_PROVIDER_MIRROR com um mirror local cujo pacote deve
corresponder aos locks readonly.

O pipeline também compara o plano simulado inteiro com o inventário aprovado em
tools/ci/iac_inventory.py, que nenhuma ferramenta atualiza, e ensaia o filtro IMDS em namespaces de rede descartáveis. O ensaio
exige iproute2 e iptables.

O Trivy ainda reporta dois achados HIGH ou CRITICAL por ambiente: AWS-0104 na
saída HTTPS e AWS-0132 no SSE-S3. Ambos têm exceção específica em
scanner-exceptions.json. O relatório bruto é preservado, e qualquer outro achado
ou mudança na configuração aprovada reprova o gate. Decisões, riscos e condições
de reavaliação estão em
[docs/bk-024-f3-iac.md](../docs/bk-024-f3-iac.md).

O backend S3 parcial estabelece chaves distintas de state, criptografia e
lock nativo. A criação e parametrização do bucket de state, a autorização
do operador e o modelo de contas são pendências da Fase 4.

## Composição e parâmetros

| Módulo | Responsabilidade |
| --- | --- |
| network | VPC, sub-redes, rotas, grupos de segurança, gateway S3 |
| storage | Documentos, recuperação, políticas de acesso e identidade de cópia |
| database | RDS PostgreSQL, TLS, subnet group, logs, backups |
| host | EC2, EIP, EBS persistente, perfil de instância, snapshots DLM |
| stack | Composição, DNS, alarmes, notificações e referências de runtime |

As raízes fixam o ambiente. Produção usa 10.40.0.0/16, staging usa
10.41.0.0/16. Os recursos têm nomes com ambiente, e os prefixes SSM são
separados. Cada raiz exige o ID da conta pretendida em allowed_account_ids,
domínio próprio, zona Route 53 existente, identificador de AMI explícito
e versão exata do pacote docker.io da AMI Ubuntu 24.04. A seleção e a
disponibilidade dessas referências serão conferidas antes da implantação.
A zona e o bucket de state real recebem configuração externa aprovada.

O RDS declara PostgreSQL 18.7, pgvector 0.8.6 como referência, família
postgres18, db.t4g.small, gp3 criptografado, single-AZ e senha mestre gerenciada
pelo RDS. O banco é clarus_local e a administração é clarus_admin. A preparação
dos papéis clarus_owner e clarus_app, extensão, grants e CA para PGSSLMODE
verify-full pertencem ao F3-P6 e à Fase 4. P2-F01 permanece aberto.

## Identidades e recuperação

Os dois buckets têm acesso público bloqueado, ACLs desativadas e SSE-S3.
O operacional permanece sem versionamento e sem expiração de objetos.
ListBucket no bucket dedicado é necessário para distinguir ausência de
indisponibilidade no HEAD. GetObject, PutObject e DeleteObject limitam-se
a d/s3/*. A recuperação tem expiração provisória de 30 dias. O role de
cópia pode ler documentos e gravar cópias, sem excluir; sua trust policy
exige um principal executor independente do ambiente. A rotina futura
deverá usar chaves exclusivas, validar integridade e não sobrescrever cópias.
A política do bucket de recuperação recusa explicitamente o role da aplicação.
A Fase 4 revisará privacidade, exclusão, frequência e recuperação real.

O role da VM é compartilhado pelos processos autorizados. Ele não isola
permissões por processo. A identidade da cópia e a identidade DLM são
independentes. Session Manager requer agente compatível e qualificação real.
As exceções de Resource "*" no role da VM estão limitadas às operações de
registro de instância, canais de sessão e métricas com namespace condicionado.
As permissões de parâmetros SSM são específicas ao prefixo runtime do
ambiente. As referências a segredos não carregam seus valores.

O volume de dados é independente da VM, com proteção literal de destruição
em produção. O cloud-init futuro identifica o disco por serial NVMe, recusa
assinaturas inesperadas, monta /srv/clarus e exige essa montagem antes do
Docker. A configuração do filtro de IMDS usa IMDSv2, hop limit 2, IPv6 de
metadados desativado e a chain DOCKER-USER. O Bloco C deve vincular somente
os processos autorizados à bridge br-clarus-aws e impedir host networking,
containers privilegiados e acesso ao socket Docker. A eficácia desse
isolamento, inclusive após reboot e restart do Docker, exige provas reais
na Fase 4. O cloud-init não é executado durante os testes.

Os snapshots DLM são diários para o volume de dados, com retenção de 30 dias
em produção e sete em staging. RDS produtivo tem no mínimo sete dias de
backup, proteção contra exclusão e snapshot final. A consistência,
disponibilidade de snapshots e restauração serão qualificadas na Fase 4.

## DNS e observabilidade

A zona DNS é existente. O registro A aponta ao EIP. Caddy e ACME serão
configurados no Bloco C, usando a CA de testes em staging. A IaC declara
logs com 30 dias de retenção, cinco alarmes e um tópico SNS criptografado.
Uma chave KMS própria específica do tópico permite a futura publicação
de alarmes pelo CloudWatch em um tópico criptografado. Inscrição de
destinatários, agente de logs, métricas de disco/memória e validação do
fluxo de notificações permanecem para as próximas etapas. A chave acrescenta
custo ao desenho inicial, a qualificar na Fase 4.

A saída da VM é limitada a TCP 443 e a PostgreSQL para o grupo do banco. Não há
saída na porta 80: o cloud-init usa os repositórios Ubuntu em HTTPS. SMTP fica
desabilitado por padrão (smtp_egress = null). Habilitá-lo exige destino avaliado,
autorização específica e qualificação. O limite /16 é técnico e não autoriza
nenhum destino.

A validação local cobre apenas as configurações de referência. Um apply com
outras variáveis exige antes a validação do seu próprio plano (D-F3B-R10).

## Evidência

- [OpenTofu 1.13.12](https://github.com/opentofu/opentofu/releases/tag/v1.13.12)
- [AWS provider 6.75.0 no registry](https://registry.opentofu.org/v1/providers/hashicorp/aws/6.75.0/download/linux/amd64)
- [TFLint 0.66.0](https://github.com/terraform-linters/tflint/releases/tag/v0.66.0)
- [Trivy 0.77.0](https://github.com/aquasecurity/trivy/releases/tag/v0.77.0)
- [OpenTofu testes simulados](https://opentofu.org/docs/cli/commands/test/)
- [Backend S3](https://opentofu.org/docs/language/settings/backends/s3/)
- [RDS extensões](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-extensions.html)
- [Semântica S3 HEAD](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html)

A validade dos mocks é local. A política da CI exige nova execução hospedada
sobre o futuro SHA autorizado, além da revisão técnica independente.
