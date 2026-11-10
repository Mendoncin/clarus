# D10 — F06 implementation status

Chat and Widget now expose random UUIDv4 Conversation/Message identifiers, with
scoped lookups and no integer resolver. BK-016 secure v2 uses the same UUID fields
and application services. BK-017 no longer returns `message` or a Message locator.
Internal integer PKs/FKs are preserved. Feedback IDs and other approved secondary
IDs remain unchanged; exact Feedback/timestamps retain residual inference risk.

**D10 remains OPEN for the unversioned BK-016 legacy integer contract.**
D03 classification is `EXTERNAL_CONSUMER_STATUS_UNKNOWN`; no production inventory
was accessible/authorized. Empty local development tables do not prove absence
of external consumers. F07 must establish evidence and approve a cutover/sunset;
F08 privacy/release acceptance remains pending. Gates stay closed.

See [implementation and verification report](../bk-019-f06-implementation-report.md)
and [operations runbook](../bk-019-f06-runbook.md).

The following is the historical pre-F06 assessment/proposal. Its future-tense
recommendations and old payload expectations are not the current secure API contract.

---

# D10 — identificadores sequenciais públicos: avaliação localizada

**PENDING / BLOCKING para divulgação sensível v4.** O risco é preexistente e não
foi aceito pelo produto. Esta tarefa não modifica os contratos globais de IDs.

## Exposição confirmada no código

| Superfície | Origem | Dados observáveis |
|---|---|---|
| Chat | conversations/serializers.py: ConversationSerializer, MessageSerializer, turn | IDs inteiros globais de Conversation e Message; listas, detalhe e turns próprios |
| Widget | widget/serializers.py: WidgetMessageSerializer | IDs globais de Message em histórico/turns; usados na rota de Feedback |
| Integration | integrations/serializers.py: IntegrationConversationSerializer, IntegrationMessageSerializer | IDs globais de Conversation/Message em listas/histórico/turns |
| Feedback | conversations/serializers.py: FeedbackReadSerializer | `message` inteiro e ID do Feedback no relatório BK-017; write paths endereçam Message |

Widget não retorna necessariamente o ID de Conversation diretamente no serializer
de sessão; o ID de Message já constitui o canal de inferência. Sources também
carregam IDs operacionais existentes; sua revisão deve compor o inventário futuro,
sem criar um novo endpoint neste épico.

Autorizações impedem ler registros estrangeiros, mas um participante pode observar
saltos entre seus próprios IDs e estimar atividade global, inclusive de outras
instituições. Sequências podem ter lacunas, rollbacks e concorrência: a estimativa
não é uma contagem garantida, mas o canal não deixa de existir. Administradores
podem controlar contas, canais ou sessões anônimas e combinar essas observações
com Feedback e faixas. Os testes v4 registram a exposição de `message` em BK-017,
além de comprovar que Analytics não fornece novos IDs individuais.

## Proposta técnica para decisão arquitetural separada

1. Adicionar `public_id` aleatório UUIDv4 com unicidade para Conversation e Message
   (e avaliar Feedback), mantendo PKs/FKs internas. Gerar e backfill em lotes,
   com índice único validado antes de trocar rotas. Não usar UUID temporal para
   esconder atividade: tempo/ordenação seriam canais auxiliares.
2. Versionar APIs Chat/Widget/Integration/Feedback e atualizar renderers, estado
   JavaScript, rotas, OpenAPI, SDKs e consumidores institucionais para tratar IDs
   como strings opacas. Consultas continuam tenant/owner scoped antes do lookup.
3. Propor janela de compatibilidade explicitamente delimitada. Durante coexistência,
   devolver IDs legados ainda mantém o vazamento; a janela não pode ser declarada
   uma solução para D10. Não criar endpoint de conversão global nem retornar
   ambos em Analytics. Instrumentação de migração sem perguntas/tokens/identidades.
4. Migrar persistência de clientes/sessões e links de Feedback; testar ownership,
   revogação, retomada de histórico, concorrência, cache e limites de input.
   Encerrar emissão e resolução públicas de inteiros após migração dos clientes.
5. Reavaliar inferência conjunta e registrar a decisão de produto/segurança antes
   de remover os bloqueios v4. Rollback não deve reintroduzir emissão de sequências
   sem decisão explícita. Chaves internas e integridade histórica permanecem.

Até completar a mudança ou registrar decisão formal fundamentada, **os bloqueios
de código v4 permanecem False**. Não houve aceite tácito por testes verdes,
admin-only, ausência de PII ou uso de faixas.

## Relação com a remediação R1/R2

O [mecanismo numérico R1/R2](../bk-019-r1-r2-remediation.md) não modifica nenhuma
superfície de IDs acima. Sua derivação matemática exclui explicitamente IDs,
Feedback exato e estados operacionais. Proteger um agregado não neutraliza os
saltos de sequências ou referências individuais emitidos por outras APIs.
A decisão de compatibilidade/segurança D10 continua **PENDING / BLOCKING** para
uma alegação de privacidade institucional de ponta a ponta. Preservar o contrato
legado é uma restrição desta entrega, não uma aceitação fundamentada do risco.
