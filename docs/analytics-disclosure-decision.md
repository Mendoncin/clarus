# BK-019 — decisão de divulgação restrita

## Decisão vigente

**Exact aggregate Conversation/Message/fallback disclosure to institutional
administrators is not approved in the current BK-019 scope.**

A decisão explícita do proprietário do produto nesta remediação é restringir a
divulgação. Ela substitui as afirmações anteriores de aceitação presentes na
documentação gerada por agentes. Prompts anteriores, texto de agentes, existência
do EPIC, permissões admin-only e testes verdes não constituem aceitação formal de
risco. Não há aprovação de publicação irrestrita de volumes exatos de atividade.

## Evidência e risco

O review BK-018 demonstrou inferência por subtração: um administrador que controla
contas ou conhece sua atividade pode deduzir atividade de outra pessoa a partir
de totais exatos. Instituições pequenas, filtros por Assistente e janelas estreitas
ou sobrepostas ampliam oportunidades de inferência. Agregação não implica anonimato.
Isolamento entre Instituições não impede inferência sobre indivíduos da mesma
Instituição; são propriedades de segurança diferentes. O risco não depende de
acesso direto ao texto de Conversas e não foi tecnicamente eliminado.

## Alternativas e escolha

- **A — Permitir contagens exatas:** exigiria nova autorização explícita e
  documentada do produto, com ciência de subtração por contas controladas,
  exposição em grupos pequenos, filtros, ausência de anonimato e limites da
  confiança nos administradores. **Não escolhida e não aprovada.**
- **B — Restringir atividade:** **escolhida**. Analytics v3 não publica nem calcula
  volumes ou taxas de Conversation, Message, fallback ou insufficient_context.
  Não os substitui por zero, null, metadados ocultos, buckets ou limiares.

Grupos mínimos não solucionaram a reprodução anterior. Esta decisão tampouco
aprova buckets, granularidade reduzida ou filtros restritos como solução. Qualquer
futura divulgação de uso precisa de aprovação própria e análise adversarial.

## Divulgação autorizada e compatibilidade

Continuam autorizados os recursos operacionais de BK-018 (Assistentes, Documentos,
Integrações e seus estados) no resumo existente, sem duplicá-lo em Analytics.
Feedback mantém contagens e taxas autorizadas de BK-017/BK-019, com seu próprio
denominador. Comentários continuam somente no relatório administrativo BK-017;
Feedback não é declarado anônimo.

Analytics v3 mantém window/scope/feedback, autenticação, RBAC, filtros UTC e throttle.
Remove conversations/messages/knowledge de v2, uma mudança deliberadamente
incompatível; clientes devem parar de depender desses campos. Não há outro endpoint
para recuperá-los. O servidor não faz agregações ocultas de atividade privada.

A restrição vale para Chat, Widget e Integrações, inclusive funcionários de sistemas
institucionais. Não há exceção por canal. Texto, identidades, sessões e históricos
individuais não são autorizados. O classificador determinístico continua nos três
canais de conversa, sem criar autorização para divulgar sua frequência.

## Evolução pendente

T01/T02 são tecnicamente calculáveis, mas sua divulgação institucional não está
aprovada. T04 preserva classificação; divulgação de volumes/taxas permanece vedada.
T05 é **PARTIAL / PENDING PRODUCT EVOLUTION**: o status determinístico não identifica
assuntos recorrentes. A [proposta de nível 2](architecture/knowledge-gap-categories-proposal.md)
é somente desenho para decisão futura, sem implementação ou aprovação de divulgação.
