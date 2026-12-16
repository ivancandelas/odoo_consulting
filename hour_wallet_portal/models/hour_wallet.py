# -*- coding: utf-8 -*-
from odoo import api, fields, models


class HourWallet(models.Model):
    _inherit = "hour.wallet"

    portal_visible = fields.Boolean(
        string="Visible en el portal",
        help="Los contactos del cliente con acceso al portal ven la bolsa, su "
             "consumo y su reporte. Las bolsas en borrador nunca se muestran.",
    )

    @api.model
    def _portal_domain(self, partner):
        """Bolsas que puede ver un contacto: las publicadas de su empresa.

        El portal no tiene permisos sobre el modelo (tiene notas internas y
        precios); los controladores consultan siempre con este dominio.
        """
        return [
            ("partner_id", "=", partner.commercial_partner_id.id),
            ("portal_visible", "=", True),
            ("state", "!=", "draft"),
        ]
