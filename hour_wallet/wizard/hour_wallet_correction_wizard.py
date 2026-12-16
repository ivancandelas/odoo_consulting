# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare


class HourWalletCorrectionWizard(models.TransientModel):
    """Corrige un consumo, con motivo, aunque la bolsa ya no admita capturas."""

    _name = "hour.wallet.correction.wizard"
    _description = "Corregir consumo de bolsa de horas"

    wallet_id = fields.Many2one("hour.wallet", string="Bolsa", required=True, readonly=True)
    partner_id = fields.Many2one(related="wallet_id.partner_id")
    allow_non_consuming = fields.Boolean(related="wallet_id.allow_non_consuming")
    action = fields.Selection(
        [
            ("hours", "Cambiar las horas"),
            ("no_charge", "Dejar sin cargo a la bolsa"),
            ("charge", "Cargar a la bolsa"),
            ("unlink", "Desvincular de la bolsa"),
            ("assign", "Agregar una hora que faltó"),
        ],
        string="Corrección",
        required=True,
        default="hours",
    )
    line_id = fields.Many2one(
        "account.analytic.line",
        string="Consumo",
        domain="[('hour_wallet_id', '=', wallet_id)]",
    )
    free_line_id = fields.Many2one(
        "account.analytic.line",
        string="Hora sin bolsa",
        domain="[('hour_wallet_id', '=', False), ('project_id.partner_id', '=', partner_id)]",
    )
    new_hours = fields.Float(string="Horas correctas")
    reason = fields.Text(string="Motivo", required=True)

    def _describe(self, line):
        self.ensure_one()
        if line.hour_wallet_id != self.wallet_id:
            charge = _("fuera de la bolsa")
        elif line.consumes_wallet:
            charge = _("con cargo")
        else:
            charge = _("sin cargo")
        return _("%(h).2f h, %(charge)s") % {"h": line.unit_amount, "charge": charge}

    def action_apply(self):
        self.ensure_one()
        wallet = self.wallet_id
        if not self.env.user.has_group("hour_wallet.group_hour_wallet_manager"):
            raise AccessError(_("Sólo un administrador de bolsas puede corregir consumos."))
        if not wallet.allow_corrections:
            raise UserError(_("La bolsa '%s' no permite correcciones.") % wallet.display_name)
        if not (self.reason or "").strip():
            raise UserError(_("Indique el motivo de la corrección."))
        assign = self.action == "assign"
        line = self.free_line_id if assign else self.line_id
        if not line or (not assign and line.hour_wallet_id != wallet):
            raise UserError(_("Seleccione el consumo a corregir."))
        if assign and (
            line.hour_wallet_id or line.wallet_partner_id != wallet.partner_id
        ):
            raise UserError(_("La hora ya tiene bolsa o es de otro cliente."))

        if self.action == "hours":
            if float_compare(self.new_hours, 0.0, precision_digits=2) <= 0:
                raise UserError(_("Las horas correctas deben ser mayores que cero."))
            vals = {"unit_amount": self.new_hours}
        else:
            vals = {
                "no_charge": {"consumes_wallet": False},
                "charge": {"consumes_wallet": True},
                "unlink": {"hour_wallet_id": False},
                "assign": {"hour_wallet_id": wallet.id},
            }[self.action]
        before = self._describe(line)
        line.with_context(hour_wallet_correction=True).write(vals)
        wallet.message_post(
            body=_(
                "Corrección en «%(line)s» del %(date)s: de %(before)s a %(after)s. "
                "Motivo: %(reason)s"
            )
            % {
                "line": line.name or "",
                "date": line.date,
                "before": before,
                "after": self._describe(line),
                "reason": self.reason,
            }
        )
        return {"type": "ir.actions.act_window_close"}
