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
exige iproute2 e iptables. O protocolo de disco é ensaiado em imagens temporárias com utilitários ext4 reais e em loop devices novos, em namespace de montagem privado. O segundo ensaio requer acesso root autorizado e nunca usa dispositivos existentes com dados.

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
e versões exatas dos pacotes `docker.io` e `docker-compose-v2` da AMI Ubuntu 24.04. A seleção e a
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
em produção. O protocolo de disco v1 fixa o ambiente, ID EBS, capacidade e
serial NVMe esperados. Os arquivos de boot e de inicialização têm hashes
individuais no inventário versionado. O cloud-init instala os dois pacotes
Docker em versões exatas fornecidas pelo operador, via HTTPS e verificação
de assinaturas do APT. Os scripts Python são instalados por write_files
com gzip+base64. A disponibilidade e a compatibilidade das versões exatas
numa substituição da VM precisam ser provadas na Fase 4. Avaliar uma fonte
APT de snapshot assinada nessa fase, já que versões antigas podem desaparecer
dos repositórios correntes. Registry e permissões de download são gates da Fase 4.

### Primeiro volume e boot (D-F3C-02, RV2-01)

O boot tenta a montagem pelo ID EBS declarado, verifica serial, disco inteiro,
capacidade, ausência de partições, holders e outros mounts, assinatura ext4,
UUID e identidade interna `.clarus-volume-v1`. Antes da montagem gravável,
lê primeiro a identidade por uma montagem `ro,noload`, sem reproduzir o
journal, e desmonta. Com identidade autorizada e dispositivo desmontado,
verifica o estado do ext4 em somente leitura. Se houver journal pendente ou
inconsistência detectada, executa `e2fsck -p -f` exclusivamente sobre esse
volume conhecido. A opção `-p` limita as correções às consideradas seguras
pelo utilitário sem intervenção do operador; `-f` força a conferência completa.
Aceita somente retornos 0 ou 1, com nova verificação do UUID, estado limpo,
consistência em somente leitura e marcador idêntico antes da montagem.
Retorno 2 ou superior do reparo, falha de leitura ou identidade incompatível
bloqueiam o serviço. Um erro pode ocorrer após correções seguras parciais no filesystem
autorizado; preservar o volume para diagnóstico e recuperação offline.

O exame que decide pelo reparo depende do estado do superbloco:

| Estado em `dumpe2fs -h` | Decisão |
|---|---|
| Limpo, sem journal pendente | Executa `e2fsck -f -n`. Retorno 0: monta sem reparo. Retorno 4: tenta o reparo controlado. Qualquer outro: recusa 20, sem reparo |
| Journal pendente ou não limpo | Vai direto ao reparo controlado, **sem** `e2fsck -f -n` prévio. O bloqueio depende do retorno do próprio reparo e das verificações posteriores |
| Cabeçalho ou journal que o `dumpe2fs` não consegue ler | Recusa 20, sem reparo |

Nos três casos, a identidade já foi conferida. Nenhum retorno do `e2fsck`
autoriza sozinho o reparo ou a montagem.

O operador, via Session Manager qualificado na Fase 4, deve conferir a
identidade e a autorização de um volume comprovadamente novo. Exemplo de
formato da confirmação (substituir o exemplo pelo ID autorizado):

    sudo clarus-data-init 'INIT staging vol-0123456789abcdef0'
    sudo systemctl start clarus-data.service
    sudo systemctl start docker.service

A inicialização manual exige acesso root, confirmação literal, ausência de
assinaturas, partições e uso e leitura/comparação de toda a capacidade com zeros.
Ela grava antes um registro durável por ID em `/var/lib/clarus-data-init/`,
cria ext4 com UUID pré-selecionado e identidade versionada no próprio volume,
e verifica o resultado. Repetir a operação em volume íntegro e identificado
preserva UUID e conteúdo. Uma interrupção antes de formatar permite reexecução
com o UUID registrado. Um estado parcial com conteúdo sem identidade comprovada
exige diagnóstico e recuperação manual, conservando o disco. O protocolo
não inicia outra formatação de um filesystem reconhecido, nem adota
automaticamente um ID divergente.

O boot nunca formata. O cloud-init mascara Docker e seu socket durante a
instalação dos pacotes, desmascara no final, carrega as unidades e tenta iniciar
a montagem. Em volume novo, a montagem e o Docker ficam bloqueados até a
operação manual. A unidade oneshot não conserva estado ativo artificialmente.
O Docker exige a unidade em sua ordem de início e revalida a montagem em
ExecStartPre, antes do filtro IMDS. Antes de desmontar, parar Docker e seus
consumidores. A montagem deve existir em /srv/clarus, com identidade conferida.
O filtro IMDS conserva IMDSv2, hop limit 2, IPv6 desativado e DOCKER-USER.
Bridge autorizada, reboot e substituição da EC2 exigem qualificação na Fase 4.

Para restaurar um snapshot em outro volume do mesmo ambiente, a identidade
antiga é reconhecida apenas mediante adoção explícita, com Docker parado e o
volume desmontado. A configuração do host deve declarar o ID e tamanho do novo
volume. A confirmação é

    sudo clarus-data-adopt vol-0123456789abcdef0 'ADOPT staging vol-0123456789abcdef0 vol-0123456789abcdef1'

A adoção verifica o marcador anterior autorizado em somente leitura, aplica
a mesma recuperação controlada se necessária, preserva o UUID e registra
o ID anterior. Uma adoção de outro ambiente, com ID anterior errado ou
identidade incompatível é recusada antes de reparar. Repetir uma adoção já
concluída exige o mesmo ID anterior registrado. O procedimento de
recuperação conjunta completo continua obrigatório antes da produção.

**Limitação conhecida (RV3-01).** Se a VM cair logo após a adoção gravar o novo
marcador, ele pode estar só no journal. O boot recusa com 26. A primeira
repetição da adoção recupera o journal e também recusa com 26; a segunda, com os
mesmos argumentos, conclui. Não há perda de dados nem montagem indevida. Repetir
**no máximo duas vezes** após a queda, e só depois de conferir serial, ambiente e
IDs. Se a segunda repetição recusar, preservar o disco e diagnosticar. A correção é obrigatória antes do
ensaio de restauração de C5.

Diagnósticos do protocolo: 20 falha de operação/IO, 21 argumentos ou confirmação
inválidos, 22 volume ausente, 23 identidade física ou compatibilidade, 24
montagem/uso incompatível, 25 assinatura incompatível, 26 identidade de
filesystem, 27 recuperação offline necessária ou resultado inaceitável do
e2fsck, 28 sem filesystem reconhecido, 29 leitura integral incompatível com
zeros. Consultar `journalctl -u clarus-data.service`
e `journalctl -u docker.service`. Preservar o disco e o registro local em caso
de falha. Com os consumidores parados, conferir o serial, ID, UUID, ambiente e
ausência de outras montagens antes de qualquer diagnóstico offline. Se uma
interrupção deixar uma montagem `ro,noload` residual, conferir a identidade
e desmontar explicitamente apenas o volume correspondente antes de repetir
o comando. A recuperação pelo operador de um filesystem que o preen recusou
requer avaliação e autorização específicas.

### Janelas e retenção (D-F3C-03)

| Parâmetro de raiz | Default | Limite e finalidade |
|---|---|---|
| database_backup_hour_utc | 4 | Hora inteira 0–23 UTC, janela RDS de 30 min (04:00–04:30) |
| snapshot_hour_utc | 5 | Hora inteira 0–23 UTC, distinta das outras janelas, DLM diário (05:00–06:00 para início) |
| database_maintenance_hour_utc | 6 | Hora inteira 0–22 UTC, domingo 06:00–07:00 inicialmente, janela provisória da pré-análise |
| staging_snapshot_retention_days | 7 | 1–365 dias inteiros, apenas na raiz de staging |
| database_backup_days | 7 produção, 1 staging | 7–35 produção, 1–35 staging, inferior à retenção de recuperação de documentos |
| recovery_retention_days | 30 | Retenção das cópias de documentos, deve exceder o PITR configurado |
| detailed_monitoring | true | Booleano, valor de referência que preserva a configuração anterior, sujeito à decisão na Fase 4 |

A retenção de snapshots de produção permanece 30 dias. Em staging, a retenção
curta reduz custo e vida de ambientes efêmeros. Excluir a política DLM não
remove automaticamente snapshots anteriores. O futuro procedimento de
destruição deve localizar e remover os snapshots por ambiente e tag autorizada.

A janela indica o início previsto da operação. O DLM pode iniciar ao longo
da hora e a duração dos backups é variável. Evitar deploys na janela de
backup, snapshot e manutenção, aguardando a conclusão efetiva de cada rotina.
Os horários separados não comprovam consistência de uma restauração completa.
A recuperação conjunta deve qualificar RDS/PITR, EBS e documentos S3, com
referências e verificações de integridade do mesmo conjunto recuperado.
O exemplo de manutenção é uma escolha inicial sujeita a confirmação operacional.

O monitoramento detalhado EC2 fornece métricas elegíveis a cada minuto,
em lugar do intervalo básico de cinco minutos, e pode acrescentar cobrança
CloudWatch. Os alarmes atuais conservam seus períodos de 300 segundos.
A opção deve ser decidida na Fase 4 após medir carga, necessidades de
detecção e custos por ambiente.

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
