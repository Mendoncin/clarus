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
mesma release. Um erro de migration ou grants conserva o plano. Uma falha
do smoke, SIGHUP ou SIGTERM após a abertura acionam a parada do ingress.
Uma queda abrupta depois de abrir o
ingress pode deixar o destino atendendo até a próxima parada confirmada.
A retomada verifica o progresso permitido das migrations, a evidência
original e a compatibilidade das alterações já aplicadas. Sem migrations
novas, o plano conserva a indicação de que escritores podem ter iniciado
em tentativas anteriores. O plano mantém
a referência exigida para recuperação. Retorno à imagem anterior no mesmo
schema exige autorização e qualificação próprias. Restore do banco exige
procedimento separado, ponto identificado e perda potencial declarada.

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
