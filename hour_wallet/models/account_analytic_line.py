# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AccountAnalyticLine(models.Model):
    """Extiende la línea analítica (timesheet) para enlazarla a una bolsa.

    La asignación sigue este orden de preferencia:
      1. Manual (usuario selecciona la bolsa explícitamente).
      2. Automática por proyecto (si el proyecto tiene bolsa por defecto).
      3. Sugerida: única bolsa activa para el partner del proyecto.
    """

    _inherit = "account.analytic.line"

    hour_wallet_id = fields.Many2one(
        "hour.wallet",
        string="Bolsa de horas",
        index=True,
        ondelete="restrict",
        domain="""[
            ('state', '=', 'active'),
            '|', ('partner_id', '=', wallet_partner_id), ('partner_id', '=', False),
            '|', ('project_id', '=', project_id), ('project_id', '=', False),
        ]""",
    )
    wallet_partner_id = fields.Many2one(
        "res.partner",
        compute="_compute_wallet_partner_id",
        store=False,
        help="Partner efectivo para filtrar bolsas; viene del proyecto o tarea.",
    )
    wallet_available_hours = fields.Float(
        related="hour_wallet_id.hours_available",
        string="Horas disponibles bolsa",
        readonly=True,
    )
    wallet_state = fields.Selection(
        related="hour_wallet_id.state",
        readonly=True,
        string="Estado bolsa",
    )
    is_billable = fields.Boolean(
        string="Facturable",
        default=True,
        index=True,
        help="Si está marcada, la hora se reporta al cliente como facturable. "
             "Las horas no facturables siguen consumiendo la bolsa pero se "
             "muestran por separado en el reporte enviado al cliente.",
    )

    consumes_wallet = fields.Boolean(
        string="Consume bolsa",
        default=True,
        index=True,
        help="Si se desmarca, la hora queda ligada a la bolsa y sale en el "
             "reporte, pero no descuenta saldo. La bolsa debe permitir horas "
             "sin cargo.",
    )
    wallet_allow_non_consuming = fields.Boolean(
        related="hour_wallet_id.allow_non_consuming",
    )

    # ------------------------------------------------------------------
    # COMPUTES / ONCHANGES
    # ------------------------------------------------------------------
    @api.depends("project_id", "task_id")
    def _compute_wallet_partner_id(self):
        for line in self:
            partner = False
            if line.project_id and line.project_id.partner_id:
                partner = line.project_id.partner_id
            elif line.task_id and line.task_id.partner_id:
                partner = line.task_id.partner_id
            line.wallet_partner_id = partner

    @api.onchange("project_id", "task_id")
    def _onchange_project_assign_wallet(self):
        """Sugiere la bolsa a consumir al cambiar proyecto o tarea."""
        for line in self:
            if line.hour_wallet_id:
                continue
            wallet = line._default_wallet_for_line()
            if wallet:
                line.hour_wallet_id = wallet

    def _default_wallet_for_line(self):
        """Aplica la heurística de asignación automática de bolsa."""
        self.ensure_one()
        Wallet = self.env["hour.wallet"].sudo()
        date = self.date or fields.Date.context_today(self)
        # 1) Bolsa sugerida de la tarea
        if self.task_id and self.task_id.hour_wallet_id:
            candidate = self.task_id.hour_wallet_id
            if candidate.state == "active" and candidate._covers_date(date):
                return candidate
        # 2) Bolsa por defecto del proyecto
        if self.project_id and self.project_id.default_hour_wallet_id:
            candidate = self.project_id.default_hour_wallet_id
            if candidate.state == "active" and candidate._covers_date(date):
                return candidate
        # 3) Única bolsa activa del partner
        partner = self.wallet_partner_id
        if partner:
            domain = [("partner_id", "=", partner.id), ("state", "=", "active")]
            # Si hay proyecto, priorizar bolsas del mismo proyecto
            if self.project_id:
                by_project = Wallet.search(
                    domain + [("project_id", "=", self.project_id.id)]
                ).filtered(lambda w: w._covers_date(date))
                if len(by_project) == 1:
                    return by_project
            candidates = Wallet.search(domain).filtered(lambda w: w._covers_date(date))
            if len(candidates) == 1:
                return candidates
        return Wallet.browse()

    @api.depends_context("hour_wallet_details")
    def _compute_display_name(self):
        super()._compute_display_name()
        if self.env.context.get("hour_wallet_details"):
            # Para elegir un registro entre varios de la misma tarea.
            for line in self:
                line.display_name = "%s · %s · %.2f h" % (
                    line.date, line.name or "", line.unit_amount
                )

    def _wallet_rounding_key(self, mode):
        """Registros que se redondean juntos: los de la misma solicitud.

        Aquí la solicitud es la tarea; otros módulos pueden usar la suya.
        """
        self.ensure_one()
        if mode == "request" and self.task_id:
            return ("task", self.task_id.id)
        return ("line", self.id)

    # ------------------------------------------------------------------
    # VALIDACIONES
    # ------------------------------------------------------------------
    def _check_wallet_reassignment_allowed(self, new_wallet_id):
        """Impide reasignar un timesheet a otra bolsa.

        Una vez vinculado a una bolsa, el consumo queda "congelado":
        - Mover a otra bolsa queda bloqueado para cualquier usuario (evita
          doble conteo y pérdida de trazabilidad del consumo reconocido).
        - Desvincular (poner a False) queda permitido solo para el grupo
          manager, como escape hatch ante errores de asignación.

        El contexto ``hour_wallet_force_reassign=True`` permite saltar la
        restricción; reservado para flujos internos (cron, migraciones).
        """
        if self.env.context.get("hour_wallet_force_reassign"):
            return
        is_manager = self.env.user.has_group(
            "hour_wallet.group_hour_wallet_manager"
        )
        for line in self:
            if not line.hour_wallet_id:
                continue
            if new_wallet_id and new_wallet_id != line.hour_wallet_id.id:
                raise UserError(
                    _(
                        "El timesheet '%(line)s' ya está vinculado a la bolsa "
                        "'%(wallet)s'. No es posible reasignarlo a otra bolsa."
                    )
                    % {
                        "line": line.display_name or line.name or line.id,
                        "wallet": line.hour_wallet_id.display_name,
                    }
                )
            if not new_wallet_id and not is_manager:
                raise UserError(
                    _(
                        "Solo un responsable de bolsas puede desvincular un "
                        "timesheet de la bolsa '%s'."
                    )
                    % line.hour_wallet_id.display_name
                )

    def action_unlink_from_wallet(self):
        """Desvincula la línea de su bolsa sin borrar el timesheet.

        La línea conserva su proyecto/tarea y queda disponible para
        asignarse de nuevo (a la misma bolsa u otra). El lock de
        ``_check_wallet_reassignment_allowed`` ya restringe esta acción
        al grupo manager.
        """
        lines_to_clear = self.filtered("hour_wallet_id")
        if lines_to_clear:
            lines_to_clear.write({"hour_wallet_id": False})
        return True

    @api.ondelete(at_uninstall=False)
    def _unlink_block_if_wallet_linked(self):
        """Impide borrar un timesheet ligado a una bolsa de horas.

        Protege el consumo ya reconocido: si el usuario quiere eliminar
        la línea, primero debe desvincularla de la bolsa (acción reservada
        al grupo manager). Así evitamos pérdidas silenciosas del consumo
        registrado.

        El contexto ``hour_wallet_force_reassign=True`` bypassa la regla
        para flujos internos (migraciones, cron).
        """
        if self.env.context.get("hour_wallet_force_reassign"):
            return
        linked = self.filtered("hour_wallet_id")
        if not linked:
            return
        wallets = ", ".join(
            sorted({line.hour_wallet_id.display_name for line in linked})
        )
        raise UserError(
            _(
                "No se puede eliminar un timesheet vinculado a una bolsa de "
                "horas (%s).\n"
                "Desvincúlelo primero desde el form de la bolsa "
                "(acción 'Desvincular') y luego elimínelo."
            )
            % wallets
        )

    def action_delete_from_wallet(self):
        """Elimina completamente la línea.

        Solo aplica a timesheets **sin tarea asignada** (consumos directos
        contra la bolsa). Si la línea tiene ``task_id``, se impide el
        borrado: hay que usar ``action_unlink_from_wallet`` para
        preservar el registro ligado a la tarea.

        El contexto ``hour_wallet_force_reassign`` bypassa el ondelete
        guard (``_unlink_block_if_wallet_linked``) porque esta acción
        es justamente el flujo explícito y auditado de eliminación;
        está ya restringida al grupo manager en la vista.
        """
        with_task = self.filtered("task_id")
        if with_task:
            raise UserError(
                _(
                    "No se puede eliminar un timesheet ligado a una tarea. "
                    "Use 'Desvincular' para mantenerlo en la tarea y liberar "
                    "las horas de la bolsa."
                )
            )
        self.with_context(hour_wallet_force_reassign=True).unlink()
        return True

    def _validate_wallet_consumption(self, delta_by_wallet):
        """Valida el consumo por bolsa.

        :param delta_by_wallet: dict {wallet: horas_delta_a_aplicar}
        """
        for wallet, delta in delta_by_wallet.items():
            if not wallet:
                continue
            if delta <= 0:
                continue
            wallet._check_consumption_allowed(delta)

    # ------------------------------------------------------------------
    # CREATE / WRITE / UNLINK
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._check_non_consuming()
        deltas = {}
        for line in lines:
            if line.hour_wallet_id and line.unit_amount:
                deltas.setdefault(line.hour_wallet_id, 0.0)
                deltas[line.hour_wallet_id] += line.unit_amount
        # Excluir el propio consumo ya registrado al validar: check_consumption_allowed
        # usa hours_consumed (stored). Como acabamos de crear, ya está dentro; validamos
        # que el total no haya roto límites.
        for wallet in deltas:
            wallet.invalidate_recordset([
                "hours_consumed",
                "hours_consumed_billable",
                "hours_consumed_non_billable",
                "hours_available",
            ])
        for wallet in deltas:
            # re-valida estado tras update
            own = lines.filtered(lambda line: line.hour_wallet_id == wallet)
            wallet._check_consumption_allowed(
                0.0, line=own, check_balance=any(own.mapped("consumes_wallet"))
            )
        lines._auto_assign_wallet()
        return lines

    def _check_non_consuming(self):
        # sudo: quien captura horas puede no tener acceso a las bolsas.
        for line in self.sudo():
            if (
                line.hour_wallet_id
                and not line.consumes_wallet
                and not line.hour_wallet_id.allow_non_consuming
            ):
                raise UserError(
                    _("La bolsa '%s' no permite horas sin cargo.")
                    % line.hour_wallet_id.display_name
                )

    def _auto_assign_wallet(self):
        """Asigna la bolsa al guardar, en los proyectos que lo piden.

        Nunca impide registrar el tiempo: si la bolsa no lo admite (saldo,
        vigencia), la hora queda sin bolsa.
        """
        # sudo: quien captura horas puede no tener acceso a las bolsas.
        for line in self.sudo():
            if line.hour_wallet_id or not line.project_id.auto_assign_wallet:
                continue
            wallet = line._default_wallet_for_line()
            if not wallet:
                continue
            try:
                with self.env.cr.savepoint():
                    line.write({"hour_wallet_id": wallet.id})
            except UserError:
                line.invalidate_recordset()
                wallet.invalidate_recordset()

    def _wallet_affected_by(self, vals):
        """Si el cambio puede mover el saldo o la vigencia de la hora.

        Sólo para los campos que importan según las reglas de la bolsa; los
        demás se validan siempre.
        """
        self.ensure_one()
        wallet = self.hour_wallet_id
        return ("date" in vals and wallet.use_work_date) or (
            "task_id" in vals and wallet.has_rounding
        )

    def write(self, vals):
        if "hour_wallet_id" in vals:
            self._check_wallet_reassignment_allowed(vals["hour_wallet_id"])
            if not vals["hour_wallet_id"] and "consumes_wallet" not in vals:
                # «Sin cargo» es de esa bolsa; la hora queda libre para otra.
                vals = dict(vals, consumes_wallet=True)
        tracked = ("hour_wallet_id", "unit_amount", "is_billable", "consumes_wallet")
        before = {}
        if any(k in vals for k in tracked):
            for line in self:
                before[line.id] = (line.hour_wallet_id, line.unit_amount)
        else:
            # sudo: quien captura horas puede no tener acceso a las bolsas.
            for line in self.sudo():
                if line.hour_wallet_id and line._wallet_affected_by(vals):
                    before[line.id] = (line.hour_wallet_id, line.unit_amount)
        res = super().write(vals)
        if "hour_wallet_id" in vals or "consumes_wallet" in vals:
            self._check_non_consuming()
        if before:
            touched = self.env["hour.wallet"]
            for line in self:
                old_wallet, old_amount = before.get(line.id, (False, 0.0))
                if old_wallet:
                    touched |= old_wallet
                if line.hour_wallet_id:
                    touched |= line.hour_wallet_id
            touched.invalidate_recordset([
                "hours_consumed",
                "hours_consumed_billable",
                "hours_consumed_non_billable",
                "hours_available",
            ])
            # Valida cada bolsa tocada (detecta agotamiento / vencimiento).
            check_date = "hour_wallet_id" in vals or "date" in vals
            if not any(k in vals for k in tracked):
                touched = touched.sudo()
            for wallet in touched:
                own = self.filtered(lambda line: line.hour_wallet_id == wallet)
                wallet._check_consumption_allowed(
                    0.0,
                    line=own if check_date else None,
                    check_balance=not own or any(own.mapped("consumes_wallet")),
                )
        return res
