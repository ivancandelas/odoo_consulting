# -*- coding: utf-8 -*-
from odoo import api, models


class AccountAnalyticLine(models.Model):
    _inherit = "account.analytic.line"

    @api.onchange("time_type_id", "hour_wallet_id")
    def _onchange_time_type_charge(self):
        for line in self:
            if line.sudo().hour_wallet_id.time_rule_ids:
                line.consumes_wallet = not line._wallet_time_rule().no_charge

    def _wallet_time_rule(self):
        self.ensure_one()
        return self.sudo().hour_wallet_id._time_rule(self.sudo().time_type_id)

    def _charge_after(self, vals):
        """Valor de «Consume bolsa» tras el cambio, o None si no cambia.

        El tipo decide al registrar la hora, cambiar su tipo o asignarle bolsa;
        después se puede cambiar a mano.
        """
        self.ensure_one()
        line = self.sudo()
        wallet, time_type = line.hour_wallet_id, line.time_type_id
        if "hour_wallet_id" in vals:
            wallet = wallet.browse(vals["hour_wallet_id"] or [])
        if "time_type_id" in vals:
            time_type = time_type.browse(vals["time_type_id"] or [])
        if not wallet or (wallet, time_type) == (line.hour_wallet_id, line.time_type_id):
            return None
        if wallet._time_rule(time_type).no_charge:
            return False
        return True if line._wallet_time_rule().no_charge else None

    @api.model_create_multi
    def create(self, vals_list):
        Wallet = self.env["hour.wallet"]
        TimeType = self.env["project.time.type"]
        context = self.env.context
        new_list = []
        for vals in vals_list:
            if "consumes_wallet" not in vals:
                wallet = Wallet.browse(
                    vals.get("hour_wallet_id", context.get("default_hour_wallet_id")) or []
                )
                time_type = TimeType.browse(
                    vals.get("time_type_id", context.get("default_time_type_id")) or []
                )
                if wallet and wallet._time_rule(time_type).no_charge:
                    vals = dict(vals, consumes_wallet=False)
            new_list.append(vals)
        return super().create(new_list)

    def write(self, vals):
        if "consumes_wallet" in vals or not {"time_type_id", "hour_wallet_id"} & set(vals):
            return super().write(vals)
        groups = {}
        for line in self:
            charge = line._charge_after(vals)
            groups[charge] = groups.get(charge, self.browse()) | line
        for charge, lines in groups.items():
            super(AccountAnalyticLine, lines).write(
                vals if charge is None else dict(vals, consumes_wallet=charge)
            )
        return True

    def _wallet_affected_by(self, vals):
        return super()._wallet_affected_by(vals) or (
            "time_type_id" in vals and bool(self.hour_wallet_id.time_rule_ids)
        )
