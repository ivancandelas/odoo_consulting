# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

RULE_FIELDS = (
    "use_work_date",
    "capture_grace_days",
    "allow_non_consuming",
    "allow_corrections",
    "rounding_mode",
    "rounding_minimum",
    "rounding_step",
)


class HourWalletRules(models.AbstractModel):
    """Reglas opcionales de consumo.

    Las tiene la bolsa, que es donde aplican, y el tipo de bolsa, de donde se
    proponen. Todas vienen apagadas: sin activarlas, la bolsa se comporta como
    antes de que existieran.
    """

    _name = "hour.wallet.rules"
    _description = "Reglas de consumo de bolsas de horas"

    use_work_date = fields.Boolean(
        string="Validar por fecha del trabajo",
        help="El trabajo debe caer dentro de la vigencia de la bolsa, y se puede "
             "capturar algunos días después del vencimiento. Apagado, sólo se "
             "revisa que la bolsa no esté vencida el día de la captura.",
    )
    capture_grace_days = fields.Integer(
        string="Días de gracia para capturar",
        default=5,
        help="Días después del vencimiento en que todavía se puede registrar "
             "trabajo hecho durante la vigencia.",
    )
    allow_non_consuming = fields.Boolean(
        string="Permitir horas sin cargo",
        help="Permite registrar horas que no descuentan de la bolsa (garantía, "
             "soporte incluido en una cuota). Se muestran aparte en el reporte.",
    )
    allow_corrections = fields.Boolean(
        string="Permitir correcciones",
        help="Un administrador puede corregir consumos con la bolsa cerrada o "
             "vencida, indicando el motivo.",
    )
    rounding_mode = fields.Selection(
        [
            ("none", "Sin redondeo"),
            ("request", "Por solicitud (tarea)"),
            ("line", "Por registro"),
        ],
        string="Redondeo",
        default="none",
        required=True,
        help="Por solicitud: se suma el tiempo de todos los registros de la misma "
             "tarea y se redondea el total. Por registro: cada uno se redondea "
             "por separado. La hoja de horas siempre conserva el tiempo real.",
    )
    rounding_minimum = fields.Integer(string="Mínimo (minutos)", default=30)
    rounding_step = fields.Integer(string="Fracción (minutos)", default=30)

    @api.constrains("capture_grace_days", "rounding_mode", "rounding_minimum", "rounding_step")
    def _check_rules(self):
        for rec in self:
            if rec.capture_grace_days < 0:
                raise ValidationError(_("Los días de gracia no pueden ser negativos."))
            if rec.rounding_mode != "none" and (
                rec.rounding_step <= 0 or rec.rounding_minimum < 0
            ):
                raise ValidationError(
                    _("La fracción debe ser mayor que cero y el mínimo no puede ser negativo.")
                )
