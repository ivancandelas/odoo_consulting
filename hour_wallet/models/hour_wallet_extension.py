# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class HourWalletExtension(models.Model):
    """Horas adicionales que el cliente autorizó sobre una bolsa."""

    _name = "hour.wallet.extension"
    _description = "Horas adicionales autorizadas"
    _order = "date desc, id desc"

    wallet_id = fields.Many2one(
        "hour.wallet", string="Bolsa", required=True, index=True, ondelete="cascade",
    )
    company_id = fields.Many2one(related="wallet_id.company_id", store=True)
    currency_id = fields.Many2one(related="wallet_id.currency_id")
    hours = fields.Float(string="Horas", required=True, digits=(12, 2))
    date = fields.Date(
        string="Fecha", required=True, default=fields.Date.context_today,
    )
    authorized_by_id = fields.Many2one(
        "res.partner",
        string="Autorizó (cliente)",
        required=True,
        help="Persona del cliente que autorizó las horas adicionales.",
    )
    unit_price = fields.Monetary(string="Precio por hora", currency_field="currency_id")
    note = fields.Char(string="Comentario")
    evidence = fields.Binary(string="Comprobante", attachment=True)
    evidence_name = fields.Char()

    @api.constrains("hours")
    def _check_hours(self):
        for rec in self:
            if rec.hours <= 0:
                raise ValidationError(_("Las horas autorizadas deben ser mayores que cero."))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            wallet = rec.wallet_id
            if wallet.state not in ("active", "exhausted"):
                raise UserError(
                    _("Sólo se autorizan horas adicionales en bolsas activas o agotadas.")
                )
            wallet.message_post(
                body=_("Horas adicionales autorizadas por %(who)s: %(h).2f h.")
                % {"who": rec.authorized_by_id.display_name, "h": rec.hours}
            )
            # Agotada y con saldo otra vez: sigue activa.
            if wallet.state == "exhausted" and wallet.hours_available > 0:
                wallet.action_reopen()
            elif not wallet.low_balance:
                # Con más saldo, la próxima vez que baje se avisa de nuevo.
                wallet.low_balance_alert_sent = False
        return records

    def unlink(self):
        for rec in self:
            rec.wallet_id.message_post(
                body=_("Se eliminó una autorización de %(h).2f h de %(who)s.")
                % {"who": rec.authorized_by_id.display_name, "h": rec.hours}
            )
        return super().unlink()
