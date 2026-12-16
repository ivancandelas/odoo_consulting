# -*- coding: utf-8 -*-
from odoo import api, models


class HourWalletAssignTimesheetsWizard(models.TransientModel):
    _inherit = "hour.wallet.assign.timesheets.wizard"

    @api.depends("wallet_id", "line_ids.time_type_id")
    def _compute_total_selected_hours(self):
        """Los tipos sin cargo no descuentan, así que no cuentan para el saldo."""
        super()._compute_total_selected_hours()
        for wiz in self:
            wiz.total_selected_hours -= sum(
                line.unit_amount
                for line in wiz.line_ids
                if line.consumes_wallet
                and wiz.wallet_id._time_rule(line.time_type_id).no_charge
            )
