# -*- coding: utf-8 -*-
from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError


class HourWalletRules(models.AbstractModel):
    _inherit = "hour.wallet.rules"

    @api.constrains("allow_non_consuming")
    def _check_no_charge_rules(self):
        for rec in self:
            if not rec.allow_non_consuming and any(rec.time_rule_ids.mapped("no_charge")):
                raise ValidationError(
                    _("Para tener tipos de hora sin cargo, active 'Permitir horas sin cargo'.")
                )


class HourWalletType(models.Model):
    _inherit = "hour.wallet.type"

    time_rule_ids = fields.One2many(
        "hour.wallet.time.rule", "wallet_type_id", string="Reglas por tipo de hora", copy=True
    )


class HourWallet(models.Model):
    _inherit = "hour.wallet"

    time_rule_ids = fields.One2many(
        "hour.wallet.time.rule", "wallet_id", string="Reglas por tipo de hora", copy=True
    )

    def _time_rule(self, time_type):
        """Regla de la bolsa para un tipo de hora, o vacío."""
        rules = self.sudo().time_rule_ids
        return rules.filtered(lambda r: time_type and r.time_type_id == time_type)

    @api.onchange("type_id")
    def _onchange_type_rules(self):
        res = super()._onchange_type_rules()
        if self.type_id and self.state == "draft":
            self.time_rule_ids = [Command.clear()] + [
                Command.create(
                    {
                        "time_type_id": rule.time_type_id.id,
                        "no_charge": rule.no_charge,
                        "rounding_mode": rule.rounding_mode,
                        "rounding_minimum": rule.rounding_minimum,
                        "rounding_step": rule.rounding_step,
                    }
                )
                for rule in self.type_id.time_rule_ids
            ]
        return res

    @api.depends("time_rule_ids.rounding_mode")
    def _compute_has_rounding(self):
        super()._compute_has_rounding()
        for rec in self:
            if any(r.rounding_mode in ("request", "line") for r in rec.time_rule_ids):
                rec.has_rounding = True

    @api.depends(
        "timesheet_ids.time_type_id",
        "time_rule_ids.time_type_id",
        "time_rule_ids.rounding_mode",
        "time_rule_ids.rounding_minimum",
        "time_rule_ids.rounding_step",
    )
    def _compute_hours_consumed(self):
        return super()._compute_hours_consumed()

    def _rounding_rule(self, line):
        rule = self._time_rule(line.time_type_id)
        if rule and rule.rounding_mode != "wallet":
            return rule.id, rule.rounding_mode, rule.rounding_minimum, rule.rounding_step
        return super()._rounding_rule(line)
