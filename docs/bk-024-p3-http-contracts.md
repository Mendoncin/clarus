# BK-024 Fase 2 P3 — Hosts, Origins e contratos de fontes

O P3 parte de `c798374450fc484505616d08edb77128a05a3954` na branch
`feat/bk-024-deploy-infrastructure`. D38 configura o runtime Django e
D40 estabelece o candidato `clarus.capture-source/bk-024/2`.
A revisão independente considerou D38 conforme e pediu mudanças na
completude da captura D40. A remediação mantém esse recorte.

## Política de produção D38

| Configuração | Política |
| --- | --- |
| `DJANGO_ALLOWED_HOSTS` | CSV obrigatório de hosts exatos. Aceita DNS ASCII, incluindo nomes IDNA fornecidos como A-label, IPv4 decimal canônico e IPv6 entre colchetes. Normaliza caixa e IPv6 e elimina duplicatas. Entradas vazias, curingas, portas, ponto final de DNS, URLs, whitespace interno, controles e IPv4 ambíguo causam erro no startup. O Django continua validando o `Host` recebido e separando a porta do request. |
| `CLARUS_PUBLIC_BASE_URL` | Origem HTTPS obrigatória, com host da allowlist. O parser aceita uma barra final opcional e a remove. A porta é omitida se for 443. Portas explícitas de 1 a 65535 são aceitas em decimal canônico. Paths, credenciais, query, fragmento, autoridade ambígua e esquemas diferentes de HTTPS causam erro. Links de convite usam a origem canônica. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Lista vazia é suficiente quando a origem do navegador corresponde ao esquema, Host e porta que o Django reconhece no request. Uma lista explícita só pode conter a origem pública canônica. O parser rejeita paths, barra final, curingas e origens externas, inclusive outro host da allowlist. |
| `USE_X_FORWARDED_HOST` e `USE_X_FORWARDED_PORT` | Ambos são `False`. Tentativas explícitas de habilitar os flags, com ou sem prefixo `DJANGO_`, causam erro. |
| `CLARUS_NUM_PROXIES` e `SECURE_PROXY_SSL_HEADER` | Em modo direto, o contador é zero e o header de protocolo fica desabilitado. Em modo proxy, um contador positivo exige `CLARUS_TRUST_PROXY_SSL_HEADER=true` e vice-versa. O único valor confiado pelo Django é `https` em `HTTP_X_FORWARDED_PROTO`. A configuração existente do Gunicorn desabilita sua confiança em peers de forwarding na execução padrão. |
| HTTPS e cookies | `SECURE_SSL_REDIRECT` e HSTS continuam controles explícitos do deploy. Se o redirect da aplicação estiver desabilitado, o ingress deve impor HTTPS. Cookies de sessão e CSRF são `Secure` e `SameSite=Lax`. A sessão também é `HttpOnly`. |
| D29 | GET e HEAD usam a exceção de Host apenas no path exato `/health/`. O middleware atende antes de redirecionar para HTTPS. Os outros métodos precisam de Host válido e recebem 405 na rota. |
| Migrations | O perfil `CLARUS_PROCESS_ROLE=migrate` continua operacional com seu conjunto de variáveis PostgreSQL e secret. As exigências de host e origem pertencem ao runtime. O perfil continua impedido de carregar os entrypoints WSGI, ASGI e de worker. |

O proxy ou a cadeia confiável deve remover os headers de forwarding enviados
pelo cliente e definir os próprios valores de protocolo e endereço. Restrinja a
conexão à aplicação para impedir acesso direto que contorne o proxy. A contagem
de hops informa o cálculo de endereço para DRF e throttles. A origem do
header precisa ser garantida pela rede e pelo proxy. O teste local usa requests
sintéticos e cobre a interpretação do Django. A configuração futura do ALB
exige verificação no ambiente de destino.
[Segurança de Host no Django](https://docs.djangoproject.com/en/6.1/topics/security/#host-header-validation)
· [Settings do Django](https://docs.djangoproject.com/en/6.1/ref/settings/)

### CSRF e reconhecimento de HTTPS

Em métodos inseguros com `Origin`, o Django compara esse header à origem
formada pelo Host do request e pelo esquema indicado por `request.is_secure()`.
Em HTTPS sem `Origin`, faz a verificação estrita de `Referer`. A verificação
do token CSRF continua obrigatória nos fluxos protegidos. A URL pública
configurada para os convites fornece a origem dos links que o Clarus gera.
O esquema do request vem do WSGI ou do header de protocolo confiado.
[Proteção CSRF no Django](https://docs.djangoproject.com/en/6.1/ref/csrf/)

- Com TLS direto no processo que serve WSGI, o servidor informa o esquema
  HTTPS da conexão. Use o modo direto da D38, com proxy desabilitado.
- Com TLS terminado em proxy confiável, o salto até Gunicorn pode ser HTTP.
  O proxy remove as versões de `X-Forwarded-Proto` fornecidas pelo cliente e
  sobrescreve o header com o protocolo que observou. No modo proxy da D38,
  o Django usa esse valor para reconhecer HTTPS. O acesso direto ao processo
  precisa ficar restrito aos peers confiáveis.
- Com HTTP direto no Gunicorn e confiança em proxy desabilitada, o Django vê
  HTTP. A configuração padrão do Gunicorn neste projeto desabilita a
  confiança nos peers de forwarding. Quando `SECURE_SSL_REDIRECT=true`,
  o middleware redireciona as rotas comuns para HTTPS, mantendo a exceção
  D29. Sem o redirecionamento, a origem esperada pelo Django usa `http`.
  Nesse cenário, um `Origin: https://…` de um navegador não corresponde à
  origem same-origin esperada. Corrija o caminho de transporte ou o
  reconhecimento do esquema antes de enviar tráfego de produção.

[Configurações de protocolo do Gunicorn](https://gunicorn.org/reference/settings/#forwarded-allow-ips)

### Widget, Chat e Integração

O loader calcula a origem a partir de `document.currentScript.src` e
carrega o iframe na origem do Clarus. Os endpoints usados no iframe são
relativos, com `credentials: "omit"`. O CSP do iframe limita
`connect-src` à própria origem e `frame-ancestors` às origens do Assistant
publicado. O navegador aplica essa política de incorporação. O Chat usa
`frame-ancestors 'none'` e `X-Frame-Options: DENY`.

A integração troca uma credencial institucional por uma sessão e acessa
a API autenticada server-to-server. O campo `allowed_origins` da integração
é uma regra da integração. As respostas testadas de Widget, Chat e
Integração, incluindo preflights, não concederam CORS. A distribuição
dos assets do Widget continua na origem do Clarus.

## Sucessão D40

| Contrato | Identidade e verificação |
| --- | --- |
| BK-020 | Produtores históricos verificados nas referências fixadas pelo guard existente. |
| BK-021, BK-022 e BK-023 | Inventários históricos verificados nos commits definidos pelo verificador. |
| BK-024/1 | SHA-256 `6d0ba7c863da98121a27119b9c43157d6d5ab1d2a319e10693dcc307f11e1ec9`. Passa em `31cf4222168a8f915c96e441c38ef769bcdfc7da` e rejeita a árvore do P3 pelo blob de `production.py`. |
| BK-024/2 | SHA-256 `8353d7a1cda4c0a55a8885495de30edcd6f6be6d2747919d4f057f6ce52f1e97`, no manifesto UTF-8 com LF. Passa na árvore corrente do candidato P3. |

O sucessor remediado protege **189 arquivos** e registra **60 referências
dinâmicas internas**. A remediação acrescentou 19 raízes Python, 10
dependências transitivas e dois arquivos protegidos por hash ao candidato de
158 arquivos, que tinha SHA-256
`fad7081beb550e503714fff991a56cad4187342bfb71585e168627c8a5b00275`.
Todos os blobs já protegidos pelo candidato anterior preservaram seus
hashes nesta rodada.
[Manifesto /2](../backend/tests/fixtures/bk024_capture_v2.json)
· [Verificador /2](../backend/tests/bk024_capture_v2_contract.py)
· [Análise de referências dinâmicas](../backend/tests/bk024_dynamic_sources.py)

### Raízes acrescentadas na remediação

| Carregamento | Raízes, relativas a `backend/` |
| --- | --- |
| URLconfs por `include()` | `apps/assistants/urls.py`, `apps/conversations/urls.py`, `apps/documents/urls.py`, `apps/institutions/urls.py` |
| AppConfig por `INSTALLED_APPS` | `apps/accounts/apps.py`, `apps/assistants/apps.py`, `apps/conversations/apps.py`, `apps/documents/apps.py`, `apps/institutions/apps.py`, `apps/integrations/apps.py`, `apps/web/apps.py`, `apps/widget/apps.py` |
| Admin customizado e descoberta de Admins | `config/admin_apps.py`, `apps/assistants/admin.py`, `apps/documents/admin.py`, `apps/institutions/admin.py` |
| DRF, Celery e entrypoint `manage.py` | `config/pagination.py`, `config/tasks.py`, `config/settings/development.py` |

As dependências transitivas acrescentadas são
`apps/assistants/{forms,serializers,views}.py` e
`apps/institutions/{cohort_api,cohort_contributions,cohort_legacy,cohort_reporting,ledger_integrity,publication_journal,summary}.py`.

O `Dockerfile` entrou como arquivo explícito por selecionar os settings de
produção, copiar os módulos e definir o comando Gunicorn. O
`deploy/local_settings.py` também entrou por hash e é o override sintético
montado pelo Compose. Ambos ficam fora da análise AST dos módulos Python do
backend. O Dockerfile continua usando o helper `deploy/static_build.py`
somente no estágio de coleta de assets.

### Completude dinâmica e limites

O verificador usa AST nos sites efetivos de carregamento. Valida as
referências internas de `ROOT_URLCONF` e `include()`, `INSTALLED_APPS`,
middleware, settings dos entrypoints, paginação e configurações
importáveis de DRF, drf-spectacular, backends e logging. Também cobre
`AppConfig.default_site`, os hooks `ready()`, a descoberta por convenção
de `models.py`, `admin.py` e `tasks.py` nos apps instalados, `CELERY_IMPORTS`,
`autodiscover_tasks()`, o processo `python -m config.readiness` e os
imports literais nos pontos `import_module`, `import_string` e
`__import__`. Os hooks `ready()` recebem uma assinatura da fonte
normalizada em LF para detectar mudanças de sinais mesmo quando o hash do
arquivo chamador é recalculado.

O módulo ou símbolo interno precisa existir na fonte e pertencer à
closure protegida. A lista de referências também precisa coincidir com
o manifesto. Mutações retiram um URLconf da closure, removem uma rota,
substituem o Admin customizado, alteram o registro de sinais, adicionam
imports dinâmicos e simulam módulos novos descobertos por convenção.
Os testes recalculam o hash do arquivo modificado em memória onde isso
é necessário para isolar a prova de completude.

O único caso especial de `include()` com objeto é
`include(router.urls)` em `apps/accounts/urls.py`, que recebe padrões
construídos pelo `SimpleRouter` cuja declaração o verificador confere.
Nomes de rotas, nomes usados apenas
na telemetria e labels de modelos são dados de registro. Seus arquivos
com código executável seguem protegidos pelo fechamento estático ou pela
descoberta de módulos. Pacotes de terceiros, migrations carregadas pelo
executor, comandos administrativos fora das raízes históricas, todos os
assets fora da seleção do Widget e ferramentas de build ficam fora do
inventário específico de segurança do P3. Novas formas de carregamento
precisam de revisão explícita do verificador. O controle não executa
Python da aplicação para adivinhar destinos calculados em runtime.

O inventário normaliza CRLF para LF antes da verificação, preservando a
semântica dos verificadores anteriores. Os testes rejeitam mutação de
conteúdo, arquivo protegido ausente, import acrescentado, dependência
nova ausente, digest adulterado e versão incorreta. A prova de alteração
da closure usa uma cópia em memória com o digest do importador atualizado
para alcançar a comparação de inventários.

```bash
PYTHONPATH=backend python -m tests.verify_bk022_sources --historical-only
PYTHONPATH=backend python -m tests.verify_bk022_sources --current bk024
```

`--historical-only` confirma as referências aprovadas e informa que não
verificou a árvore de trabalho. `--current bk024` também confere o /2
corrente. R1 executa os dois contratos BK-024 e o verificador. Os jobs de
CI conservam histórico Git completo e usam a mesma seleção.

O /2 permanece candidato até o aceite independente e a gravação dos
commits locais da revisão final. Registre o commit aprovado como referência
histórica e congele o manifesto. Pacotes posteriores que alterarem a
closure precisam criar um sucessor formal, com justificativa e
rastreabilidade. O /2 aprovado não pode ser repinado.

## Verificação local anterior à remediação

| Prova | Resultado |
| --- | --- |
| Startup WSGI | Casos inválidos independentes falharam com `ImproperlyConfigured` do parâmetro esperado, antes de carregar o serviço. Os controles positivos incluíram DNS, IPv4, IPv6, normalização de portas e o modo de proxy explícito. |
| Host e D29 no Gunicorn | GET de liveness com Host externo retornou 200, HEAD retornou 200 com zero bytes de corpo e ambos ficaram sem `Location` ou reflexo do Host. POST com Host externo retornou 400. Chat, API, Widget, Admin e `/health` sem barra também retornaram 400. `X-Forwarded-Host` não substituiu o Host. O protocolo confiável distinguiu os paths HTTPS dos redirects HTTP. |
| CSRF e autenticação | Origin externa e Referer externo em requests HTTPS com sessão autenticada, Host válido e token CSRF válido retornaram 403 por seus respectivos motivos. Controles com Origin e Referer próprios retornaram 201. Login, Admin, ativação de convite e acesso ao Chat passaram. |
| Widget e Integração | Chromium confirmou o loader, iframe funcional na página autorizada e bloqueio CSP na página externa, com RAG sintético. O teste HTTP com as políticas de produção confirmou CSP, sessão Widget sem credencial de browser, preflights sem concessão CORS e integração autenticada server-to-server. |
| Runtime Compose | A imagem Clarus do P3 passou no bootstrap, nas 55 migrations e grants explícitos, readiness, documento processado por Celery e RAG com fonte. PostgreSQL 18.7 e pgvector 0.8.6 vieram da imagem de referência aprovada no P2. |
| Regressões direcionadas | 620 testes passaram, incluindo 64 de D38 e 11 de runtime/D29. O marcador padrão excluiu um teste de integração. |
| R1 | 102 testes Python, verificador de fontes e 224 testes JavaScript aprovados. |
| R2 e R3 | Em serviços descartáveis do perfil histórico com PostgreSQL 18.6 e pgvector 0.8.7, passaram 209 de R2, 43 sistêmicos e 4 históricos de R3. |
| Django e Ruff | `manage.py check --deploy --fail-level WARNING` passou sem issues com secret, HTTPS, redirecionamento e HSTS sintéticos. Ruff e a verificação de formatação passaram na árvore inteira. |

O Chromium usou origens loopback para exercitar a incorporação real. As
provas em HTTPS foram feitas com o cliente Django e o Gunicorn isolado,
sem provisionar TLS. O smoke Compose configurou a origem sintética
`https://clarus.local` para o startup e continuou atendendo o teste local
HTTP. A rodada acionou os mesmos comandos R1 e de contratos usados pelos
workflows. A execução no GitHub Actions ainda depende de rodar os jobs
no repositório hospedado.

Logs e JUnit ficaram em diretório temporário externo. Os contêineres,
volumes e redes descartáveis foram removidos. O inventário Docker anterior
coincidiu após a limpeza, e as portas loopback do fixture de Chromium
foram liberadas.

## Verificação da remediação

As regressões direcionadas passaram novamente, com **620 testes aprovados**
e um caso de integração fora da seleção. Isso cobre os 64 testes de D38,
Admin, autenticação, convites, rotas, Widget, Chat, Integração e runtime
D29. Os 35 testes do /2 passaram, assim como o
`manage.py check --deploy --fail-level WARNING`, o Ruff e a formatação.
A reexecução local do R1 com Node 24.14.0 aprovou 129 testes Python,
224 JavaScript e o verificador de fontes.
A verificação de fontes confirmou os contratos históricos, o /1 no
commit imutável e a aceitação da árvore corrente pelo /2. O diff da
rodada confirmou que o código de runtime, o Dockerfile,
o Compose e a imagem usada no P3 permaneceram idênticos. R2, R3 e o smoke
completo pertencem à validação anterior. A remediação não os repetiu
porque alterou o verificador, os testes de contrato e a documentação.

## Arquivos do P3

| Área | Arquivos |
| --- | --- |
| Runtime e operação | `backend/config/settings/production.py`, `backend/config/settings/production_http.py`, `compose.yaml`, `.env.example` |
| Contratos e CI | `backend/tests/bk024_capture_v2_contract.py`, `backend/tests/bk024_dynamic_sources.py`, `backend/tests/fixtures/bk024_capture_v2.json`, `backend/tests/test_bk024_capture_v2_contract.py`, `backend/tests/test_bk024_capture_contract.py`, `backend/tests/verify_bk022_sources.py`, `backend/tests/systemic_profiles.py`, `.github/workflows/bk022-contracts.yml`, `.github/workflows/bk023-systemic.yml` |
| Testes e configuração sintética | `backend/tests/conftest.py`, `backend/tests/test_production_http.py`, `backend/tests/test_api_settings.py`, `backend/tests/test_deploy_runtime.py`, `backend/tests/test_embeddings.py`, `backend/tests/test_jobs.py`, `backend/tests/test_observability_foundation.py`, `backend/tests/test_security_admin.py`, `backend/tests/test_security_deployment.py`, `backend/tests/test_web.py` |
| Documentação | `docs/security.md`, `docs/bk-024-p3-http-contracts.md` |

## Findings herdados

| Item | Encaminhamento |
| --- | --- |
| P1 F-02 e N-01/N-02 | Drift de grants sem registro e documentação operacional seguem para P6. |
| P1 F-03 | Verificar cobertura de grants antes de uma migration que crie tabelas. |
| P1 F-04 | Tratar a role legada de volumes convertidos na preparação do PostgreSQL gerenciado. |
| P2-F01 | IVFFlat em pgvector 0.8.6 requer versão corrigida ou aceite formal do risco antes de produção. |
| P2-F02 | A divergência da agregação paralela de `avg(vector)` continua registrada. |
| P2-N01/N02/N03 | Reprodutibilidade do build, fonte oficial do pareamento RDS indicada pela coordenação e housekeeping dos temporários seguem abertos. |
| P3-N02 | Mensagem do Gunicorn pendente, fora da remediação. |
| P3-N03 | Normalização de `/health%2F` pendente, fora da remediação. |

A referência PostgreSQL do P2 foi usada pelo smoke Compose por digest.
AWS, TLS, proxy real e P4 permanecem fora da rodada.

Na auditoria independente, verifique novamente as referências históricas
e a árvore corrente, execute a matriz de Host, liveness e CSRF em
ambiente sintético e confirme o Widget em Chromium. Revise as regras
de forwarding e a restrição de acesso direto quando houver ingress
implantado. Após o aceite do P3, registre a referência histórica do /2.
