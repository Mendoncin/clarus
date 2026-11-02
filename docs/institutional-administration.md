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

Por privacidade, o painel não disponibiliza estatísticas de conversas individuais
ou de atividade dos usuários. O resumo não consulta Conversas nem Messages e não
retorna contagens, períodos, recortes por Assistente/canal, usuários ativos,
última atividade ou proxies derivados dessas atividades. O campo `conversations`
(incluindo `policy`, `window_start`, `window_end`, `chat`, `widget`, `integration`,
`count` e `disclosure`) foi removido da API. Não há limiar de divulgação substituto.
A contagem mensal anteriormente divulgada permitia subtração da atividade conhecida
de quatro contas para inferir a de uma quinta; ela deixou de estar disponível.
Clientes devem remover a dependência desse campo.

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

Administradores veem indicadores operacionais e Feedback autorizado. Não há
estatísticas de atividade nem conteúdos privados de Conversas de outros usuários,
Widget ou Integrações. Nenhum queryset pessoal foi ampliado e não há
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

## Analytics de Produto — BK-019 (escopo aprovado parcial)

A seção **Analytics** e `GET /api/institution/analytics/` são exclusivos de
administradores institucionais ativos, com Instituição ativa. Usam Token ou
sessão Django existente. Membros, visitantes, staff interno sem Instituição,
WidgetSession e IntegrationSession não recebem acesso. A API é somente leitura,
com `Cache-Control: private, no-store`, sem cache de resultados ou polling.
O resumo operacional BK-018 continua separado e inalterado.

### Avaliações e definição das taxas

O relatório agrega somente Feedback persistido, sem ler comentários nem textos,
fontes ou identidades de Conversas. Retorna total, avaliações positivas e
negativas, percentual de avaliações positivas e negativas. Cada percentual usa
**o total de Feedback recebido na mesma janela** como denominador. Mensagens não
avaliadas não contam como negativas. Feedback é voluntário e pode apresentar
viés de seleção; a taxa positiva não é uma medida representativa da satisfação
de todos os usuários.

A API retorna taxas numéricas como frações de 0 a 1, arredondadas a quatro casas
com half-even (empate para o dígito par). O painel mostra percentuais, por exemplo
`80% de 100 avaliações`. Sem avaliações: total/positivas/negativas são zero,
as duas taxas são `null`; o painel mostra `—` e `Sem avaliações no período`.

O filtro usa exclusivamente `Feedback.created_at`: o relatório representa o
**estado atual das avaliações inicialmente criadas no período**. Alterar uma
avaliação positiva de outubro para negativa em novembro modifica o relatório de
outubro. `updated_at` não muda o período de inclusão e não existe histórico de
votos ou eventos imutáveis. O relatório BK-017 `/api/feedback/` permanece a
interface autorizada para consultar comentários individuais; Analytics não o duplica.

### Filtros e UTC

- `period=7d|30d|90d`, padrão `30d`: inclui hoje e os 6/29/89 dias anteriores em
  UTC. Início à meia-noite do primeiro dia; fim exclusivo à meia-noite de amanhã.
- Alternativa: `start=AAAA-MM-DD&end=AAAA-MM-DD`, ambos obrigatórios juntos.
  O início é inclusivo e a data final inclui o dia inteiro; `end_exclusive`
  é a meia-noite UTC seguinte. Um intervalo pode conter até 366 dias de calendário.
- `assistant=<ID positivo de 64 bits>` é opcional e resolvido somente na
  Instituição autenticada. Assistentes inativos também podem ter Feedback histórico.
  ID válido inexistente ou de outra Instituição retorna o mesmo 404.
- Formatos/calendários inválidos, datas futuras, intervalos invertidos ou maiores,
  parâmetros desconhecidos/repetidos e combinação `period` com datas retornam 400.
  A rejeição de parâmetros repetidos inclui valores iguais, evitando ambiguidades.

Todas as métricas de Analytics usam a mesma janela `start <= created_at <
end_exclusive`; a resposta e o painel identificam UTC explicitamente. A Instituição
não possui configuração de fuso. A janela de Analytics é de calendário; o resumo
operacional existente mantém os últimos 30 dias móveis, sem alteração de contrato.

No painel, selecione o período/Assistente ou aplique as datas personalizadas.
Trocar filtros limpa o resultado anterior; respostas antigas são descartadas.
Requisições idênticas ainda pendentes são compartilhadas. Atualização é explícita,
sem monitoramento automático. Erros de validação, acesso, limite, rede e timeout
são apresentados sem detalhes internos, preservando controles e foco do teclado.

### Escopo, autorização e limites

A resposta contém exatamente `definitions_version`, `window`, `scope` e
`feedback`; consulte o contrato API para os campos internos. A Instituição vem
somente de `request.user.institution_id`. A consulta inicia em Feedback dessa
Instituição e confirma a Instituição da Conversa e do Assistente relacionados.
JOINs validam relacionamentos; não calculam atividade privada. Não há N+1 nem
carregamento de avaliações para contar em Python: uma agregação condicional SQL,
mais uma consulta limitada para validar o Assistente quando fornecido.

Limite dedicado `institution_analytics`, por User autenticado, padrão `30/min`,
configurável por `CLARUS_ANALYTICS_RATE`; aplica-se também o throttle global
existente. Excesso retorna 429 com `Retry-After`. Esses throttles seguem as
limitações concorrentes do mecanismo DRF/cache existente, sem quotas transacionais
novas. Consultas não consomem budgets de geração Widget/Integration nem chamam
provedores. Nenhum serviço externo, job, tabela, migração ou índice foi adicionado.

### Política preservada e tarefas adiadas

BK-019 **não altera** a decisão de privacidade de BK-018. O ataque por subtração
não é resolvido por um grupo mínimo: saber a atividade de quatro contas pode
revelar a de uma quinta quando um total privado é divulgado. Não há métricas,
placeholders, séries, taxas, booleanos ou proxies de atividade privada no novo
endpoint ou no painel. A ausência desses números impede repetir aquele ataque
por esse contrato. Feedback permanece o conjunto de avaliações autorizado.
Isso vale também para Widget e Integrações: identidades externas podem representar
funcionários, e outro esquema de autenticação não autoriza divulgar sua atividade.
Administradores continuam sem acesso ao histórico pessoal de outros usuários.

| Tarefa | Situação nesta entrega |
| --- | --- |
| T01 — Conversas por período | Adiada pela política de produto/privacidade BK-018. |
| T02 — Messages por período | Adiada pela mesma política. |
| T03 — Feedback positivo/negativo | Implementada no escopo aprovado. |
| T04 — Fallback | Tecnicamente derivável; divulgação de volume/taxas adiada. |
| T05 — Lacunas de conhecimento | Adiada: política não permite temas/conteúdo e os dados não sustentam classificação confiável. |
| T06 — Filtros temporais | Implementada para Feedback autorizado. |
| T07 — Painel Analytics | Implementada para Feedback autorizado. |
| T08 — Isolamento institucional | Implementado e testado. |

Definições para trabalho futuro, **sem cálculo em produção nesta entrega**:
Conversas iniciadas devem usar o primeiro USER Message persistido dentro da janela,
e não simplesmente `Conversation.created_at`, pois há Conversas vazias. Messages
devem usar seu próprio `created_at` e ownership da Conversa; totais USER e ASSISTANT
podem diferir por falhas técnicas. Fallback determinístico é tecnicamente
identificável por role ASSISTANT, fontes vazias e igualdade exata com
`INSUFFICIENT_CONTEXT_ANSWER`; não por substring, sentimento ou LLM. O comportamento
atual de RAG/Chat/Widget/Integration permanece inalterado, sem campo persistido novo.

Uma resposta `insufficient_context` não equivale a um tema de lacuna de conhecimento,
falha técnica ou expressão de incerteza em resposta válida. Não há relação explícita
confiável pergunta–resposta (turnos concorrentes podem intercalar e falhas deixam
perguntas sem resposta), nem categoria normalizada de perguntas. Analytics não lê,
classifica, agrupa, embeda ou exibe perguntas/temas e não usa LLMs.

Liberar volumes de Conversas, Messages, fallback ou insuficiência, ou temas de
lacunas, exige decisão explícita futura: canais, identidades afetadas, métricas,
granularidade, avisos/base legal e de privacidade, risco de reidentificação,
retenção e auditabilidade; temas podem exigir também dados de classificação
explicitamente aprovados. O EPIC BK-019 permanece parcial.

## Verificação

Os novos testes cobrem PostgreSQL/pgvector real, isolamento adversarial, locks
observados via pg_stat_activity/pg_blocking_pids, concorrência de papéis,
duplicidade de e-mail e resgate de convites. Node testa os módulos reais sem npm.
O smoke opcional usa Chrome via CDP e servidor/DB descartáveis:

```bash
# Somente no PostgreSQL isolado; nunca no banco nativo/de produção.
python backend/tests/panel_browser_server.py
# Em outro terminal, Node 24 + Chrome:
node backend/tests/js/panel-browser-smoke.mjs
```

O servidor de smoke usa e-mails de teste locmem e processamento/RAG simulados,
sem chamadas reais a provedores. Seu endpoint de fixture permite consultar o
convite apenas no processo de teste, nunca é carregado pelo aplicativo.
