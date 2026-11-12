# F05 — preparação mensal obrigatória (RR-3)

> Historical F05/F06 record. Current operational procedures and the source-level
> v1 retirement are documented in the [F07 runbook](bk-019-f07-operations-runbook.md).
> Earlier statements that v1 remains routed describe the earlier revision.


Este runbook descreve uma dependência operacional implementada, não um scheduler
instalado ou autorização de produção. **Agendamento e monitoramento de produção
pertencem a F07**. Não há novo Celery Beat, cron ou job periódico nesta remediação.
Gates de captura/publicação continuam fechados. Nunca executar em produção sem
as autorizações operacionais já exigidas para implantação e acesso ao servidor.

## Responsável e prazo

O operador autorizado do backend prepara **cada Institution e cada coorte mensal**,
inclusive instituições sem tráfego. A operação interna é:

```bash
python backend/manage.py prepare_thematic_retention --institution ID --cohort YYYY-MM
```

É comando de servidor, sem endpoint, permissão de Member/Widget/Integration,
argumento de data, opção force ou autorização de classificação/publicação.
O acesso ao processo/credencial do comando precisa ficar restrito ao operador;
o banco confia nesse caminho para a hora de `prepared_at`. A role de aplicação
não deve dar acesso SQL arbitrário a usuários. Owner/migration role/DBA permanecem
privilegiados e podem contornar triggers/DDL; os triggers não atestam operação humana.

Execute depois da implantação drenada, migrations compatíveis, configuração de
retenção e histórico operacional compatível, **estritamente antes de 00:00 UTC do
dia 1 da coorte**. Na Bahia isso corresponde a 21:00 do dia anterior (UTC−03).
Reserve antecedência para conferir todos os tenants e repetir falhas antes do
prazo; execução no instante exato do início já é tardia. Para novas instituições,
prepare a próxima coorte futura antes de ela começar. A coorte de criação de uma
instituição nascida durante o mês não pode ser preparada retroativamente.

O serviço `prepare_cohort_retention` trava Institution, depois o advisory global;
usa relógio operacional monotônico e cria os dois escopos possíveis de mês do
evento (mês da coorte e mês seguinte), com o mesmo proprietário consumidor.
Retries não ampliam prazos nem promovem escopos antigos sem preparação. A fronteira
`retention_integrity_from` não é prova de rollout completo da frota.

## Verificação somente operacional

O comando deve terminar com sucesso e informar `Prospective retention scopes
prepared; no domain or release authorized.` Confirme, por inspeção interna
somente de metadados, para cada Institution/coorte:

- Existem exatamente os dois proprietários `(institution, cohort_month, month)`
  esperados (coorte e mês seguinte).
- Ambos têm `prepared_at` não NULL, estritamente anterior ao início UTC da coorte;
  a coorte não antecede `retention_integrity_from`.
- Os `deadline` persistidos respeitam as políticas e permanecem viáveis até a
  primeira publicação autorizada; não basta conferir a configuração corrente.
- Histórico global, revision, configuration_digest e protocolo de retenção
  correspondem aos workers. Drenagem e atestação de frota são externas; intervalo
  isolado não prova que todos os workers já adotaram o protocolo.

Não consulte perguntas, número de marcas ou falhas privadas para atestar preparo
ou decidir disponibilidade pública. `analytics_monthly --check-retention` verifica
configuração e informa `schedule=external_not_verified`; não prova execução do
preparo nem a existência de um agendador.

## Captura, publicação e retenção

Captura dentro de W=7 exige proprietário previamente preparado e prazo vigente;
sem ele falha antes de classificar ou persistir marca positiva. Diagnóstico privado
não prepara escopo, não avança cobertura e não é indicador público. Fallback formal
continua válido mesmo sem marca. Writer T exige preparação para ambos os meses,
cobertura e política válidas antes de inputs/ruído/reserva. Prazo expirado não é
reaberto. Teto permanece fechamento do mês do evento + até 45 dias, encurtado pela
primeira publicação consumidora + até 30; nenhuma extensão é permitida.

Se preparo foi perdido/incompatível, confira IDs/coorte UTC, fronteira de
integridade, relógio operacional, revisão/digest, políticas e prazos persistidos.
Se ainda não começou, corrija o problema operacional e repita o comando. Escopo
antigo não preparado não pode ser certificado retroativamente nem apagado para
contornar a recusa. Se o início já passou, a preparação foi **permanentemente
perdida**: coorte temática retida por política; prepare apenas as próximas coortes.
Não recuperar perguntas, reclassificar histórico ou aumentar retenção. Registre a
falha no processo operacional externo, sem expor estatísticas privadas.

GET/HEAD ou uma pergunta privada nunca executam preparação/publicação/limpeza,
reconciliação de ledger ou workaround. Preparar em request tornaria a cobertura
uma função do tráfego privado e violaria N1/F01. Temas v4 são aposentados para
períodos afetados/incertos; preparo T não os reativa.

## Limpeza e RR-6

O chamador real `analytics_monthly` executa cleanup em autocommit. **Não envolver
`cleanup_marks` em transação externa**: a trava advisory inicial passaria a durar
até o fim e inverteria a ordem Institution/global de captura/publicação, podendo
causar deadlock. PostgreSQL aborta uma vítima; trate como falha operacional e
repita a operação inteira, respeitando contagens de escopos já confirmados.
Não prometer sucesso de uma execução abortada. A ordem existente não foi redesenhada
nesta remediação; a restrição de chamada está também no docstring.
