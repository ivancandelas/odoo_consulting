# -*- coding: utf-8 -*-
{
    "name": "Hour Wallet - Portal del cliente",
    "version": "18.0.1.0.0",
    "summary": "El cliente consulta en el portal sus bolsas de horas y descarga su reporte.",
    "author": "Ivan Candelas",
    "website": "https://nxscore.mx",
    "category": "Services/Timesheets",
    "license": "LGPL-3",
    "depends": ["hour_wallet", "portal"],
    "data": [
        "views/hour_wallet_views.xml",
        "views/portal_templates.xml",
    ],
    "installable": True,
    "auto_install": False,
}
