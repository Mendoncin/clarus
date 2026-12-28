# Operação do Clarus (C2–C6)

A configuração deste diretório pressupõe o host e o protocolo de volume aprovados em C1. A instalação e a ativação no host definitivo dependem da Fase 4. A imagem da aplicação é a candidata do contrato BK-024/7.

## Arquivos e configuração

Instale as fontes de `ops/` em `/opt/clarus-ops/`, sob propriedade do root. Instale também `deploy/postgres/grants.sql` e `deploy/postgres/defaults.sql` no subdiretório `postgres/`, preservando seus hashes do contrato. Instale `systemd/clarus-stack.service` no diretório de unidades do systemd, com `stack`, `prepare`, `check-phase` e `compose-version` sob `/opt/clarus-ops/systemd/`. A unidade é habilitada pelo operador após a preparação inicial do ambiente. O bundle e a promoção coordenada são descritos no [operador de deploy](deploy/README.md). O host exige Docker Compose 2.30.0 ou posterior para `env_file.format: raw`; `prepare` e o operador conferem a versão, e aceitam também o pacote `docker-compose-v2` do Ubuntu a partir desse mínimo.

O arquivo `/etc/clarus/stack.env` é um EnvironmentFile do systemd e contém somente configuração de implantação. Deve ser de propriedade do root, com modo 0600. Campos obrigatórios:

| Campo | Valor |
|---|---|
| `CLARUS_ENV` | `staging` ou `production`, igual ao marcador do volume |
| `APP_REPOSITORY` | Nome do repositório da imagem, incluindo registry quando necessário |
| `APP_SHA256` | 64 hexadecimais do digest aprovado, sem prefixo |
| `AWS_DEFAULT_REGION` | Região do ambiente |
| `DB_HOST` | Nome DNS certificado do RDS |
| `PUBLIC_HOST` | Host público, sem esquema nem porta |
| `CLARUS_INSTITUTION_AI_RATE` | Limite institucional aprovado |
| `CLARUS_S3_ENDPOINT` | Origem HTTPS do S3 |
| `CLARUS_S3_REGION` | Região do bucket |
| `CLARUS_S3_BUCKET` | Bucket privado de documentos |

As imagens de Valkey, Caddy e PostgreSQL cliente estão fixadas por digest no Compose. A imagem de aplicação deve estar disponível localmente. A raiz de confiança do RDS, conferida pelo operador, fica em `/etc/clarus/rds-ca.pem`, legível pelo UID 10001. `/etc/clarus/caddy-tls` contém a configuração TLS local ao ambiente. O laboratório usa `caddy/lab-tls.conf`, com CA interna e confiança explicitamente instalada no cliente. DNS, ACME e a configuração TLS pública definitiva pertencem à Fase 4.

O modelo produtivo usa `config.settings.production`. A rede `clarus_aws` usa a bridge `br-clarus-aws` prevista no filtro IMDS aprovado. Os serviços de aplicação têm apenas essa rota externa. Caddy e as operações de banco usam redes externas próprias, sem autorização para IMDS. As redes `edge` e `data` são internas. Caddy publica TCP 80/443 e encaminha a API por HTTP na rede interna. O proxy descarta os cabeçalhos de encaminhamento fornecidos pelo cliente e estabelece um salto confiável. O limite de corpo de 22 MiB inclui margem para o multipart de um documento de 20 MiB. O Admin recebe 403, o Widget continua na API e os estáticos são extraídos de `/app/staticfiles` da imagem por digest, com `nosniff`.

## Segredos

O host usa o SDK fixado na imagem de aplicação em um contêiner efêmero de preparação, com nomes explícitos em uma chamada GetParameters com decriptação. A localização de cada secret é `/clarus/<ambiente>/runtime/<nome>`.

| Nome | Destino |
|---|---|
| `django` | API, worker e reconciliador |
| `openai` | API, worker e reconciliador (exigência dos settings produtivos) |
| `app` | senha de clarus_app para os três serviços de runtime |
| `producer` | API e reconciliador, ACL de publicação do broker |
| `worker` | worker, ACL de consumo/publicação do broker |
| `throttle` | API, worker e reconciliador, ACL do cache |

Os valores devem ser SecureStrings e as três credenciais Valkey devem ser distintas. O prefixo do role da VM termina em `runtime/*`. A leitura de `/clarus/<ambiente>/maintenance/owner` pertence a uma identidade operacional separada, fora desse prefixo. R-08 (acesso real ao SSM e KMS) continua pendente.

A preparação exige tmpfs em `/run/clarus`, identifica o ambiente do volume e gera um diretório de execução privado, com arquivos raw env separados por serviço (0600). A CA privada assina certificados DNS de broker e cache, válidos por 365 dias, e sua chave é descartada após a geração. Os arquivos privados de cada servidor têm modo 0400 e proprietário UID/GID 999, o diretório tem 0700. Os usuários de sonda do P4 estão ausentes. A operação renova a geração TLS a cada inicialização coordenada, de forma que clientes e servidores usam a mesma CA. O cache e o broker mantêm dados em diretórios distintos no volume validado, com AOF e fsync a cada escrita. O PostgreSQL permanece a fonte da recuperação durável.

Os parâmetros de owner são fornecidos somente quando um operador executa uma operação de manutenção. `secrets/owner.py` deve rodar com identidade de leitura do parâmetro de manutenção e stdout conectado a uma via privada, sem terminal, redirecionamento para arquivo ou logging. Do lado do host, `secrets/maintenance.py migrate`, `grants` ou `verify_only` recebe um JSON com ambiente e credencial pelo stdin de uma sessão operacional protegida. O receptor recusa ambiente divergente e revalida o volume pelo comando de C1 antes da operação. Carregue os campos de configuração correspondentes ao ambiente do alvo antes de chamar o comando, com privilégios operacionais do host. A operação detém a trava `/run/clarus-operation.lock` e é recusada se houver partida, recuperação ou outra operação em curso. O diretório exclusivo `/run/clarus-maintenance` é criado em tmpfs e removido após a execução. O Compose usa `run --rm --no-deps -T` e as operações têm perfil `maintenance`. Após interrupção abrupta, o operador precisa inspecionar a operação e remover somente a geração residual comprovadamente inativa.

**Persistência inerente ao Docker.** O Docker Compose injeta os arquivos como variáveis de ambiente dos contêineres; os valores constam dos metadados de criação (por exemplo, Config.Env, acessível por inspect e por root no host) e podem persistir no data-root do Docker, inclusive enquanto o contêiner está parado. Os contêineres de manutenção são descartados após o uso normal. Excluir arquivos tmpfs ou remover um contêiner não prova apagamento físico de metadados, blocos antigos ou logs. A criptografia e acesso administrativo ao disco raiz continuam essenciais. As chaves TLS de execução ficam em tmpfs; a chave TLS do próprio Caddy e seu estado ACME ou CA interna persistem em `/srv/clarus/caddy`. O driver awslogs envia logs de aplicação, worker e ingress aos grupos declarados na IaC, e o Valkey usa rotação local. Qualifique a entrega real dos logs na Fase 4. Evite comandos que imprimam configuração resolvida, inspect integral ou valores de ambiente.

## Bootstrap RDS

A sessão administrativa ocorre na máquina do operador, por túnel Session Manager para o endpoint RDS. O banco `clarus_local` deve existir, com `clarus_admin` como administrador inicial. Prepare um diretório privado com `postgres/bootstrap`, `postgres/bootstrap.sql` e a cópia conferida do `deploy/postgres/defaults.sql`. O script recebe `PGHOST` como hostname do certificado RDS, `PGHOSTADDR` como endereço local do túnel, `PGPORT` como porta do túnel, `PGSSLROOTCERT` como CA aprovada e `PGPASSFILE` privado com a senha administrativa. As variáveis `CLARUS_OWNER_SCRAM` e `CLARUS_APP_SCRAM` contêm verificadores SCRAM-SHA-256 produzidos localmente por uma ferramenta confiável, sem transportar as senhas em SQL. Trate os próprios verificadores como material sensível, inclusive na política de logs do banco.

O bootstrap verifica a sessão TLS, cria os roles de owner e app se ausentes, recusa atributos ou memberships incompatíveis, instala vector como administrador, transfere schema e banco ao owner, remove acesso público, concede somente CONNECT/USAGE à aplicação e aplica defaults. Depois o operador executa migration e grants como owner e repete o grants com `verify_only`. A configuração libpq usa verify-full também nos serviços de runtime. O ensaio simula a permissão de extensão com `trusted=true` e atribui ao administrador limitado a propriedade dos bancos de manutenção postgres e template1. A capacidade real de restringir CONNECT em bancos de manutenção e a identidade proprietária da extensão exigem qualificação RDS. Se o grants protegido recusar o ambiente real, a alteração dependerá de decisão sobre novo contrato.

## Inicialização e parada

A unidade depende de `clarus-data.service` e `docker.service`, nessa ordem (drop-in de C1). Revalida o volume com o comando de montagem de C1 e mountpoint. O estado vem de `/srv/clarus/deploy/plan.json`. A ausência de plano permite a partida inicial já preparada. Com um plano existente, `completed` habilita a partida normal e `handoff` permite à unidade somente adotar os seis contêineres do deploy, se estiverem íntegros e saudáveis. JSON inválido, symlink e demais fases recusam a partida. O supervisor verifica os arquivos da release ativa antes de usá-los.

A preparação valida configuração, rede AWS, imagens, CA, segredos e estáticos. A unidade recusa Docker com live-restore habilitado. Inicializa broker e cache, exige healthcheck, roda readiness com a identidade de API, sobe worker, reconciliador, API e, por último, Caddy. As operações deste pacote não contêm comandos de formatação ou adoção de volumes.

### Quem recupera o quê

| Componente | Responsabilidade |
|---|---|
| Docker | Executa os contêineres. Usa `restart: "no"` em todos os serviços e nunca os religa por conta própria |
| `systemd/stack run` | Processo principal da unidade. Parte a stack, observa os seis contêineres a cada 5 s e termina com o motivo quando algum deixa de executar. Não tenta de novo |
| systemd | Única política de recuperação. Fecha a stack, espera 30 s e repete a partida completa, com volume, fase, segredos, dependências e readiness |
| Supervisor do worker | Continua recuperando o processo Celery dentro do próprio contêiner |
| Operador de deploy | Migrations, grants, retomada de deploy e nova partida depois do limite de tentativas |

| Situação | Resultado |
|---|---|
| Contêiner encerrado ou ausente em duas observações | Parada ordenada, começando por Caddy, e nova partida completa |
| Contêiner `unhealthy`, mas em execução | Só diagnóstico no journal e em `systemctl status`. Reiniciar não corrige uma dependência e fecharia o ingress |
| Falha de volume, segredos, dependência ou readiness | Limpeza e nova tentativa |
| `stopping`, `prepared` ou `deploying` | Saída 78. A unidade deixa o estado sob controle do operador |
| `handoff` com contêineres ausentes, diferentes ou degradados | Saída 78. O operador pode autorizar `recover-handoff` para a release instalada após conferir as condições do [runbook](deploy/README.md#interrupção-e-cancelamento) |
| Trava em uso | Cada partida aguarda até 240 s. O systemd repete uma falha por contenção dentro do limite de seis partidas em duas horas. A tentativa recusada preserva a operação concorrente. Com a trava ocupada sem interrupção, as seis partidas terminam em cerca de 27 minutos e vale o procedimento de **Limite** |
| `systemctl stop` | Parada ordenada, sem reinício |
| Reinício ou queda do daemon | A unidade é reiniciada com o Docker. Se o Docker não voltar, valem as mesmas tentativas |

**Limite.** São seis partidas em duas horas, somando falhas, reinícios do Docker e partidas manuais. Depois disso a unidade fica em `failed`, com a stack fechada. O retorno depende da [recuperação manual](#recuperação-manual-após-o-limite). O motivo de cada tentativa está em `journalctl -u clarus-stack`.

### Parada

A ordem é Caddy, API (150 s), reconciliador (70 s), worker (165 s), cache e broker. Existe um só caminho de parada, usado também após falhas. O orçamento global é de 480 s, acima da soma dos tempos graciosos (415 s) e abaixo do limite da unidade (520 s). Durante a espera, o daemon é sondado; se deixar de responder, a parada termina em segundos em vez de consumir o orçamento. O processo local do Docker CLI é encerrado, mas nenhum contêiner é morto à força por isso.

| Saída de `stack stop` | Significado |
|---|---|
| 0 | Confirmado: nenhum contêiner de execução restou |
| 3 | Incompleta: o journal lista os serviços ainda em execução |
| 4 | Desconhecida: o daemon não respondeu e pode haver contêineres em execução |

Nos dois últimos casos a unidade termina em `failed`. `systemctl stop` pode devolver 0 mesmo assim, portanto confira `systemctl is-failed clarus-stack`. A partida seguinte refaz a parada e só continua com confirmação. São removidos os contêineres dos seis serviços; redes, dados persistentes e contêineres de manutenção não são tocados.

### Recuperação manual após o limite

A D-F3C-R22 aceita que a recuperação automática termine depois de seis
partidas em duas horas. Liberar a trava ou corrigir a causa não religa a
stack. O operador autorizado do host segue esta ordem, como root:

1. **Confirme o limite.** `systemctl is-failed clarus-stack` responde `failed`
   e `journalctl -u clarus-stack` mostra `Start request repeated too quickly`.
   O campo `Result` do systemd conserva a última falha, por exemplo
   `exit-code`, e não identifica o limite sozinho.
2. **Encontre a causa** nas mensagens `Clarus stack:` do journal e em
   `ops/diagnose`. A mensagem `another operation holds the lock` indica
   contenção.
3. **Trate a trava.** `lslocks -o PID,COMMAND,PATH` mostra quem mantém
   `/run/clarus-operation.lock`. Identifique a operação e espere seu término, ou encerre-a pelo
   procedimento dela. Nunca apague o arquivo: outra partida criaria um arquivo
   novo e as duas operações rodariam juntas. Confirme a liberação com
   `flock -n /run/clarus-operation.lock true`, que deve sair com 0.
4. **Confirme a fase.** `/opt/clarus-ops/systemd/check-phase` deve sair com 0.
   Se houver deploy pendente, pare aqui e use `resume` ou `cancel` no
   [operador de deploy](deploy/README.md).
5. **Confirme a parada.** `/opt/clarus-ops/systemd/stack stop` deve sair com 0.
   Com 3, 4 ou 78, não prossiga: a parada está incompleta, é desconhecida ou
   a trava voltou a ser ocupada.
6. **Religue.** Execute `systemctl reset-failed clarus-stack` e depois
   `systemctl start clarus-stack`. O `reset-failed` zera a contagem e autoriza
   outras seis partidas, portanto use-o uma vez, com a causa corrigida.
7. **Verifique** com `systemctl is-active clarus-stack` e `ops/diagnose`, e
   registre a causa, o horário e quem autorizou.

Não aumente `StartLimitBurst`, não reduza `StartLimitIntervalSec` e não inicie
contêineres pelo Docker para contornar o limite.

### Premissas do daemon e contrato com C6

O daemon deve operar com `live-restore` desabilitado, sob a unidade `docker.service` da distribuição (`Restart=always`, `KillMode=process`) e com o drop-in de C1. Enquanto um daemon caído não volta, os contêineres e as regras de rede existentes podem continuar ativos: nenhum supervisor consegue fechá-los sem ele.

O operador de deploy mantém a trava durante a janela e fecha o runtime
antes de solicitar a parada da unidade. O `ExecStopPost` de uma invocação
autorizada mantém a parada pendente enquanto outra operação possui a trava
e o runtime está presente. A limpeza respeita o orçamento normal depois de
obter a trava. A unidade pode confirmar uma stack já removida mediante
consulta bem-sucedida ao Docker. O operador confirma a parada
separadamente, inclusive se o systemd tiver devolvido sucesso. Depois das verificações e da
conclusão, solicita ao systemd que assuma os contêineres verificados.

## Backup, rotinas e diagnóstico

Instale a [cópia diária](backup/README.md) no executor independente e
use a política de [timers e governança](timers/README.md).
Execute `ops/diagnose` no host com `CLARUS_ENV` e `PUBLIC_HOST` da
instalação. O comando devolve estados e contagens redigidos em JSON,
incluindo componentes saudáveis, degradados, indisponíveis ou
indeterminados. A sonda de readiness do diagnóstico só lê vínculos e
estado das dependências e envia PING para broker/cache. A sonda completa
de deploy também testa a escrita controlada de cache. O resumo do último
backup vem de exportação autenticada do verificador para
`/var/lib/clarus-backup-evidence/last-completed.json`; ausência, expiração ou
ambiente divergente aparecem no diagnóstico. Não envie o inventário
privado ao host para preencher esse resumo.

## Qualificação

Os scripts `tools/ci/rds-lab.sh`, `ops-lab.py`, `ops-imds.py`, `ops-host.py` e `stack-units.py` utilizam recursos descartáveis. O primeiro inclui o administrador limitado, autenticação SCRAM, TLS, Moto com dependências do lock P5, readiness, ingress, Valkey, os serviços de manutenção do Compose e a execução dos comandos de início e parada da unidade com caminhos descartáveis. O laboratório troca somente caminhos, logging, rede externa por rede privada, credenciais e certificados por valores sintéticos, e elimina a publicação de portas de teste. `ops-host.py` instala estas fontes nos caminhos de produção de um host descartável e executa `prepare`, `distribute.py`, `maintenance.py` e a unidade com systemd e Docker reais, incluindo quedas do daemon e do host. Simula somente o comando de montagem do EBS, SSM, PostgreSQL e o driver de log. Também altera cada entrada e exige que o ensaio detecte a regressão. `stack-units.py` confere as decisões da unidade em segundos, sem Docker. Os jobs de reprodutibilidade comparam manifestos OCI em dois runners sem cache, sem publicar imagens.
