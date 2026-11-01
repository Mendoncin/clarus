# Administração e operação institucional — BK-018

`/admin/` continua sendo a ferramenta global dos operadores internos Clarus.
`/painel/` é exclusivo de administradores institucionais ativos (`role=admin`)
com Instituição ativa. Membros não administram; administradores institucionais
não são Django staff. Não há troca de instituição nem acesso global pelo painel.
O link **Painel** no Chat é uma conveniência; a autorização é feita no servidor.

## Utilização do painel

Entre pelo login habitual, abra **Painel** e use Visão geral, Documentos,
Assistentes, Usuários ou Feedbacks. Os controles funcionam com sessão Django,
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

A política conservadora de Conversas substitui as janelas originalmente sugeridas
7/30 dias, a última atividade exata e os recortes por Assistente/canal:

- Uma única janela: mês calendário UTC anterior, `[window_start, window_end)`.
- Apenas Conversas de Chat autenticado, por `Conversation.created_at`.
- A contagem exata aparece somente com pelo menos **cinco usuários distintos**.
  Ausência de atividade aparece como zero (`disclosure=empty`).
- Grupos positivos menores retornam `count=null, disclosure=suppressed`, nunca zero.
- Widget e Integrações retornam `count=null, disclosure=omitted`. Sessões e
  identidades externas não comprovam pessoas independentes.
- Não há total geral/subtotais complementares, filtros pessoais, recortes por
  Assistente, janelas sobrepostas ou timestamp de última atividade individual.
  Parâmetros de consulta não modificam essa política.

Isso reduz inferência por subtração e comparação de relatórios, sem prometer
anonimato absoluto ou proteção formal. O período fechado não recebe novas
Conversas por APIs normais; alterações históricas por operações internas podem
modificar resultados. O limiar é uma regra inicial de divulgação, não uma prova
de anonimização. Nenhum dono, ID de Conversa/Message, pergunta, resposta,
snapshot de fonte, WidgetSession, identidade externa ou metadata é retornado.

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
| `widget_disabled` | Pode ser uma escolha intencional; publicar somente após revisão. |
| `integration_inactive` | Conferir com o responsável pela integração; este painel não altera credenciais. |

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

Melhoria deliberada do contrato de leitura: admins recebem a configuração;
membros recebem apenas ID, public_id, nome, descrição, is_active e timestamps.
`system_prompt` e configurações administrativas de Widget não são expostos a
membros. A seleção no Chat, escritas administrativas e configuração pública
independente do Widget permanecem compatíveis.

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
Mudanças de papel/atividade também podem invalidar um convite.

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

Desativação remove o DRF Token e impede autenticação por token/sessão nas próximas
requisições. Preserva vínculo, Conversas e Feedback. Reativação não cria
credenciais: uma conta sem senha precisa ativar pelo convite. Incidentes que
impedem autoadministração são recuperados por operadores Clarus no Django Admin;
não há bypass institucional. Caminhos administrativos futuros que reduzam admins
devem adotar o mesmo protocolo de lock/revalidação.

E-mail é globalmente único. Duplicidade, inclusive corrida de criação entre
tenants, retorna mensagem genérica sem revelar a instituição/conta. A diferença
entre criação bem-sucedida e rejeição ainda revela existência limitada de conta;
eliminá-la exigiria outro desenho de identidade.

## Conversas e Feedback

Administradores veem agregados, **não** conteúdos privados de Conversas de outros
usuários, Widget ou Integrações. Nenhum queryset pessoal foi ampliado e não há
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
