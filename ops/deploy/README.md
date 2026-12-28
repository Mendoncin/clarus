# Release e operação coordenada

## Preparação da release

`tools/ci/release.py build` aceita o SHA completo de um commit e gera
`operations.tar` e `manifest.json` em diretório novo. Forneça
`--repository <repositório>`, `--image sha256:<digest>`,
`--version <label>` e `--created <UTC>` com os
valores usados no build da imagem. O Git fornece os bytes e modos, o commit e
a árvore. O tar usa ordem, cabeçalhos e modos canônicos. O manifesto
identifica o contrato, os arquivos, as migrations e as imagens auxiliares.
O formato `clarus.release/2` inventaria o grafo efetivo da imagem OCI
identificada pelo RepoDigest, em contêiner sem rede e com filesystem somente
leitura. Inclui a identidade Django, o módulo e o hash de cada migration do
produto e de suas dependências. O empacotador também compara os arquivos de
migration do produto com o Git. O operador repete o inventário antes do
preflight e confere o estado do banco com o grafo completo.
`verify --manifest-sha256 <hash>` verifica os dois arquivos. A opção
`--extract <diretório-novo>` recusa destinos existentes e extrai apenas
arquivos regulares e caminhos autorizados. Uma extração incompleta permanece
reservada e deve ser segregada pelo operador depois de confirmar sua situação.

Obtenha o hash esperado do manifesto de um registro autorizado ou canal
autenticado independente da entrega. Os hashes verificam integridade. A
confiança na origem depende desse canal e da verificação da identidade que
autorizou a release. A futura distribuição usa o mesmo registry da imagem
com media type `application/vnd.clarus.operations.v1.tar` para o bundle.
A promoção comercial exige a imagem construída da integração autorizada
em `main`. O mecanismo local produz e verifica arquivos.

## Operador

Instale as entradas estáveis em `/opt/clarus-ops`, a unidade do systemd e a
configuração de host descrita em [Operação](../README.md). A extração
verificada de cada release fica no volume validado em
`/srv/clarus/deploy/releases/<sha256-do-manifesto>/ops/`. Execute como
operador do host, com os campos de `stack.env` carregados pelo mecanismo
administrativo confiável. O JSON de owner chega pelo stdin privado de C4.
A confirmação é lida no terminal de controle separado. Resposta incorreta,
EOF ou ausência desse terminal recusam a operação. O operador local valida a
imagem instalada pelo RepoDigest, labels, bytes das migrations e imagens
fixadas antes do preflight.

```text
deployment.py deploy <release> --manifest-sha256 <hash> --operation <id-hex-de-32>
deployment.py resume <release> --manifest-sha256 <hash>
deployment.py cancel <release> --manifest-sha256 <hash>
```

A confirmação literal usa `UPGRADE`, `RESUME` ou `CANCEL`, seguido do
ambiente e do digest OCI completo. O smoke externo faz parte da operação
confirmada e deve usar o alvo e as ações autorizados no preflight.

O plano privado é gravado com troca atômica e fsync de arquivo e diretório.
`stopping` registra a autorização antes do primeiro efeito sobre a stack.
`prepared` exige parada efetiva, contagens do broker, origem identificada
e a prova de backup associada à operação. O operador restaura somente o
broker durante a contagem TLS com LLEN, HLEN e ZCARD. A parada precisa ser
confirmada novamente. `deploying` fica persistido antes de migrations
forward como owner. Depois vêm grants, `verify_only`, `migrate --check`,
readiness, reconciliação dry-run e diagnóstico de recuperação. A subida
respeita broker/cache, worker, reconciliador, API e ingress. A conclusão
exige verificação interna, smoke e identificação dos seis contêineres.
O systemd pode assumir esses contêineres após a liberação da trava, se
confirmar as mesmas identidades e a saúde. Uma falha na transferência de
supervisão requer diagnóstico e nova partida explícita da unidade.

A parada confirma estado da unidade, resposta do Docker, ausência dos seis
serviços e de operações owner, e ausência de listeners locais em 80/443.
O operador fecha a stack sob a trava antes de solicitar a parada da unidade.
A invocação autorizada do systemd espera a trava até poder limpar ou até
comprovar que o operador já removeu os contêineres. Uma partida concorrente
recusada deixa intacta a operação que detém a trava. Se o daemon ficar
indisponível, ingress ou contêineres podem
permanecer ativos. `UNKNOWN` e parada incompleta impedem a transição e
migrations. Restaure o daemon quando autorizado e retome a partir de uma
nova prova de parada. Depois de seis partidas em duas horas, corrija a causa
e use `systemctl reset-failed` antes da partida autorizada. Iniciar só o
Docker depois de uma parada explícita do Docker é insuficiente.

## Canal de evidência

`/etc/clarus/deploy-evidence` é um executável local protegido de root,
configurado pelo operador autorizado. A interface recebe um nome de
verificação e JSON pelo stdin, e devolve apenas JSON. O adaptador de C6
recusa a ausência desse canal. Use os serviços simulados no laboratório.
A verificação em AWS, o catálogo de evidências autorizado e a identidade
externa que cria snapshots de RDS pertencem à Fase 4.

| Verificação | Resposta esperada |
|---|---|
| `preflight` | `rds`, `s3`, `secrets`, `certificates`, `compatibility`, `writers_controlled` verdadeiros e `origin_present` booleano. Verifique a matriz E4, compatibilidade de schema, mensagens, destino, espaço e escritores externos |
| `source` | `fingerprint` SHA-256 da origem parada. Identifique banco/ponto, estado lógico de dados e documentos, escritores autorizados e broker preservado. O sinal precisa mudar diante de alteração incompatível |
| `backup` | Prova estável com `identity`, `source`, `operation`, `database_point`, `document_inventory`, `evidence_sha256`, `verified_at`, `expires_at`, `verified=true` e `restorable=true`. Revalide a origem confiável, referência do snapshot, inventário e disponibilidade. As datas são ISO 8601 com fuso. A origem parada precisa corresponder à prova, com vínculos demonstrados |
| `revalidate-backup` | Em `deploying`, revalide a existência, integridade e elegibilidade dos artefatos da prova original. Recebe `schema` e `challenge` com nonce, hash da prova, ambiente, origem, operação, ponto, inventário, release e hash do schema. Devolva o mesmo `challenge` no campo `binding`, `available=true`, `integrity_verified=true`, `eligible=true`, `evidence_sha256`, `verified_at` e `expires_at` |
| `forward` | `compatible=true` somente após verificar continuidade da origem e compatibilidade da parte já aplicada ou de efeitos parciais. Recebe o estado das migrations junto com o plano |
| `cancel` | `compatible=true` somente com origem e schema compatíveis e liberação autorizada de sua retomada |
| `smoke` | `passed=true` depois do smoke externo expressamente autorizado para a release e origem pública da instalação |

A primeira instalação também precisa de um ponto de banco identificado,
inclusive se estiver vazio, e evidência da geração correspondente. Se o
criador do snapshot precisar atuar após a parada, registre o ID da operação
antes e retome enquanto o plano está em `stopping`, com a evidência
autorizada e a origem preservada. A VM usa as mesmas permissões de C4.

## Interrupção e cancelamento

Confirme o ambiente, volume, destino e plano antes de retomar. Em
`prepared` o backup precisa continuar disponível e corresponder à origem
e ao plano de migrations. Divergência ou expiração exige investigação e
outro plano de backup autorizado. O operador só aceita cancelamento antes de
`deploying`, com prova de compatibilidade e origem preservada. Ele
reinicia a origem qualificada pelo supervisor quando havia uma instalação.

Depois de `deploying`, o caminho implementado é a retomada explícita da
mesma release. Um erro de migration ou grants conserva o plano. Falha
do smoke, Ctrl-C, SIGHUP e SIGTERM durante a abertura ou o smoke acionam
a parada do ingress sob a trava. O Compose fecha o Caddy fora do grupo
do terminal. O operador confere os contêineres, os bindings do Docker e
as portas locais. O campo `ingress_stop` registra `stopped`,
`incomplete` ou `UNKNOWN`. Em caso de SIGKILL, perda do host ou perda
definitiva do daemon, a prova depende de nova inspeção quando houver
acesso. Com `deploying`, `resume` começa por outra parada comprovada.
A retomada verifica o progresso permitido das migrations, a evidência
original e a compatibilidade das alterações já aplicadas. Sem migrations
novas, o plano conserva a indicação de que escritores podem ter iniciado
em tentativas anteriores. O plano mantém
a referência exigida para recuperação. Retorno à imagem anterior no mesmo
schema exige autorização e qualificação próprias. Restore do banco exige
procedimento separado, ponto identificado e perda potencial declarada.

Após o smoke, `handoff` registra o bundle ativo e os seis contêineres.
O systemd adota os contêineres íntegros e saudáveis sob a mesma trava.
O operador grava `completed` após conferir, sob a trava, o bundle, os
digests, as identidades dos contêineres, a saúde e a invocação ativa da
unidade. Se houver interrupção, use `resume` com o mesmo manifesto e a
confirmação literal. O comando de retomada em `handoff` dispensa a
credencial do owner. A adoção exige os contêineres originais e o
destino autorizado. Um plano
legado de C6 em `completed` sem invocação registrada também aceita essa
retomada quando os seis contêineres registrados continuam íntegros.

Se a stack em `handoff` perdeu contêineres, execute `recover-handoff`
com o mesmo diretório de release e `--manifest-sha256`. Forneça o canal
privado do owner para a leitura do schema e a verificação de grants, e
digite `RECOVER-HANDOFF <ambiente> <digest da imagem>` no terminal.
O operador valida a instalação e confirma a credencial com uma consulta
somente de leitura no PostgreSQL, pelo mesmo canal privado e com TLS
`verify-full`. Credencial ausente, incompatível com o ambiente ou rejeitada
pelo banco encerra a operação antes de alterar o plano ou parar os serviços.
Com a sessão confirmada, o operador retira o registro de adoção antigo e
comprova a parada. Com ledger compatível e grants válidos, ele prepara
uma geração de runtime e volta a usar os volumes existentes. A abertura
do ingress depende da readiness e da saúde interna. O smoke externo
precede o novo registro de adoção e a confirmação pelo systemd.

Durante a reconstrução, a unidade recusa partida autônoma. Se houver
novo corte antes do smoke, repita `recover-handoff`. Com os novos
contêineres já registrados e íntegros, `resume` pode concluir a adoção.
Uma repetição de `recover-handoff` após `completed` confere a invocação
e as identidades sem gravar outro plano. Em caso de parada `UNKNOWN`,
schema ou grants incompatíveis, bundle ausente ou corrompido, ou destino
divergente, preserve o plano e inspecione antes de voltar a autorizar a
recuperação. Migrations, restauração e troca de release continuam a
exigir procedimentos separados.

#### Reparar grants durante uma recuperação parada

1. Se `recover-handoff` recusou após comprovar a parada, confira no plano
   protegido a fase `handoff`, o passo `handoff-recovery`, a prova `stopped`
   e o registro de adoção vazio. Confirme no diagnóstico protegido que há
   divergência de ACL coberta pela política de grants da release instalada.
2. Com autorização do responsável pelo ambiente, invoque o mesmo operador
   com `repair-handoff-grants`, o diretório da mesma release e o mesmo
   `--manifest-sha256`. Use o canal privado do owner e confirme no terminal
   `REPAIR-HANDOFF-GRANTS <ambiente> <digest da imagem>`. O comando confere
   release, ambiente, volume e configuração, mantém a trava operacional e
   revalida a parada da stack, do ingress e dos jobs de manutenção.
3. Com o ledger compatível e sem migrations pendentes, a ação executa a
   política de grants instalada como owner e a confere em modo de verificação.
   O plano permanece em `handoff`, com os serviços parados. Divergências de
   atributos, memberships ou ownership que a política recusa exigem decisão
   separada. Preserve o plano e as evidências nesse caso.
4. Solicite nova confirmação para `recover-handoff` da mesma release. Confira
   a adoção, a invocação do systemd, a saúde e os dados vinculados à operação.
   Se houver corte antes da retomada, confirme novamente o estado e a ACL.
   A ação de reparo pode ser repetida sob a mesma autorização explícita.

Pela D-F3C-R16, quando a prova original expira em `deploying`, retome com
`resume` para a mesma release. Depois de comprovar novamente a parada e o
schema, o operador solicita a revalidação da prova original ao canal de
evidências. Confira os dados e confirme a frase `REVALIDATE` com ambiente,
digest OCI, ID da operação e hash da revalidação. O plano registra a nova
autorização junto da prova original. Uma nova tentativa com prova original
expirada repete a verificação e a autorização. Se a prova não puder ser
revalidada, preserve o plano e acione o procedimento de recuperação explícita
com a coordenação e o responsável pelos artefatos originais. Um snapshot
posterior à migration não substitui essa prova.
