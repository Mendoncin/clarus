# Administração e operação institucional — BK-018

`/admin/` continua sendo a ferramenta global dos operadores internos Clarus.
`/painel/` é exclusivo de administradores institucionais ativos (`role=admin`)
com Instituição ativa. Membros não administram; administradores institucionais
não são Django staff. Não há troca de instituição nem acesso global pelo painel.
O link **Painel** no Chat é uma conveniência; a autorização é feita no servidor.

## Utilização do painel

Entre pelo login habitual, abra **Painel** e use Visão geral, Documentos,
Assistentes, Usuários, Feedbacks ou Analytics. Os controles funcionam com sessão Django,
CSRF, Templates, ES Modules e CSS próprio, sem build ou serviços de frontend.
Use os botões **Atualizar** para consultar o estado confirmado no servidor.
Não há polling, tentativas automáticas de escrita ou monitoramento da infraestrutura.
Depois de timeout/falha incerta, atualize e confira o resultado antes de repetir.

### Indicadores e privacidade

`GET /api/institution/summary/` deriva todas as consultas de
`request.user.institution_id`, sem cache, parâmetros de instituição ou relatórios
persistidos. Documentos, Assistentes e Integrações usam o estado atual.
Feedback positivo/negativo/total usa `Feedback.created_at` nos últimos 30 dias
móveis. Mudanças posteriores de avaliação afetam o resultado atual desse grupo.

O resumo operacional não disponibiliza estatísticas de conversas individuais
ou de atividade dos usuários. Esse endpoint não consulta Conversas nem Messages e não
retorna contagens, períodos, recortes por Assistente/canal, usuários ativos,
última atividade ou proxies derivados dessas atividades. O campo `conversations`
(incluindo `policy`, `window_start`, `window_end`, `chat`, `widget`, `integration`,
`count` e `disclosure`) foi removido da API. Não há limiar de divulgação substituto.
A contagem mensal anteriormente divulgada permitia subtração da atividade conhecida
de quatro contas para inferir a de uma quinta; ela deixou de estar disponível.
Clientes devem remover a dependência desse campo no resumo. A decisão posterior
de produto permite agregados exatos somente no Analytics v2, com risco residual
aceito; não restaura esse campo no resumo nem acesso a registros privados.

Indicadores operacionais atuais:

- Assistentes e Integrações: `total`, `active`, `inactive`.
- Documentos: `total`, `pending`, `processing`, `ready`, `failed`,
  `pending_without_file`, `ready_without_chunks`, `potentially_stuck`.
- Feedback: `feedback_30_days` positivo/negativo/total, conforme o contrato
  institucional autorizado existente; não é apresentado como volume de Conversas.
- Atenção operacional limitada e `stuck_after_minutes`.

Nenhum dono, ID de Conversa/Message, pergunta, resposta, snapshot de fonte,
WidgetSession, identidade externa ou metadata é retornado. Cada usuário continua
acessando seu próprio histórico pelo Chat; administradores não recebem override.

### Atenção operacional

A lista contém no máximo dez recursos: Documentos mais antigos primeiro,
seguidos de Assistentes e Integrações quando houver espaço. Os totais continuam
mostrando os estados mesmo quando a lista atingiu seu limite.

| `reason` | Significado e ação |
| --- | --- |
| `processing_failed` | Conferir erro seguro e arquivo; reprocessar deliberadamente se adequado. |
| `pending_without_file` | Enviar arquivo no Documento já criado. |
| `potentially_stuck` | Processing sem atualização há mais de `CLARUS_DOCUMENT_STUCK_MINUTES` (30 por padrão); atualizar antes de decidir reiniciar. |
| `ready_without_chunks` | Documento pronto, mas sem trechos indexados. Atualizar e solicitar apoio se persistir; reprocessamento não garante correção. |
| `assistant_inactive` | Conferir e ativar o Assistente somente se autorizado. |
| `integration_inactive` | Conferir com o responsável pela integração; este painel não altera credenciais. |

Widget não publicado é configuração normal, sem alerta nem contador de falha.
O formulário mostra “Widget não publicado”/“Widget publicado”, atividade do
Assistente, origens permitidas e demais configurações autorizadas. Publicação
continua opt-in e independente de `is_active`.

Os timestamps de atenção são `updated_at` dos recursos operacionais, nunca
atividade individual de Conversa. O alerta de processamento é uma heurística,
não prova de falha, estado exato da fila ou diagnóstico Celery. Não há
observabilidade de Redis, PostgreSQL, OpenAI, infraestrutura ou cobrança.

## Documentos

A lista paginada preserva a paginação padrão (20; máximo 100) e a ordenação por
ID. Filtros `status=pending|processing|ready|failed` e `assistant=<ID positivo de
64 bits>` podem ser combinados dentro da Instituição. Status/IDs inválidos
retornam 400; Assistente de outra instituição não produz resultados.

A criação é explícita em duas etapas: metadados (`POST /api/documents/`) e
arquivo multipart (`POST /api/documents/{id}/file/`). Se o upload falhar, o
Documento fica preservado. Atualize e use **Enviar arquivo** no registro
pendente sem arquivo; não crie uma cópia para contornar o erro. Só PENDING sem
arquivo permite upload. PDF, DOCX e TXT seguem a validação existente (20 MB).
O upload pode publicar processamento assíncrono.

Download usa apenas o endpoint autorizado `/api/documents/{id}/file/`; nunca
URLs de storage. Não há substituição binária atômica: para outro arquivo, crie
outro Documento e avalie a exclusão do anterior.

Estados: PENDING aguarda processamento/arquivo; PROCESSING indica trabalho em
andamento; READY indica extração concluída, **não** comprova indexação; FAILED
indica falha. Erros conhecidos são traduzidos em pt-BR (`corrupted_file`,
`encrypted_file`, `invalid_encoding`, `unsupported_format`, `no_extractable_text`,
`file_missing`, `storage_unavailable`, `internal_error`); códigos desconhecidos
recebem mensagem genérica. Conteúdo extraído, paths e stack traces não são exibidos.

**Processar/reprocessar** usa o POST existente e respeita HTTP 202. Para READY,
a confirmação avisa da remoção temporária dos resultados durante a reconstrução.
Para PROCESSING, avisa que o trabalho pode ainda estar em andamento. Não há
reparo automático nem garantia de que reprocessar resolva indexação.
Excluir exige confirmação e remove fisicamente metadados, arquivo e chunks
associados conforme o ciclo de vida existente; não existe soft delete.

## Assistentes

O painel edita apenas Assistentes já provisionados: `name`, `description`,
`is_active`, `system_prompt`, `widget_enabled`, `widget_allowed_origins`,
`widget_primary_color` e `widget_greeting`. Não oferece criação/exclusão.
O prompt é texto, preserva whitespace e não recebe limite especulativo novo.
Configurações excepcionalmente extensas merecem avaliação de produto separada.

Ativação não publica o Widget. `widget_enabled=true` é uma decisão explícita de
publicação e pode disponibilizar a base configurada e nomes de documentos-fonte
a visitantes anônimos. Revise o conhecimento e as origens permitidas (uma por
linha); a validação de segurança permanece no backend.

**Compatibilidade — mudança intencional e potencialmente incompatível em BK-018:** admins recebem a configuração;
membros recebem apenas ID, public_id, nome, descrição, is_active e timestamps.
`system_prompt` e configurações administrativas de Widget não são expostos a
membros. A seleção no Chat, escritas administrativas e configuração pública
independente do Widget e o protocolo IntegrationSession permanecem compatíveis.
Clientes que antes liam `system_prompt`, `widget_enabled`,
`widget_allowed_origins`, `widget_primary_color` ou `widget_greeting` com
credenciais de membro devem usar uma conta de administrador institucional já
apropriadamente autorizada para configuração ou uma superfície de integração
aprovada para seu caso de uso. Não promova membros para contornar a restrição.
Não existe endpoint alternativo de leitura desses campos para membros.

## Usuários e convites por e-mail

`/api/institution/users/` oferece GET/POST; `/{id}/` oferece GET/PATCH. Sem DELETE.
Criação aceita exatamente `email, first_name, last_name, role`; nomes são opcionais
e o papel padrão documentado é `member`. PATCH aceita exatamente
`first_name, last_name, role, is_active`. E-mail não pode ser reatribuído.
Campos de autoridade, senha, instituição e campos desconhecidos retornam 400.
Leitura: apenas `id, email, first_name, last_name, role, is_active, last_login,
date_joined`. Criação retorna `{user, invitation:{status, detail}}`.

A conta nasce ativa com senha inutilizável, staff/superuser falsos e instituição
derivada do admin. O serviço dedicado emite convite por Django MAILERS; não usa
PasswordResetView, que ignora contas com senha inutilizável. Nenhuma senha é
escolhida ou conhecida pelo administrador. `POST /{id}/invite/` com `{}` reenvia
somente a conta ativa elegível sem senha definida. Não redefine senha existente;
recuperação ordinária de senha está fora deste fluxo.

Configure em ambiente, sem versionar segredos:

```text
CLARUS_PUBLIC_BASE_URL=https://clarus.sua-instituicao.br
DEFAULT_FROM_EMAIL=Clarus <noreply@sua-instituicao.br>
EMAIL_HOST=smtp.sua-instituicao.br
EMAIL_PORT=587
EMAIL_HOST_USER=...
EMAIL_HOST_PASSWORD=...
EMAIL_USE_TLS=1
EMAIL_USE_SSL=0
```

O projeto usa a configuração `MAILERS` do Django 6.1, com SMTP e timeout de 10s.
Nunca usa console como entrega de produção nem imprime o token. Desenvolvimento
pode usar SMTP local configurado; HTTP é permitido no link apenas em DEBUG para
localhost/127.0.0.1. Testes usam locmem e nunca SMTP real. Configure o remetente,
TLS/SSL e permissões de envio com a operação responsável. URL ausente/insegura
causa entrega não confirmada, preservando a conta; não usa Host da requisição.

`handed_off` só é confirmado quando o backend retorna um envio; significa aceite
pelo serviço configurado, **não** entrega garantida à caixa postal. Verifique
spam/rejeições com o serviço de e-mail. Exceção ou retorno zero produz
`delivery_unconfirmed`; a criação continua sendo HTTP 201 com conta preservada.
O painel distingue esses estados e orienta reenvio controlado, sem criar outra
conta. Persistência e e-mail não são atômicos; falha de rede pode ocorrer após
aceite e levar a convites duplicados após reenvio consciente.

Throttles por administrador, com cache existente:
`CLARUS_USER_CREATION_RATE=20/hour` e `CLARUS_INVITATION_RATE=30/hour` (criação
consome também a cota compartilhada de convites). Os limites DRF de cache são
mitigação de abuso, não quotas transacionais exatas sob concorrência.

### Segurança de ativação

Convites usam PasswordResetTokenGenerator com salt específico, UID codificado e
`PASSWORD_RESET_TIMEOUT=86400` segundos (24h), configurável por
`CLARUS_INVITATION_TIMEOUT`. O token depende da senha e do estado institucional
da conta. O link é enviado só ao e-mail registrado; o administrador nunca recebe
URL/token. Senhas são validadas por SetPasswordForm e pelos validadores configurados.

`/acesso/<uid>/<token>/` valida o token e redireciona para URL com
`definir-senha`, guardando apenas um comprovante hash e timestamp na sessão (o token bruto é
substituído antes da persistência pelo middleware). A validação reconstitui
transitoriamente o token com o segredo do gerador, confere o hash e a expiração.
GET não consome o convite. POST tem
CSRF e trava a linha User em transação curta, revalidando token/elegibilidade
antes de salvar a senha. Só um resgate concorrente pode ter sucesso. Após a
mudança de senha, o token fica inválido. Reenvios stateless não garantem que
apenas o último link seja válido: anteriores podem valer até expiração ou ativação.
O gerador Django 6.1.2 inclui senha, last_login, PK, timestamp e e-mail;
o gerador dedicado também inclui Instituição, papel, atividade e o marcador
persistente `session_revocation_id`. Na desativação esse marcador é rotacionado:
convites anteriores, inclusive comprovantes já guardados no navegador, ficam
permanentemente inválidos. Reativação não restaura o marcador anterior. Para
conta ativa sem senha, o administrador pode emitir novo convite pelo reenvio
aprovado. Alterações reversíveis de papel/atividade não são a garantia de revogação.

A página usa CSP estrita do Web, recursos próprios, Cache-Control no-store e
Referrer-Policy no-referrer. Um módulo JavaScript local envia o formulário via
fetch em modo CORS para a mesma origem: isso mantém o Origin real mesmo com
no-referrer (o envio nativo de navegação pode enviar Origin:null). Não relaxa
as verificações Django de origem/CSRF. O formulário requer JavaScript; respostas
de validação são texto, sem HTML dinâmico nem tentativas automáticas de senha.
Não autentica ninguém automaticamente: termina no login habitual. Uma sessão
já autenticada continua sendo da conta original; o fluxo não troca identidades. Conta ou instituição desativada não é reativada por esse fluxo.
Logs HTTP normais do Django redigem a rota de convite; **configure também
redação/exclusão dessa rota no proxy, CDN, APM e access logs de produção**.
Não registre corpos de e-mail, tokens, cookies ou senhas na infraestrutura.
O token é uma credencial bearer; quem obtiver o e-mail/link pode definir a
primeira senha. O sistema não oferece entrega manual ao administrador.

### Papéis, desativação e recuperação

Papéis continuam admin/member. Autorrebaixamento/autodesativação retornam 409
`self_modification_forbidden`, sem atualização parcial. Mudanças de papel/acesso
serializam no lock PostgreSQL da Instituição; depois revalidam ator e alvo.
Remover outro admin exige preservar um admin ativo com senha utilizável;
`last_institution_admin` (409) protege contra contar convidados ainda incapazes
de entrar. Mudar campos comuns do próprio perfil é permitido.

Desativação remove o DRF Token e rotaciona `session_revocation_id` na mesma
transação sob os locks Instituição → User. O hash de autenticação Django inclui
esse marcador, inclusive com `SECRET_KEY_FALLBACKS`; sessões anteriores deixam
de autenticar em `/chat/`, `/painel/` e APIs DRF SessionAuthentication.
Reativação preserva o marcador novo: sessões e Tokens antigos nunca voltam a
funcionar. A senha utilizável continua funcionando para um novo login; contas
sem senha precisam de um novo convite. Vínculo, Conversas e Feedback são preservados.
WidgetSession e IntegrationSession permanecem independentes.

O backend real é `django.contrib.sessions.backends.db`; produção usa cookie de
12h. Apenas apagar linhas de sessão não cobriria um login já autenticado que
salvasse uma nova chave após a desativação. O marcador persistente impede esse
retorno mesmo se a gravação ocorrer depois da reativação. Uma requisição que já
passou pela autenticação antes do commit pode terminar; não há cancelamento de
requisições em andamento. Futuras requisições verificam o hash com o User atual.
O salvamento de contas no Django Admin interno também trava/recarrega User,
revoga credenciais na desativação e preserva marcador e senha read-only contra
formulários antigos. Continua sendo uma ferramenta global dos operadores internos.
A emissão de Token também trava/revalida o User após verificar a senha, rejeitando
estado anterior à revogação. Nenhum lock é mantido durante envio de e-mail/rede.

A migração mínima `accounts.0002_user_session_revocation_id` adiciona uma coluna
UUID nullable, não editável. Contas ativas começam com NULL, mantendo hashes de
sessão e convites existentes; contas já inativas recebem um marcador para não
reviver credenciais legadas. Senhas, ownership e históricos não são alterados.
Aplique a migração antes de iniciar a versão nova em todos os processos; não
mantenha workers antigos validando hashes legados durante o rollout. Um rollback
de código/schema removeria a garantia de revogação e exige encerrar as sessões
institucionais antes de voltar à versão antiga.

Incidentes que impedem autoadministração são recuperados por operadores Clarus no Django Admin;
não há bypass institucional. Caminhos administrativos futuros que reduzam admins
devem adotar o mesmo protocolo de lock/revalidação.

E-mail é globalmente único. Duplicidade, inclusive corrida de criação entre
tenants, retorna mensagem genérica sem revelar a instituição/conta. A diferença
entre criação bem-sucedida e rejeição ainda revela existência limitada de conta;
eliminá-la exigiria outro desenho de identidade.

## Conversas e Feedback

Administradores veem indicadores operacionais, Feedback autorizado e os agregados
institucionais exatos do Analytics v2. Não recebem conteúdo privado de Conversas
de outros usuários, Widget ou Integrações. Nenhum queryset pessoal foi ampliado e não há
endpoints/links de revisão, exportação, impersonação ou override administrativo.
Ler conteúdo privado exigiria política aprovada separada: canais, aviso aos
usuários, base LGPD/legal, retenção, auditabilidade e papéis autorizados.

Feedback reutiliza **exatamente** o relatório BK-017 `/api/feedback/`, com filtros
rating/assistant e paginação. Mostra data, canal, Assistente, avaliação e comentário.
O ID de Message existente nesse contrato não é exibido nem usado para navegação.
Não há pergunta, resposta, identidade externa ou metadata de sessão. Comentários
ficam intencionalmente visíveis aos admins e podem conter dados pessoais/sensíveis;
use-os apenas para análise autorizada. Não há análise externa, OpenAI ou aprendizado
automático a partir deles.

## Analytics de Produto — BK-019, contrato quantitativo v2

A implementação anterior entregava somente Feedback. O requisito original de
produto distinguia estatísticas institucionais agregadas de acesso ao conteúdo
privado. A redação posterior produzida na remediação BK-018 estendeu a restrição
para todos os volumes e acabou sendo tratada como requisito original de BK-019.
Esta entrega reconcilia essa diferença por **decisão explícita de produto**:
administradores institucionais podem receber contagens agregadas exatas de uso,
por período e Assistente autorizado, sem acesso individual a registros.

O incidente BK-018 continua relevante: conhecer a atividade de contas controladas
permite subtrair seus valores de um agregado e inferir atividade de outra pessoa.
**Esse risco residual foi explicitamente aceito nesta decisão; não foi eliminado
tecnicamente.** Contagens exatas não são anônimas. Acesso admin-only, filtros de
Assistente e janelas temporais não garantem anonimato. Não há limiar arbitrário
que seja apresentado como proteção contra o ataque por subtração.

### Acesso, fronteira e escopo

A seção **Analytics** e `GET /api/institution/analytics/` são exclusivos de User
administrador institucional ativo com Instituição ativa. Token e sessão Django
continuam independentes de WidgetSession e IntegrationSession, que não autenticam
nesse endpoint. Membros, visitantes e staff interno sem contexto institucional
não recebem acesso. A Instituição vem somente de `request.user.institution_id`.
Assistentes são resolvidos dentro dela; inexistentes e estrangeiros têm o mesmo
404, sem enumeração. Assistentes inativos podem ter histórico contabilizado.

As contagens incluem os três modos de ownership (Chat, Widget e Integrações),
sem recortes por canal, User, sessão ou identidade externa. Integrações podem
representar funcionários; seu uso não é presumido público ou anônimo. Não há
série diária, exportação, drilldown, impersonação ou acesso a históricos pessoais.
Nenhum ID individual, conteúdo de pergunta/resposta, snapshot de fonte, metadata
ou comentário de Feedback é retornado. Os endpoints pessoais conservam seus
querysets de ownership, inclusive a ausência de override administrativo.

A API continua somente leitura, `Cache-Control: private, no-store`, sem cache de
resultados ou polling. O resumo operacional BK-018 permanece separado e inalterado,
sem consultas ou métricas de Conversation/Message. O relatório BK-017 de Feedback
continua sendo a interface autorizada para comentários individuais.

### Utilização

- **Conversas iniciadas** (`conversations.started`): primeira USER Message
  persistida da Conversa em `[start, end_exclusive)`, examinando todo o histórico
  antes de aplicar a janela. Conversas vazias e histórico somente ASSISTANT não
  contam. A data da linha Conversation não define o início. Uma Conversa antiga
  pode começar agora, e novos turnos de uma Conversa já iniciada não são novo início.
  Não é uma contagem de pessoas/visitantes únicos.
- **Mensagens totais**, **Perguntas enviadas** e **Respostas do assistente**:
  Messages persistidas por seu próprio `created_at`, nos papéis USER/ASSISTANT.
  Total é a soma dos dois papéis. Falhas técnicas podem deixar USER sem resposta;
  nenhuma resposta é fabricada e nenhum pareamento de turnos é inferido.

### Qualidade — Feedback preservado

O filtro continua exclusivamente em `Feedback.created_at`: estado **atual** das
avaliações inicialmente criadas no período. Uma avaliação positiva criada em
outubro e alterada para negativa em novembro muda o relatório de outubro.
`updated_at` não muda sua inclusão e não há histórico de eventos de voto.

Positivas/negativas/total e taxas usam somente Feedback recebido na mesma janela
como denominador. Mensagens não avaliadas não são negativas. Feedback é voluntário,
com viés de seleção possível, sem garantia de representatividade da satisfação.
As taxas são frações JSON de 0 a 1, arredondadas half-even a quatro casas decimais.
Com total zero, contagens são zero e taxas `null`; o painel mostra `—` e
`Sem avaliações no período`. Nenhum comentário é carregado para agregação.

### Conhecimento — nível quantitativo

Fallback exige simultaneamente role ASSISTANT, `sources=[]` e conteúdo exatamente
igual a `INSUFFICIENT_CONTEXT_ANSWER`. Um helper compartilhado em Conversations
fornece a regra para objetos e o predicado ORM usado no banco. Chat autenticado,
Widget, Integration e Analytics usam a mesma classificação. Não há substring,
classificador LLM, campo persistido ou backfill.

O PostgreSQL compara a coluna content com essa constante dentro do agregado;
Analytics **não seleciona nem devolve texto individual**. Não seria correto dizer
que o banco nunca examina content. Uma resposta com fontes que expresse incerteza
não é esse fallback; um erro técnico sem ASSISTANT Message também não é fallback.

- `knowledge.fallback_count`: respostas determinísticas na janela.
- `knowledge.fallback_rate`: fallback / `messages.assistant`, na mesma janela e
  escopo. Denominador zero produz `null`, não 0%; o painel mostra `—` e a explicação.
  A taxa usa a mesma precisão numérica do Feedback; o painel mostra, por exemplo,
  `14,3% de 280 respostas`.
- `knowledge.insufficient_context_count`: exatamente o mesmo contador, sem outra
  consulta. Rótulo: **Respostas sem contexto suficiente**. É uma interpretação
  quantitativa do mesmo evento, não identificação das perguntas ou temas ausentes.

**T05 permanece PARTIAL — indicadores quantitativos implementados; temas concretos
adiados.** O painel informa: `Temas específicos das lacunas de conhecimento ainda
não estão disponíveis.` Não mostra zero temas nem pressupõe análise de assuntos.
Não há categoria persistida ou relação pergunta–resposta confiável sob concorrência.
Agrupar, classificar, embeddar ou exibir perguntas/temas exige aprovação futura de
classificação, retenção e tratamento de privacidade. Texto individual e identidades
não estão autorizados pelo escopo atual.

### Filtros, consistência e UTC

- `period=7d|30d|90d`, padrão `30d`: hoje e os 6/29/89 dias anteriores em UTC,
  desde a primeira meia-noite até a meia-noite de amanhã exclusiva.
- Ou `start=AAAA-MM-DD&end=AAAA-MM-DD`: ambos obrigatórios, datas inclusivas;
  `end_exclusive` é a meia-noite seguinte. Máximo de 366 dias de calendário.
- Sem datas futuras, intervalo invertido, parâmetros desconhecidos/repetidos ou
  mistura de `period` com datas. IDs malformados retornam 400. Uma data inicial
  futura é associada ao campo start, e uma final futura ao campo end.

Todos os indicadores compartilham os limites `[start, end_exclusive)` UTC:
início usa primeira USER Message; Messages/fallback usam Message.created_at;
Feedback usa Feedback.created_at. Não existe configuração de fuso da Instituição.
O resumo operacional conserva sua janela móvel de Feedback, sem mudança de contrato.
Filtros estreitos/sobrepostos e Assistentes podem facilitar inferência indireta;
filtragem não é garantia de anonimato.

A seção existente agora agrupa **Utilização**, **Qualidade** e **Conhecimento**.
Editar filtros limpa resultados anteriores; respostas antigas são descartadas e
requisições idênticas pendentes são compartilhadas. Atualização é explícita. Erros,
loading, foco do teclado, CSP e layout móvel seguem o painel existente.

### Consultas e limites

A resposta mantém Feedback e acrescenta `conversations`, `messages`, `knowledge`,
com `definitions_version=2`. Três agregações separadas evitam multiplicação de linhas:
Conversas com MIN filtrado de todo o histórico USER; Messages com fallback;
Feedback. Uma consulta opcional valida o Assistente. Todos os querysets são
institucionais antes da agregação; Messages passam pelo FK da Conversation.
Não há N+1 nem carregamento de tabelas em Python. Testes medem contagens de queries
e EXPLAIN ANALYZE em banco isolado populado, usando os índices existentes.

O limite `institution_analytics` continua por User, padrão `30/min`, configurável
por `CLARUS_ANALYTICS_RATE`, além do throttle global. Excesso retorna 429 e Retry-After.
Seguem as limitações concorrentes do DRF/cache existente. Não consome quotas de
geração Widget/Integration, não chama OpenAI e não adiciona cache, tarefas,
modelos, migrações ou índices.

| Tarefa | Estado atual |
| --- | --- |
| T01 | Implementada: Conversas iniciadas pelo primeiro USER Message. |
| T02 | Implementada: Messages persistidas por papel e período. |
| T03 | Preservada: Feedback e seu próprio denominador. |
| T04 | Implementada: fallback determinístico compartilhado. |
| T05 | PARTIAL: nível 1 quantitativo entregue; nível 2 de temas concretos adiado; texto individual não autorizado. |
| T06 | Preservada e aplicada à janela comum; associação de erro futuro corrigida. |
| T07 | Estendida nos três grupos, sem acesso a registros individuais. |
| T08 | Estendida para todos os agregados, sem alterar ownership. |

## Verificação

Os novos testes cobrem PostgreSQL/pgvector real, isolamento adversarial, locks
observados via pg_stat_activity/pg_blocking_pids, concorrência de papéis,
duplicidade de e-mail e resgate de convites. Node testa os módulos reais sem npm.
O smoke opcional usa Chrome via CDP e servidor/DB descartáveis:

```bash
# Somente no PostgreSQL isolado; nunca no banco nativo/de produção.
python backend/tests/panel_browser_server.py
# Node v24.14.0 verificado: --test-timeout limita testes a 30s.
node --test --test-timeout=30000 backend/tests/js/*.test.mjs
# Em outro terminal, Node 24 + Chrome:
node backend/tests/js/panel-browser-smoke.mjs
```

O servidor de smoke usa e-mails de teste locmem e processamento/RAG simulados,
sem chamadas reais a provedores. Seu endpoint de fixture permite consultar o
convite apenas no processo de teste, nunca é carregado pelo aplicativo.

Testes Node com promises adiadas de Analytics também usam timeout explícito de 2s.
A disponibilidade de --test-timeout foi conferida no Node instalado e uma prova
negativa com promise não resolvida terminou com código 1 e diagnóstico de timeout.
Não é necessário Jest/Vitest/npm. O smoke continua com esperas explicitamente limitadas.
