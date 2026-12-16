# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_round

from .hour_wallet_rules import RULE_FIELDS


class HourWallet(models.Model):
    """Bolsa de horas vendida a un cliente.

    Representa un crédito de tiempo contratado por un partner, consumido por
    líneas de timesheet (account.analytic.line) vinculadas a esta bolsa.
    """

    _name = "hour.wallet"
    _description = "Bolsa de Horas"
    _inherit = [
        "mail.thread",
        "mail.activity.mixin",
        "portal.mixin",
        "hour.wallet.rules",
    ]
    _order = "date_end, name desc"
    _rec_name = "display_name"

    # ------------------------------------------------------------------
    # Identificación
    # ------------------------------------------------------------------
    name = fields.Char(
        string="Referencia",
        required=True,
        copy=False,
        readonly=True,
        index=True,
        default=lambda self: _("Nuevo"),
        tracking=True,
    )
    display_name = fields.Char(compute="_compute_display_name", store=True)
    description = fields.Char(string="Descripción", tracking=True)
    note = fields.Html(string="Notas internas")
    color = fields.Integer()
    active = fields.Boolean(default=True)

    # ------------------------------------------------------------------
    # Datos comerciales
    # ------------------------------------------------------------------
    partner_id = fields.Many2one(
        "res.partner",
        string="Cliente",
        required=True,
        tracking=True,
        index=True,
        domain="[('is_company', '=', True), ('parent_id', '=', False)]",
    )
    project_id = fields.Many2one(
        "project.project",
        string="Proyecto",
        tracking=True,
        domain="['|', ('partner_id', '=', partner_id), ('partner_id', '=', False)]",
        help="Proyecto asociado; si se define, se usa como sugerencia por defecto "
             "para los timesheets.",
    )
    type_id = fields.Many2one(
        "hour.wallet.type",
        string="Tipo de bolsa",
        tracking=True,
    )
    user_id = fields.Many2one(
        "res.users",
        string="Responsable interno",
        default=lambda self: self.env.user,
        tracking=True,
    )
    company_id = fields.Many2one(
        "res.company",
        default=lambda self: self.env.company,
        required=True,
        index=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        string="Moneda",
        default=lambda self: self.env.company.currency_id,
    )
    unit_price = fields.Monetary(
        string="Precio por hora (ref.)",
        currency_field="currency_id",
        help="Valor comercial de referencia; no implica facturación.",
    )
    amount_total = fields.Monetary(
        string="Valor total",
        currency_field="currency_id",
        compute="_compute_amount_total",
        store=True,
    )

    # ------------------------------------------------------------------
    # Volúmenes de horas
    # ------------------------------------------------------------------
    hours_purchased = fields.Float(
        string="Horas contratadas",
        required=True,
        default=0.0,
        tracking=True,
        digits=(12, 2),
    )
    extension_ids = fields.One2many(
        "hour.wallet.extension", "wallet_id", string="Horas adicionales",
    )
    hours_authorized = fields.Float(
        string="Horas adicionales autorizadas",
        compute="_compute_hours_total",
        store=True,
        digits=(12, 2),
    )
    hours_total = fields.Float(
        string="Horas totales",
        compute="_compute_hours_total",
        store=True,
        digits=(12, 2),
        help="Contratadas más adicionales autorizadas.",
    )
    hours_real = fields.Float(
        string="Tiempo real",
        compute="_compute_hours_consumed",
        store=True,
        digits=(12, 2),
        help="Tiempo registrado con cargo a la bolsa, antes de mínimos y fracciones.",
    )
    has_rounding = fields.Boolean(compute="_compute_has_rounding")
    hours_included = fields.Float(
        string="Horas sin cargo",
        compute="_compute_hours_consumed",
        store=True,
        digits=(12, 2),
        help="Horas registradas que no descuentan de la bolsa.",
    )
    hours_consumed = fields.Float(
        string="Horas consumidas",
        compute="_compute_hours_consumed",
        store=True,
        digits=(12, 2),
    )
    hours_consumed_billable = fields.Float(
        string="Horas consumidas (facturables)",
        compute="_compute_hours_consumed",
        store=True,
        digits=(12, 2),
    )
    hours_consumed_non_billable = fields.Float(
        string="Horas consumidas (no facturables)",
        compute="_compute_hours_consumed",
        store=True,
        digits=(12, 2),
    )
    hours_available = fields.Float(
        string="Horas disponibles",
        compute="_compute_hours_consumed",
        store=True,
        digits=(12, 2),
    )
    consumption_percent = fields.Float(
        string="% consumido",
        compute="_compute_hours_consumed",
        store=True,
        aggregator="avg",
    )
    low_balance = fields.Boolean(
        string="Saldo bajo",
        compute="_compute_hours_consumed",
        store=True,
    )

    # ------------------------------------------------------------------
    # Vigencia y estado
    # ------------------------------------------------------------------
    date_start = fields.Date(
        string="Fecha inicio",
        default=fields.Date.context_today,
        tracking=True,
    )
    date_end = fields.Date(string="Fecha vencimiento", tracking=True)
    days_to_expire = fields.Integer(
        string="Días para vencer",
        compute="_compute_days_to_expire",
    )

    state = fields.Selection(
        [
            ("draft", "Borrador"),
            ("active", "Activa"),
            ("exhausted", "Agotada"),
            ("expired", "Vencida"),
            ("closed", "Cerrada"),
        ],
        default="draft",
        required=True,
        tracking=True,
        copy=False,
        index=True,
    )

    # ------------------------------------------------------------------
    # Reglas de consumo y alertas
    # ------------------------------------------------------------------
    allow_overdraft = fields.Boolean(
        string="Permitir sobregiro",
        help="Si está activo, se permite consumir más horas de las contratadas "
             "(con advertencia). Úselo solo como excepción controlada.",
    )
    alerts_enabled = fields.Boolean(string="Alertas activas", default=True)
    alert_threshold_percent = fields.Float(
        string="Umbral alerta saldo bajo (%)",
        default=20.0,
        help="Porcentaje de horas restantes a partir del cual se emite alerta.",
    )
    alert_days_before_expiration = fields.Integer(
        string="Días alerta pre-vencimiento",
        default=7,
    )
    notify_customer = fields.Boolean(
        string="Avisar al cliente",
        help="Envía también un correo al cliente con cada alerta de la bolsa.",
    )
    notify_partner_ids = fields.Many2many(
        "res.partner",
        "hour_wallet_notify_partner_rel",
        "wallet_id",
        "partner_id",
        string="Contactos a avisar",
        help="Si se deja vacío, se avisa al cliente de la bolsa.",
    )
    low_balance_alert_sent = fields.Boolean(copy=False)
    expiration_alert_sent = fields.Boolean(copy=False)
    exhausted_alert_sent = fields.Boolean(copy=False)

    # ------------------------------------------------------------------
    # Relaciones
    # ------------------------------------------------------------------
    timesheet_ids = fields.One2many(
        "account.analytic.line",
        "hour_wallet_id",
        string="Consumos (timesheets)",
    )
    timesheet_count = fields.Integer(
        compute="_compute_timesheet_count",
        string="# Consumos",
    )

    # Gancho para futura integración comercial (sale_timesheet/sale_order).
    # No se declara dependencia para no acoplar la primera versión.

    # ==================================================================
    # COMPUTES
    # ==================================================================
    @api.depends("name", "partner_id")
    def _compute_display_name(self):
        for rec in self:
            parts = [rec.name or ""]
            if rec.partner_id:
                parts.append(rec.partner_id.display_name)
            rec.display_name = " - ".join(p for p in parts if p)

    @api.depends("rounding_mode")
    def _compute_has_rounding(self):
        for rec in self:
            rec.has_rounding = rec.rounding_mode != "none"

    @api.depends("hours_purchased", "extension_ids.hours")
    def _compute_hours_total(self):
        for rec in self:
            rec.hours_authorized = sum(rec.extension_ids.mapped("hours"))
            rec.hours_total = rec.hours_purchased + rec.hours_authorized

    @api.depends(
        "timesheet_ids.unit_amount",
        "timesheet_ids.hour_wallet_id",
        "timesheet_ids.is_billable",
        "timesheet_ids.consumes_wallet",
        "timesheet_ids.task_id",
        "hours_total",
        "alert_threshold_percent",
        "rounding_mode",
        "rounding_minimum",
        "rounding_step",
    )
    def _compute_hours_consumed(self):
        """Recalcula consumo, saldo, %, y flag de saldo bajo.

        Se usa _read_group para rendimiento en consultas por batch. El groupby
        adicional por `is_billable` permite obtener los desgloses facturable
        y no facturable en una sola query.
        """
        billable_by_wallet = {}
        non_billable_by_wallet = {}
        included_by_wallet = {}
        if self.ids:
            groups = self.env["account.analytic.line"]._read_group(
                domain=[("hour_wallet_id", "in", self.ids)],
                groupby=["hour_wallet_id", "is_billable", "consumes_wallet"],
                aggregates=["unit_amount:sum"],
            )
            for wallet, is_billable, consumes, amount in groups:
                wallet_id = wallet.id
                amount = amount or 0.0
                if not consumes:
                    included_by_wallet[wallet_id] = (
                        included_by_wallet.get(wallet_id, 0.0) + amount
                    )
                elif is_billable:
                    billable_by_wallet[wallet_id] = (
                        billable_by_wallet.get(wallet_id, 0.0) + amount
                    )
                else:
                    non_billable_by_wallet[wallet_id] = (
                        non_billable_by_wallet.get(wallet_id, 0.0) + amount
                    )
        for rec in self:
            billable = billable_by_wallet.get(rec.id, 0.0)
            non_billable = non_billable_by_wallet.get(rec.id, 0.0)
            rec.hours_real = float_round(billable + non_billable, precision_digits=2)
            rec.hours_included = float_round(
                included_by_wallet.get(rec.id, 0.0), precision_digits=2
            )
            if rec.has_rounding and rec.hours_real:
                billable, non_billable = rec._rounded_consumption()
            consumed = billable + non_billable
            rec.hours_consumed_billable = float_round(billable, precision_digits=2)
            rec.hours_consumed_non_billable = float_round(
                non_billable, precision_digits=2
            )
            rec.hours_consumed = float_round(consumed, precision_digits=2)
            rec.hours_available = float_round(
                rec.hours_total - consumed, precision_digits=2
            )
            if rec.hours_total:
                rec.consumption_percent = min(
                    100.0, (consumed / rec.hours_total) * 100.0
                )
            else:
                rec.consumption_percent = 0.0
            remaining_pct = 100.0 - rec.consumption_percent
            rec.low_balance = bool(
                rec.alerts_enabled
                and rec.hours_total
                and remaining_pct <= rec.alert_threshold_percent
                and rec.hours_available > 0
            )

    def _rounding_rule(self, line):
        """(ámbito, modo, mínimo, fracción) que aplica a una hora.

        Las horas de ámbitos distintos no se suman para redondear.
        """
        self.ensure_one()
        return False, self.rounding_mode, self.rounding_minimum, self.rounding_step

    def _rounded_consumption(self):
        """(facturables, no facturables) con mínimos y fracciones.

        El ajuste por redondeo de un grupo se carga a las facturables, salvo
        que el grupo no tenga ninguna.
        """
        self.ensure_one()
        groups = {}
        for line in self.env["account.analytic.line"].search(
            [("hour_wallet_id", "=", self._origin.id or self.id), ("consumes_wallet", "=", True)]
        ):
            rule = self._rounding_rule(line)
            group = groups.setdefault(
                (rule, line._wallet_rounding_key(rule[1])), [0.0, 0.0]
            )
            group[0 if line.is_billable else 1] += line.unit_amount
        billable = non_billable = 0.0
        for ((_scope, mode, minimum, step), _key), (amount, other) in groups.items():
            total = amount + other
            extra = 0.0
            if mode != "none":
                extra = self._round_hours(total, minimum, step) - total
            billable += amount + (extra if amount else 0.0)
            non_billable += other + (0.0 if amount else extra)
        return billable, non_billable

    @api.model
    def _round_hours(self, hours, minimum, step):
        """Aplica un mínimo y una fracción, en minutos, a un total de horas."""
        if hours <= 0:
            return hours
        # En minutos enteros: 0.1 h no es exacto en punto flotante.
        minutes = max(round(hours * 60), minimum)
        return -(-minutes // step) * step / 60.0

    @api.depends("timesheet_ids")
    def _compute_timesheet_count(self):
        data = {}
        if self.ids:
            groups = self.env["account.analytic.line"]._read_group(
                [("hour_wallet_id", "in", self.ids)],
                ["hour_wallet_id"],
                ["__count"],
            )
            data = {wallet.id: count for wallet, count in groups}
        for rec in self:
            rec.timesheet_count = data.get(rec.id, 0)

    @api.depends("unit_price", "hours_purchased")
    def _compute_amount_total(self):
        for rec in self:
            rec.amount_total = (rec.unit_price or 0.0) * (rec.hours_purchased or 0.0)

    @api.depends("date_end")
    def _compute_days_to_expire(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if rec.date_end:
                rec.days_to_expire = (rec.date_end - today).days
            else:
                rec.days_to_expire = 0

    # ==================================================================
    # CONSTRAINTS
    # ==================================================================
    @api.constrains("hours_purchased")
    def _check_hours_purchased(self):
        for rec in self:
            if rec.hours_purchased <= 0:
                raise ValidationError(
                    _("Las horas contratadas deben ser mayores que cero.")
                )

    @api.constrains("date_start", "date_end")
    def _check_dates(self):
        for rec in self:
            if rec.date_start and rec.date_end and rec.date_end < rec.date_start:
                raise ValidationError(
                    _("La fecha de vencimiento no puede ser anterior a la fecha de inicio.")
                )

    @api.constrains("allow_non_consuming")
    def _check_allow_non_consuming(self):
        for rec in self:
            if not rec.allow_non_consuming and rec.timesheet_ids.filtered(
                lambda line: not line.consumes_wallet
            ):
                raise ValidationError(
                    _("La bolsa '%s' ya tiene horas sin cargo.") % rec.display_name
                )

    @api.onchange("type_id")
    def _onchange_type_rules(self):
        """Propone las reglas del tipo mientras la bolsa está en borrador."""
        if self.type_id and self.state == "draft":
            for name in RULE_FIELDS:
                self[name] = self.type_id[name]

    @api.constrains("alert_threshold_percent")
    def _check_threshold(self):
        for rec in self:
            if not (0.0 <= rec.alert_threshold_percent <= 100.0):
                raise ValidationError(
                    _("El umbral de alerta debe estar entre 0 y 100.")
                )

    # ==================================================================
    # CREATE / WRITE
    # ==================================================================
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == _("Nuevo"):
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "hour.wallet"
                ) or _("Nuevo")
        return super().create(vals_list)

    # ==================================================================
    # LÓGICA DE NEGOCIO EXPUESTA
    # ==================================================================
    def _is_consumable(self):
        """Indica si la bolsa admite registrar nuevo consumo ahora mismo."""
        self.ensure_one()
        return self.state == "active"

    def _compute_overdraft_for(self, new_hours):
        """Calcula si añadir `new_hours` produciría sobregiro y por cuánto.

        Devuelve (would_overdraft: bool, overdraft_amount: float).
        Útil para flujos UX que necesitan avisar antes de validar
        (ej. wizard de asignación con confirmación explícita). No
        sustituye a `_check_consumption_allowed`, que sigue siendo
        la red de seguridad del modelo.
        """
        self.ensure_one()
        projected = self.hours_consumed + (new_hours or 0.0)
        overflow = projected - self.hours_total
        if float_compare(overflow, 0.0, precision_digits=2) > 0:
            return True, float_round(overflow, precision_digits=2)
        return False, 0.0

    def _capture_deadline(self):
        """Último día en que se puede capturar, o False si no tiene vencimiento."""
        self.ensure_one()
        if self.date_end and self.use_work_date:
            return self.date_end + timedelta(days=self.capture_grace_days)
        return self.date_end

    def _covers_date(self, date):
        """Si el trabajo de ese día puede ir a la bolsa."""
        self.ensure_one()
        return not self.use_work_date or not (
            (self.date_start and date < self.date_start)
            or (self.date_end and date > self.date_end)
        )

    def _work_date_domain(self):
        """Dominio de horas que caen en la vigencia (vacío sin la regla)."""
        self.ensure_one()
        domain = []
        if self.use_work_date and self.date_start:
            domain.append(("date", ">=", self.date_start))
        if self.use_work_date and self.date_end:
            domain.append(("date", "<=", self.date_end))
        return domain

    def _is_correction(self):
        """Si se está aplicando una corrección autorizada (ver el asistente).

        El contexto no basta: lo puede mandar cualquiera.
        """
        self.ensure_one()
        return bool(
            self.env.context.get("hour_wallet_correction")
            and self.allow_corrections
            and self.env.user.has_group("hour_wallet.group_hour_wallet_manager")
        )

    def _check_consumption_allowed(self, new_hours, line=None, check_balance=True):
        """Valida que se pueda consumir `new_hours` adicionales.

        Lanza UserError si el consumo no es permitido.
        Esta API es usada por la extensión de account.analytic.line.

        :param line: horas que se registran, para revisar su fecha
        :param check_balance: False si no aumentan el consumo
        """
        self.ensure_one()
        if not self._is_correction():
            self._check_capture_allowed(line)
        if check_balance:
            self._check_balance(new_hours)

    def _check_capture_allowed(self, line=None):
        self.ensure_one()
        today = fields.Date.context_today(self)
        deadline = self._capture_deadline()
        if self.state in ("closed",):
            raise UserError(
                _("La bolsa '%s' está cerrada y no admite más consumos.") % self.display_name
            )
        if self.state == "draft":
            raise UserError(
                _("La bolsa '%s' está en borrador. Actívela antes de registrar consumo.")
                % self.display_name
            )
        if self.state == "expired" or (deadline and deadline < today):
            raise UserError(
                _("La bolsa '%s' está vencida (fecha fin %s).")
                % (self.display_name, self.date_end)
            )
        for rec in line or ():
            if not self._covers_date(rec.date):
                raise UserError(
                    _(
                        "El trabajo del %(date)s está fuera de la vigencia de la bolsa "
                        "'%(name)s' (%(start)s a %(end)s)."
                    )
                    % {
                        "date": rec.date,
                        "name": self.display_name,
                        "start": self.date_start or "…",
                        "end": self.date_end or "…",
                    }
                )

    def _check_balance(self, new_hours):
        self.ensure_one()
        # Saldo proyectado tras aplicar este cambio
        projected_consumed = self.hours_consumed + new_hours
        overflow = projected_consumed - self.hours_total
        if float_compare(overflow, 0.0, precision_digits=2) > 0 and not self.allow_overdraft:
            raise UserError(
                _(
                    "No hay saldo suficiente en la bolsa '%(name)s'.\n"
                    "Contratadas: %(p).2f h · Consumidas: %(c).2f h · "
                    "Disponibles: %(a).2f h · Intento consumir: %(n).2f h."
                )
                % {
                    "name": self.display_name,
                    "p": self.hours_total,
                    "c": self.hours_consumed,
                    "a": self.hours_available,
                    "n": new_hours,
                }
            )

    # ==================================================================
    # TRANSICIONES DE ESTADO
    # ==================================================================
    def action_confirm(self):
        for rec in self:
            if rec.state != "draft":
                raise UserError(_("Solo se pueden activar bolsas en borrador."))
            if not rec.hours_purchased:
                raise UserError(_("Debe indicar las horas contratadas."))
            rec.state = "active"
        return True

    def action_close(self):
        for rec in self:
            if rec.state == "closed":
                continue
            rec.state = "closed"
        return True

    def action_reset_to_draft(self):
        for rec in self:
            if rec.timesheet_ids:
                raise UserError(
                    _("No es posible volver a borrador una bolsa con consumos registrados.")
                )
            rec.state = "draft"
        return True

    def action_reopen(self):
        for rec in self:
            if rec.state not in ("closed", "exhausted", "expired"):
                continue
            rec.state = "active"
            rec.low_balance_alert_sent = False
            rec.expiration_alert_sent = False
            rec.exhausted_alert_sent = False
        return True

    # ==================================================================
    # ACCIONES UI
    # ==================================================================
    def action_view_timesheets(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "hr_timesheet.timesheet_action_all"
        )
        action["domain"] = [("hour_wallet_id", "=", self.id)]
        action["context"] = {
            "default_hour_wallet_id": self.id,
            "default_partner_id": self.partner_id.id,
            "default_project_id": self.project_id.id,
        }
        return action

    def action_open_report_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Generar reporte de consumo"),
            "res_model": "hour.wallet.report.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_wallet_ids": [(6, 0, self.ids)],
                "default_partner_id": self.partner_id.id,
            },
        }

    def action_open_correction_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Corregir consumo"),
            "res_model": "hour.wallet.correction.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_wallet_id": self.id},
        }

    def action_open_assign_timesheets_wizard(self):
        self.ensure_one()
        if not self._is_consumable():
            raise UserError(
                _(
                    "La bolsa '%s' no admite nuevos consumos en su estado actual."
                )
                % self.display_name
            )
        return {
            "type": "ir.actions.act_window",
            "name": _("Asignar timesheets a bolsa"),
            "res_model": "hour.wallet.assign.timesheets.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_wallet_id": self.id},
        }

    # ==================================================================
    # CRON: ESTADOS Y ALERTAS
    # ==================================================================
    @api.model
    def _cron_update_states_and_alerts(self):
        """Transiciones automáticas + envío de alertas.

        - Vencidas: date_end < today y activa → expired
        - Agotadas: hours_available <= 0 y activa → exhausted
        - Alertas: saldo bajo / pre-vencimiento.
        """
        today = fields.Date.context_today(self)
        wallets = self.search([("state", "=", "active")])
        for wallet in wallets:
            # Vencimiento
            deadline = wallet._capture_deadline()
            if deadline and deadline < today:
                wallet.state = "expired"
                wallet._notify_alert("expired")
                continue
            # Agotamiento (sin overdraft)
            if (
                float_compare(wallet.hours_available, 0.0, precision_digits=2) <= 0
                and not wallet.allow_overdraft
            ):
                wallet.state = "exhausted"
                wallet._notify_alert("exhausted")
                continue
            if not wallet.alerts_enabled:
                continue
            # Saldo bajo
            if wallet.low_balance and not wallet.low_balance_alert_sent:
                wallet._notify_alert("low_balance")
                wallet.low_balance_alert_sent = True
            # Pre-vencimiento
            if wallet.date_end and wallet.alert_days_before_expiration:
                days_left = (wallet.date_end - today).days
                if (
                    0 <= days_left <= wallet.alert_days_before_expiration
                    and not wallet.expiration_alert_sent
                ):
                    wallet._notify_alert("expiring")
                    wallet.expiration_alert_sent = True

    def _notify_alert(self, kind):
        """Publica un mensaje en el chatter y crea una actividad para el responsable."""
        self.ensure_one()
        mapping = {
            "low_balance": (
                _("Saldo bajo en la bolsa"),
                _("La bolsa %(n)s alcanzó saldo bajo: %(a).2f h disponibles de %(p).2f h.")
                % {"n": self.display_name, "a": self.hours_available, "p": self.hours_total},
            ),
            "expiring": (
                _("Bolsa por vencer"),
                _("La bolsa %(n)s vence el %(d)s (%(days)s días).")
                % {"n": self.display_name, "d": self.date_end, "days": self.days_to_expire},
            ),
            "expired": (
                _("Bolsa vencida"),
                _("La bolsa %(n)s se marcó como vencida.") % {"n": self.display_name},
            ),
            "exhausted": (
                _("Bolsa agotada"),
                _("La bolsa %(n)s se marcó como agotada.") % {"n": self.display_name},
            ),
        }
        subject, body = mapping.get(kind, (_("Alerta"), ""))
        self.message_post(body=body, subject=subject)
        if self.notify_customer:
            self._notify_customer(subject, body)
        if self.user_id:
            self.activity_schedule(
                "mail.mail_activity_data_warning",
                summary=subject,
                note=body,
                user_id=self.user_id.id,
            )

    def _notify_customer(self, subject, body):
        """Envía la alerta por correo a los contactos del cliente."""
        self.ensure_one()
        template = self.env.ref(
            "hour_wallet.mail_template_hour_wallet_alert", raise_if_not_found=False
        )
        partners = (self.notify_partner_ids or self.partner_id).filtered("email")
        if template and partners:
            template.with_context(alert_subject=subject, alert_body=body).send_mail(
                self.id, email_values={"recipient_ids": [(6, 0, partners.ids)]}
            )

    # ==================================================================
    # PORTAL
    # ==================================================================
    def _compute_access_url(self):
        super()._compute_access_url()
        for rec in self:
            rec.access_url = "/my/hour_wallet/%s" % rec.id
