# Demonstração local do Clarus

Duas instituições fictícias, documentos de exemplo e um provider sintético. A demonstração usa HTTP em loopback e foi validada com Docker rootless. Ela serve para exercitar a operação e os fluxos manuais em uma máquina local.

## Pré-requisitos

- Linux, Docker Engine rootless com contexto local `rootless` e Docker Compose. A configuração de rede e as interfaces foram verificadas com Engine 29.10.1 e Compose 5.8.1.
- Bash, Git, GNU Coreutils e Python 3.10 ou posterior no host. O sistema de arquivos dos volumes deve informar a data de nascimento dos diretórios. As portas 18080 e 18081 devem estar livres para a demo principal. Use `DOCKER_CONTEXT=rootless` se selecionar o contexto no ambiente e deixe `DOCKER_HOST` vazio.
- Estado local em `~/.local/state/clarus-demo/`, com diretório de modo 0700. Os arquivos locais e os cinco volumes Docker fazem parte da mesma instalação. Use um checkout no mesmo caminho durante seu ciclo de vida.
- Para o teste de navegador, Node 22 ou posterior e Chrome ou Chromium. Prefira um perfil de navegador separado por instância porque cookies de localhost atravessam portas.

## Operar

```sh
deploy/demo/demo.sh up
deploy/demo/demo.sh status
deploy/demo/demo.sh verify
deploy/demo/demo.sh down
```

`up` valida o contexto, as portas e a identidade, aplica migrations e grants e aguarda as cargas. Cada etapa é indicada na saída. Um código diferente de zero indica falha. Interrompa e execute `up` novamente para retomar uma inicialização consistente. A exclusão de um documento ou a edição de um assistente após o bootstrap fica registrada como ação do operador, e as etapas concluídas não são repetidas.

`status` lista o estado de cada carga, consulta o worker com um ping Celery e informa o progresso do journal. Uma demo parada tem código zero se o estado local está consistente. Uma demo ativa degradada ou divergente tem código diferente de zero. Com o banco parado, a identidade PostgreSQL fica marcada como não executada.

`verify` lê o estado, confere portas, healthchecks, rotas internas, política HTTP, Widget, isolamento de leitura e calibração sintética. A saída indica reprovação e verificações não executadas. Os testes de escrita no navegador e a sonda ativa de egress são ensaios separados para instâncias descartáveis. A calibração espera os documentos iniciais disponíveis. Edições e exclusões manuais podem mudar seu resultado.

`down` para os contêineres da demo e retém contêineres, redes, volumes, journal e credenciais. Use `up` para voltar com os mesmos dados.

### Inicialização com volumes verificados

O `up` fixa os cinco volumes num guarda Docker antes de preparar os contêineres. Confere os labels e metadados do objeto, a geração física do diretório e o dispositivo e inode montados. Confere os marcadores de uma instalação vinculada ou o estado vazio dos volumes de uma reconstrução. O Compose cria sem iniciar as cargas e usa `nocopy` em todos os volumes nomeados para impedir a cópia de conteúdo da imagem durante a criação. A ferramenta revê o inventário, as montagens e os IDs preparados antes de iniciar o PostgreSQL por ID. O guarda permanece registrado até o início dos demais serviços. Migrations e bootstrap usam as dependências já verificadas.

Se o sistema renumerar o dispositivo de armazenamento dos volumes, retome com os comandos normais. Entre execuções, a ferramenta exige a mesma data de nascimento do diretório, o mesmo inode e as demais provas Docker e da instalação. Durante cada execução, o dispositivo atual continua fazendo parte da prova da montagem. Os registros E2 anteriores ainda são lidos. A renumeração por si só dispensa editar ou revincular registros. Novas provas de instalação, reset e restore usam a geração versionada sem o número histórico do dispositivo. O journal e o manifesto de backup mantêm seus formatos.

Se a identidade não puder ser comprovada, preserve os volumes e os registros locais. Uma reconstrução parada antes da validação mantém o recibo e recusa gerar credenciais para o substituto. Após uma interrupção com os objetos originais presentes, repita `up`. Um recibo antigo sem a prova da geração física exige diagnóstico autorizado antes de reconstruir, pois o sistema de arquivos pode reutilizar inodes.

### Perda de redes

Os IDs de redes e contêineres pertencem ao inventário operacional. A identidade persistente combina instalação, credenciais, journal autenticado, PostgreSQL e volumes. Se uma rede sumir depois de `down`, execute `status` e depois `up`. O operador verifica primeiro a configuração Compose e os dados persistentes. Remove somente os contêineres parados com conexões obsoletas, por ID completo, e deixa o Compose recriar as redes esperadas. Novos IDs de rede são normais. Use `verify` após a recuperação.

Uma rede reservada precisa ter a origem Compose, a bridge, as opções de isolamento e as conexões esperadas. Label divergente, topologia diferente ou conexão com um recurso externo interrompe a operação. Preserve o inventário para diagnóstico. Se o reset indicar que o PostgreSQL está sem rede válida, recupere as redes com `up` antes de autorizar o reset.

| Endereço | Conteúdo |
| --- | --- |
| <http://localhost:18080/login/> | Login, Chat e Painel |
| <http://localhost:18080/admin/> | Django Admin |
| <http://localhost:18081/> | Sites externos fictícios com Widget |

Use `localhost` no navegador. A aplicação recusa o Host `127.0.0.1`.

### Credenciais e diagnóstico

Consulte `~/.local/state/clarus-demo/credentials.txt` localmente para ver as senhas iniciais. O arquivo `demo.env` guarda as credenciais de acesso aos serviços. Guarde cópias protegidas de ambos e de `identity.json` junto com o backup autenticado. Trate os arquivos e os dados de backup como segredos.

| Conta | Papel |
| --- | --- |
| `admin@universidade.example` e `admin@empresa.example` | Administração da instituição |
| `member@universidade.example` e `member@empresa.example` | Membro com acesso ao Chat |
| `operador@demo.example` | Django Admin, sem instituição |

Para adotar uma E1 válida, inventarie a instalação, preserve credenciais e dados e mantenha o projeto, o checkout e as portas originais. Execute `up` da E2 apenas quando a adoção estiver autorizada. A primeira execução verifica o journal completo, as instituições registradas, o acesso PostgreSQL e a origem Compose. Em caso de interrupção, preserve o marcador e execute `up` no mesmo alvo. A adoção registra um comentário no banco e passa a autenticar o journal em `state`. Uma E1 com journal incompleto ou âncoras alteradas exige diagnóstico. Depois da adoção, execute `verify`, pare a demo e crie um backup autenticado.

Em caso de `DEMO_STATE_MISMATCH`, preserve os recursos e confira banco, credenciais, marcador e journal da mesma instalação. `DEMO_VOLUME_MISMATCH` indica ausência ou substituição de um objeto de volume. Se a demo legada tiver um token administrativo, confirme sua origem com o operador antes de revogá-lo. O bootstrap e o verify da E2 executam as verificações autenticadas em processo, sem emitir tokens.

### Backup e restauração

Use a mesma identificação e as mesmas portas da instalação em todos os comandos. Exemplo para a demo principal:

```sh
deploy/demo/demo.sh down
deploy/demo/demo.sh --backup-directory "$HOME/backups/clarus-snapshot" backup
# Após perda de volume, com a demo parada e os metadados locais preservados
deploy/demo/demo.sh --backup-directory "$HOME/backups/clarus-snapshot" restore
deploy/demo/demo.sh up
deploy/demo/demo.sh verify
```

Crie o diretório pai antes do backup. O diretório final deve ser novo, absoluto e externo ao checkout e ao estado local. O comando valida PostgreSQL e journal, arquiva os cinco volumes e autentica o manifesto com as credenciais existentes. O manifesto associa as somas dos arquivos ao projeto, à identidade da instalação, ao banco e ao Compose. A captura é offline. Se a captura for interrompida antes de escrever o manifesto, inicie outro backup em um diretório novo.

Para restaurar, confira o inventário e digite literalmente `RESTORE <projeto>`. A demo principal exige terminal interativo. `restore` valida a assinatura, o conjunto de arquivos, as credenciais e a identidade. Volumes ausentes podem ser recriados. Volumes existentes precisam estar vazios ou corresponder ao conteúdo do mesmo snapshot. O procedimento recusa dados divergentes e serviços ativos. Para um volume vazio, extrai em um diretório temporário no próprio volume e publica as entradas sem sobrescrever arquivos. Depois valida os dados restaurados, os marcadores, o journal assinado e o cluster físico. O `up` seguinte testa as credenciais PostgreSQL, o OID e o comentário do banco antes das migrations. Execute `verify` para concluir.

Em uma interrupção, preserve `restore.json` e retome com o mesmo backup e uma nova confirmação. O plano bloqueia outros comandos até terminar. Preserve o plano e o inventário se um volume divergir. Os tarballs antigos sem manifesto autenticado continuam úteis como cópias de dados, mas não fornecem prova para revincular volumes recriados. O procedimento cobre a mesma instalação com a configuração e os metadados originais. Ele não migra dados para outro projeto e não mescla snapshots com volumes que receberam novas gravações. Arquivos especiais e links estão fora do formato suportado.

O volume pode conter o diretório temporário do plano ou sua variante com o sufixo `.cleanup`. Depois de publicar e conferir o conteúdo, o guarda troca o nome do diretório de forma atômica e conclui a limpeza. Na retomada, a ferramenta confere novamente o conteúdo contra o arquivo autenticado antes de apagar temporários remanescentes. Isso também permite retomar a limpeza antiga com `ready` ausente quando o conteúdo publicado é integralmente verificável. Preserve diretórios desconhecidos e metadados divergentes para diagnóstico. A ferramenta recusa reconstruir conteúdo divergente ou descartar um temporário sem prova.

O próximo comando recolhe o guarda temporário registrado em `guard.json` após uma interrupção. Mantenha o arquivo até a retomada e evite iniciar serviços pelo Compose diretamente durante uma captura ou restauração.

## Instância descartável e reset

Escolha um ID alfanumérico minúsculo e duas portas diferentes das portas principais. Use o mesmo ID e as mesmas portas em todos os comandos. Neste exemplo, o projeto é `clarus-demo-test-ensaio`, e seu estado fica em `~/.local/state/clarus-demo-instances/ensaio/`.

```sh
deploy/demo/demo.sh --instance ensaio --ports 18180 18181 up
deploy/demo/demo.sh --instance ensaio --ports 18180 18181 status
deploy/demo/demo.sh --instance ensaio --ports 18180 18181 verify
deploy/demo/demo.sh --instance ensaio --ports 18180 18181 down
deploy/demo/demo.sh --instance ensaio --ports 18180 18181 reset
```

Revise o inventário apresentado. Digite literalmente `RESET clarus-demo-test-ensaio` para autorizar a perda de dados. Entrada vazia, EOF ou qualquer texto diferente recusa o reset. Somente uma instância descartável identificada aceita a confirmação via stdin sem terminal interativo.

O reset exige uma identidade E2 vinculada com os marcadores de volume gravados por `up`. Verifica a origem Compose, redes, montagens, volumes, banco e diretório e recusa recursos compartilhados. Para conferir um banco parado, inicia temporariamente apenas o PostgreSQL já identificado e volta a pará-lo. O reset remove contêineres e redes por ID completo. Um contêiner de guarda sem rede, com raiz somente leitura e sem acesso ao socket Docker, mantém os cinco volumes montados. Após conferir metadados, inode montado e marcadores, o guarda esvazia os dados pelo descritor de cada volume.

Em 14/12/2026, a coordenação ratificou o aditivo à D59. O reset pode destruir os dados dos cinco volumes comprovadamente autorizados, mantendo os objetos Docker vazios para prevenir substituições concorrentes. O próximo `up` verifica suas identidades e cria uma instalação nova, com novo banco, journal e credenciais. A autorização se limita a esses volumes e exige interromper a operação diante de divergência. Os dados da instalação anterior não são reutilizados.

Durante um reset interrompido, uma renumeração de dispositivo ou mudança de identidade local pode impedir a comprovação do plano original, mesmo quando a geração dos volumes coincide. Nesse caso, não repita a operação. Preserve plano, guarda, volumes e inventário. Solicite diagnóstico da instalação original antes de qualquer retomada. Não edite o plano nem revincule recursos.

Se a operação for interrompida, mantenha `reset.json` e o guarda da operação. Use `status` para diagnóstico. Repita `reset` e confirme novamente quando o inventário corresponder ao plano. A retomada exige os mesmos cinco volumes, aceita a ausência de contêineres ou redes já removidos e só aceita a ausência de um marcador em volume vazio.

A renumeração do dispositivo dos volumes pode ser validada também num plano pendente. Os vínculos do plano com o diretório e os arquivos locais de estado continuam sujeitos às verificações originais. Se o mesmo evento mudar a identidade desses arquivos ou do diretório, preserve o plano e solicite diagnóstico autorizado antes de retomar.

Se um volume do plano estiver ausente, substituído, com label divergente ou inacessível ao guarda, preserve o plano, o recibo e o inventário. Se o objeto original estiver apenas temporariamente indisponível, resolva o acesso ao mesmo objeto antes de retomar. Se a prova original se perdeu, a ferramenta bloqueia esse alvo. Solicite uma operação de recuperação autorizada a partir do backup e da identidade preservados, ou use uma instância independente. Criar um substituto, editar o plano ou iniciar os serviços diretamente pode afetar dados alheios. Um backup compatível suporta `restore` após perda de volume de uma instalação vinculada, sem um reset pendente.

Planos anteriores ao guarda exigem revisão antes de qualquer remoção. A proteção do Docker impede remover o volume enquanto houver referência registrada. Ela pressupõe que outro operador do daemon preserve o guarda e use a API do Docker, sem manipular os diretórios do daemon ou escrever diretamente no volume durante a operação.

Depois de `Reset concluído`, execute `up` com o mesmo alvo. O comando verifica o recibo local `reuse.json` e a identidade e o estado vazio dos cinco volumes. Em seguida gera novas credenciais e journal e carrega duas instituições, cinco usuários, dois assistentes e seis documentos. Para o projeto principal, o comando é `deploy/demo/demo.sh reset`, com confirmação `RESET clarus-demo` em terminal interativo.

## Roteiro manual

1. Abra o login e entre como `admin@universidade.example`. Abra o Painel e consulte o Assistente Acadêmico.
2. Em Documentos, envie `deploy/demo/documents/upload/universidade-biblioteca.txt`. Atualize a lista até aparecer **Pronto**.
3. No Chat, pergunte "Qual é o horário de atendimento?" e confira 8h às 20h e a fonte. Pergunte "A biblioteca abre aos sábados?" para consultar o documento enviado.
4. Pergunte "Quantos dias de férias eu tenho?" para verificar a resposta de contexto insuficiente. Reabra a conversa pelo histórico, avalie uma resposta e localize a avaliação em Feedbacks.
5. Na página externa, abra o Widget da Universidade e faça uma pergunta presente nas fontes.
6. Saia e entre como `admin@empresa.example`. Confira os documentos e o Assistente de RH. O horário de atendimento cita 9h às 17h, e a pergunta sobre férias encontra fonte própria. Consulte o resumo institucional e o estado dos indicadores bloqueados.
7. No Django Admin, entre como `operador@demo.example`, abra **Assistants** e crie um assistente vinculado à instituição escolhida. Para habilitar o Widget, use a origem da página externa. A página de exemplo lista os dois assistentes iniciais.
8. Use `down`, consulte `status`, execute `up` e confirme que o documento, a conversa, o feedback e o assistente adicional permanecem acessíveis com as mesmas credenciais.
9. Execute `status` e `verify`. Em uma instância descartável, faça um reset, reconstrua com `up` e confira os novos dados iniciais e credenciais.

### Automação de navegador e rede

O navegador automatizado cria documentos, conversas, feedback e um assistente. Use uma instância descartável limpa.

```sh
CLARUS_DEMO_HOME="$HOME/.local/state/clarus-demo-instances/ensaio" \
DEMO_API_PORT=18180 DEMO_HOST_PAGE_PORT=18181 \
CLARUS_BROWSER=/usr/bin/google-chrome node deploy/demo/browser_check.mjs
```

- Para B1/B3, use `DOCKER_CONTEXT=rootless python3 deploy/demo/tests/egress_check.py --project clarus-demo-test-ensaio --lan IP_IPV4_DO_HOST`. O ensaio exige DNS no host, `nsenter` e `ip`. Confirma controles positivos TCP/UDP, isolamento de egress e encaminhamento IPv4/IPv6 no namespace descartável.
- Para B2, execute `http_check.py --project clarus-demo-test-ensaio --port 18180 --env-file CAMINHO_CANÔNICO_DEMO_ENV` com o override descartável de Gunicorn `fixtures:application`, `PYTHONPATH=/opt/clarus-demo/tests:/opt/clarus-demo:/app` e `CLARUS_E1_FIXTURE=disposable-synthetic`. Recrie a API com a configuração da demo após o ensaio.
- Para N1/N2, `bootstrap_check.py --project clarus-demo-test-ensaio --env-file CAMINHO_CANÔNICO_DEMO_ENV --scenario pair` ou `crash` requer PostgreSQL migrado, grants aplicados, journal E2 vazio e API ativa. Use bases descartáveis independentes para os cenários. No banco completado pelo ensaio `crash`, execute `session-loss` e depois `preserve` para exercitar a perda de sessão e as alterações manuais.

Override B2 para o segundo arquivo `-f` do Compose, somente na instância descartável:

```yaml
services:
  api:
    command: [gunicorn, --config, /app/gunicorn.conf.py, "fixtures:application"]
    environment:
      PYTHONPATH: /opt/clarus-demo/tests:/opt/clarus-demo:/app
      CLARUS_E1_FIXTURE: disposable-synthetic
```

## Limites

- O provider sintético compara palavras e um vocabulário pequeno. O prefixo `[Resposta sintética da demonstração, sem IA real]` identifica a saída. Paráfrases fora do vocabulário e documentos longos reduzem a qualidade. N4 registra respostas que trazem somente o título em parte do holdout.
- A criação de assistentes acontece no Django Admin. As métricas de Analytics bloqueadas por governança continuam bloqueadas. Os limites de login e Chat continuam ativos.
- E1-N5, a saudação cortada no Widget, foi corrigida no P7. Uma instalação vinculada a uma versão anterior continua com o corte. N6 registra a ausência de `X-Content-Type-Options` nos estáticos.
- O ambiente tem HTTP local e nenhum domínio público. Somente o ingress publica portas em loopback. As cargas usam a bridge interna isolada. O relay liga portas fixas, tem encaminhamento IPv4 desabilitado e transporta HTTP autenticado. A API usa `DEBUG=True` com relatórios sanitizados. Esses controles pertencem à demonstração local e não constituem prova de segurança de produção.
- Docker rootful está fora da validação. O Valkey ainda executa com privilégios elevados. A recuperação de documentos em `PROCESSING` segue as limitações históricas do reconciliador.
- E-mails ficam em `/tmp/clarus-demo-mail` dentro do contêiner da API e desaparecem quando ele é removido.

### Operação coordenada E4

Consulte o [runbook P6-E4](../../docs/bk-024-p6-e4.md). O primeiro up vincula
uma árvore capturada da versão e o ID da imagem; up de instalação vinculada
reutiliza esses artefatos. Uma instalação E2 sem vínculo de versão exige
upgrade explícito (`up --upgrade`), confirmação literal e backup da origem.
Em `prepared`, uma retomada exige o plano autenticado e igualdade dos
cinco volumes parados com o manifesto autorizado, incluindo o broker.
Se a origem tiver voltado a operar, o backup pode ter ficado desatualizado.
Com a origem parada, `cancel-upgrade` exige confirmação literal
`CANCEL-UPGRADE <projeto> <sha256 destino>` e prova de que o schema e o
histórico de migrations continuam na origem. O cancelamento registra o
plano e preserva o estado e o backup. Use o operador E2 aprovado no mesmo
checkout para voltar a operar, e um novo upgrade para obter novo backup e
autorização. Cancelamentos anteriores ficam em `cancelled_upgrades`.
Uma porta ocupada antes da transição mantém o plano em `prepared`. Em
`deploying` ou diante de estado ambíguo, o cancelamento é recusado; não
execute o operador E2 nessa fase. Consulte o runbook para os limites e a sequência completa.
Em uma instalação E2 legada, `status` pode gravar a captura E2 no diretório
de releases; na demonstração principal, observe D-E4-9.
O operador só atualiza instalações de origem E2. Depois do upgrade, a
instalação fica na versão de destino: não há upgrade sucessivo genérico. Essa
limitação é temporária (D-P7-05). Veja o plano em
[P7](../../docs/bk-024-p7.md#demonstração-principal).
Preserve o diretório de versões da instalação junto com as provas locais.
A atualização da demonstração principal exige autorização própria após os
ensaios descartáveis e a revisão independente.
