# -*- coding: utf-8 -*-
{
    "name": "Hour Wallet - Reglas por tipo de hora",
    "version": "18.0.1.0.0",
    "summary": "El tipo de hora decide si consume la bolsa y con qué mínimo y fracción.",
    "author": "Ivan Candelas",
    "website": "https://nxscore.mx",
    "category": "Services/Timesheets",
    # AGPL porque depende de hr_timesheet_time_type (OCA, AGPL-3).
    "license": "AGPL-3",
    "depends": ["hour_wallet", "hr_timesheet_time_type"],
    "data": [
        "security/ir.model.access.csv",
        "views/hour_wallet_views.xml",
    ],
    "installable": True,
    "auto_install": False,
}
