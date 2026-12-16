# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class HourWalletTimeRule(models.Model):
    """Cómo se carga a la bolsa un tipo de hora.

    La tiene la bolsa, que es donde aplica, o el tipo de bolsa, de donde se
    copia. Los tipos de hora sin regla siguen las de la bolsa.
    """

    _name = "hour.wallet.time.rule"
    _description = "Regla de bolsa de horas por tipo de hora"
    _order = "id"

    wallet_id = fields.Many2one("hour.wallet", string="Bolsa", index=True, ondelete="cascade")
    wallet_type_id = fields.Many2one(
        "hour.wallet.type", string="Tipo de bolsa", index=True, ondelete="cascade"
    )
    time_type_id = fields.Many2one(
        "project.time.type", string="Tipo de hora", required=True, ondelete="restrict"
    )
    no_charge = fields.Boolean(
        string="Sin cargo",
        help="Las horas de este tipo no descuentan de la bolsa. Aplica a las que "
             "se registren a partir de ahora; las anteriores no cambian.",
    )
    rounding_mode = fields.Selection(
        [
            ("wallet", "El de la bolsa"),
            ("none", "Sin redondeo"),
            ("request", "Por solicitud (tarea)"),
            ("line", "Por registro"),
        ],
        string="Redondeo",
        default="wallet",
        required=True,
        help="Con redondeo propio, las horas de este tipo no se suman con las "
             "demás de la misma tarea.",
    )
    rounding_minimum = fields.Integer(string="Mínimo (minutos)", default=15)
    rounding_step = fields.Integer(string="Fracción (minutos)", default=15)

    @api.constrains("wallet_id", "wallet_type_id", "time_type_id", "no_charge",
                    "rounding_mode", "rounding_minimum", "rounding_step")
    def _check_rule(self):
        for rule in self:
            owner = rule.wallet_id or rule.wallet_type_id
            if len(owner.time_rule_ids.filtered(
                lambda r: r.time_type_id == rule.time_type_id
            )) > 1:
                raise ValidationError(
                    _("El tipo de hora '%s' tiene más de una regla.")
                    % rule.time_type_id.display_name
                )
            if rule.rounding_mode in ("request", "line") and (
                rule.rounding_step <= 0 or rule.rounding_minimum < 0
            ):
                raise ValidationError(
                    _("La fracción debe ser mayor que cero y el mínimo no puede ser negativo.")
                )
        self.wallet_id._check_no_charge_rules()
        self.wallet_type_id._check_no_charge_rules()
