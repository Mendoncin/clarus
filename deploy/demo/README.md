# Demonstração local do Clarus

Ambiente local com duas instituições fictícias e um provider sintético. Não usa AWS, IA paga nem dados reais. Não serve para produção.

## Iniciar

Requisitos: Docker com Compose, Bash, Git, Python 3 e as portas 18080 e 18081 livres. Se o Docker do usuário for rootless, execute antes `export DOCKER_CONTEXT=rootless`.

```sh
deploy/demo/demo.sh up       # constrói, migra, cria os dados e inicia
deploy/demo/demo.sh status
deploy/demo/demo.sh verify   # calibração, isolamento e respostas HTTP
deploy/demo/demo.sh down     # para e preserva os dados
```

`up` pode ser repetido. O bootstrap mantém as etapas já registradas e preserva edições e exclusões manuais. O PostgreSQL serializa a carga por banco e o volume de estado protege o arquivo de progresso durante a operação. Uma segunda execução aguarda até 45 segundos por exclusividade. Em caso de interrupção, execute `up` novamente para retomar.

Para atualizar uma demo que ainda usa a rede anterior, execute `down` seguido de `up`. A troca refaz os contêineres e as redes. Preserve as opções padrão do `down` e o diretório de credenciais para reutilizar os cinco volumes.

| Endereço | Conteúdo |
| --- | --- |
| <http://localhost:18080/login/> | Login, Chat e Painel |
| <http://localhost:18080/admin/> | Django Admin |
| <http://localhost:18081/> | Sites externos fictícios com o Widget |

Use `localhost`. O endereço `127.0.0.1` é recusado pelo Clarus, e nele o Widget fica bloqueado.

## Credenciais

O primeiro `up` gera senhas aleatórias em `~/.local/state/clarus-demo/` (ou em `CLARUS_DEMO_HOME`), com acesso só do usuário local:

```sh
cat ~/.local/state/clarus-demo/credentials.txt
```

Guarde também `demo.env`: sem ele, os volumes existentes ficam inacessíveis. O arquivo mostra as senhas iniciais e não acompanha trocas posteriores.

| Conta | Papel |
| --- | --- |
| `admin@universidade.example`, `admin@empresa.example` | Administração da instituição |
| `member@universidade.example`, `member@empresa.example` | Membro, só com o Chat |
| `operador@demo.example` | Django Admin, sem instituição |

## Roteiro

1. Entre como `admin@universidade.example`. No Chat, pergunte "Qual é o horário de atendimento?". A resposta cita 8h às 20h e mostra a fonte.
2. Pergunte "A biblioteca abre aos sábados?". Não há informação suficiente.
3. No Painel, em Documentos, envie `deploy/demo/documents/upload/universidade-biblioteca.txt`. Use o botão de atualizar até aparecer "Pronto" e repita a pergunta.
4. Avalie uma resposta, reabra a conversa e veja a avaliação em Feedbacks.
5. Pergunte "Quantos dias de férias eu tenho?". A Universidade não conhece os documentos da Empresa.
6. Entre como `admin@empresa.example`. A pergunta do passo 1 agora cita 9h às 17h, e a do passo 5 é respondida.
7. Abra <http://localhost:18081/> e use o Widget de cada instituição.

**Criar assistentes:** o Painel edita assistentes, mas não tem tela para criá-los. Entre no Django Admin como operador, abra Assistants e adicione um, escolhendo a instituição. Para usar o Widget nele, habilite-o e informe a origem `http://localhost:18081`. A página externa mostra só os assistentes iniciais.

## Limites

- **As respostas não vêm de uma IA.** O provider compara palavras e uma pequena lista de sinônimos, e cita uma linha do documento. Toda resposta gerada começa com "[Resposta sintética da demonstração, sem IA real]". Ele não mostra a qualidade semântica de um LLM.
- Paráfrases fora da lista falham. Exemplo conhecido: "Quantos dias por semana posso trabalhar de casa?" não encontra a política de trabalho remoto.
- Textos longos ou de outros assuntos são encontrados com menos precisão. Prefira arquivos curtos, como os de `documents/upload/`.
- As métricas de Analytics bloqueadas por governança continuam bloqueadas.
- Os limites de uso reais continuam ativos, como 10 mensagens por minuto no Chat e 5 logins por minuto.
- A API mantém `DEBUG=True` no ambiente local. As respostas de erro técnico da demo exibem mensagens fixas, sem dados da requisição, settings, valores de exceções ou variáveis locais.
- Somente `ingress` publica as portas em loopback. API, página externa, worker, reconciliador, PostgreSQL, broker e cache participam apenas da bridge interna em modo `isolated`. O relay escuta na interface `browser` e liga portas fixas aos dois serviços HTTP na bridge interna. Ele transporta HTTP, inclusive requisições autenticadas, sem registrar conteúdo ou receber credenciais dos serviços. O Compose desabilita o encaminhamento IPv4 no namespace do próprio relay (`net.ipv4.ip_forward=0`).
- E-mails não são enviados. Ficam em `/tmp/clarus-demo-mail` no container da API e somem com ele.

## Verificação no navegador

Exige Node 22 ou mais novo e Chrome ou Chromium. Acrescenta documentos, conversas e um assistente aos dados da demo.

```sh
CLARUS_BROWSER=/usr/bin/google-chrome node deploy/demo/browser_check.mjs
```

`verify` e este teste usam os nomes e senhas iniciais. Falham se eles forem alterados.


## Provas de remediação E1

Execute estes testes exclusivamente em um projeto Compose descartável com nome `clarus-demo-test-<id>`, portas distintas, volumes próprios e arquivo de credenciais sintéticas fora do repositório. Os controles de rede foram verificados no Docker Engine rootless 29.10.1 e Compose 5.8.1. Use `DEMO_API_PORT` e `DEMO_HOST_PAGE_PORT` no ambiente do Compose e do teste de navegador para as portas do projeto. O `demo.sh` continua operando o projeto original.

- `python3 deploy/demo/tests/egress_check.py --project "$project" --lan "$TEST_LAN_IP"` exige um IP IPv4 do host e resolução externa disponível no host. O controle positivo confirma SYN, conexão TCP e UDP no observador descartável fora da bridge interna. A ausência de observador, listener LAN ou DNS de controle falha o teste. A prova verifica as sete cargas, o DNS interno, o gateway do frontend, outra rede Docker, o IP direto da LAN e as tentativas de encaminhamento a um destino arbitrário. Para B3, o mesmo teste verifica o sysctl efetivo e as interfaces IPv6. Ele usa `nsenter` e `ip` no host rootless para preparar rotas IPv4 temporárias apenas entre os namespaces descartáveis e um observador sintético. Os clientes usam sockets convencionais nos namespaces de broker e cache, com UID 0 e `CAP_NET_RAW` efetiva. O teste falha se a sonda ou os controles positivos não puderem ser executados.
- `python3 deploy/demo/tests/http_check.py --project "$project" --port "$DEMO_API_PORT" --env-file "$fixture_env"` usa credenciais identificáveis com prefixo `e1fixture`. Para criar os erros controlados, adicione em um override descartável da API um comando Gunicorn com `fixtures:application`, `PYTHONPATH=/opt/clarus-demo/tests:/opt/clarus-demo:/app` e `CLARUS_E1_FIXTURE=disposable-synthetic`. O fixture recusa as portas da demo original. Recrie a API com o Compose normal depois do ensaio.
- `python3 deploy/demo/tests/bootstrap_check.py --project "$project" --env-file "$fixture_env" --scenario pair` exige a base nova já migrada, grants aplicados, volume de estado inicializado e API ativa. Use uma segunda base nova para `--scenario crash`. No ambiente desse segundo ensaio, execute `--scenario session-loss` para o teste de timeout e sessão interrompida e depois `--scenario preserve` para verificar as modificações manuais.

A remediação cobre B1, B2, B3 e N1. A redução de capabilities do Valkey fica como hardening separado. Alterar o usuário requer validar inicialização e propriedade dos dados AOF em volumes preexistentes. Permanecem documentados N2, token administrativo retido após SIGKILL, N3, traceback diante de base recriada com o volume de estado antigo, N4, respostas que mostram apenas títulos em parte do holdout, N5, saudação cortada no Widget, e N6, ausência de `X-Content-Type-Options` nos estáticos.
