# -*- coding: utf-8 -*-
from odoo import api, fields, models


class TimesheetsAnalysisReport(models.Model):
    """Los filtros de bolsa también salen en el análisis de horas.

    Sus búsquedas heredan la de las hojas de horas, así que necesita los
    mismos campos.
    """

    _inherit = "timesheets.analysis.report"

    hour_wallet_id = fields.Many2one("hour.wallet", string="Bolsa de horas", readonly=True)
    consumes_wallet = fields.Boolean(string="Consume bolsa", readonly=True)

    @api.model
    def _select(self):
        return super()._select() + """,
            A.hour_wallet_id AS hour_wallet_id,
            A.consumes_wallet AS consumes_wallet
        """
