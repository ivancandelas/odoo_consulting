# -*- coding: utf-8 -*-
from odoo import fields, http
from odoo.http import content_disposition, request

from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager


class HourWalletPortal(CustomerPortal):
    def _hour_wallets(self):
        """Modelo y dominio de las bolsas del usuario.

        Con sudo, porque el portal no tiene permisos sobre ellas: toda consulta
        lleva este dominio.
        """
        Wallet = request.env["hour.wallet"].sudo()
        return Wallet, Wallet._portal_domain(request.env.user.partner_id)

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if "hour_wallet_count" in counters:
            Wallet, domain = self._hour_wallets()
            values["hour_wallet_count"] = Wallet.search_count(domain)
        return values

    @http.route(
        ["/my/hour_wallets", "/my/hour_wallets/page/<int:page>"],
        type="http", auth="user", website=True,
    )
    def portal_my_hour_wallets(self, page=1, **kw):
        Wallet, domain = self._hour_wallets()
        pager = portal_pager(
            url="/my/hour_wallets",
            total=Wallet.search_count(domain),
            page=page,
            step=self._items_per_page,
        )
        values = self._prepare_portal_layout_values()
        values.update(
            wallets=Wallet.search(
                domain, order="date_start desc, id desc",
                limit=self._items_per_page, offset=pager["offset"],
            ),
            states=dict(Wallet._fields["state"]._description_selection(request.env)),
            page_name="hour_wallet",
            pager=pager,
            default_url="/my/hour_wallets",
        )
        return request.render("hour_wallet_portal.portal_my_hour_wallets", values)

    @http.route("/my/hour_wallet/<int:wallet_id>", type="http", auth="user", website=True)
    def portal_my_hour_wallet(self, wallet_id, report=False, **kw):
        Wallet, domain = self._hour_wallets()
        wallet = Wallet.search(domain + [("id", "=", wallet_id)])
        if not wallet:
            return request.redirect("/my/hour_wallets")
        if report:
            return self._hour_wallet_report(wallet)
        lines = wallet.timesheet_ids.sorted(lambda line: (line.date, line.id), reverse=True)
        values = self._prepare_portal_layout_values()
        values.update(
            wallet=wallet,
            charged=lines.filtered("consumes_wallet"),
            included=lines.filtered(lambda line: not line.consumes_wallet),
            states=dict(Wallet._fields["state"]._description_selection(request.env)),
            page_name="hour_wallet",
        )
        return request.render("hour_wallet_portal.portal_my_hour_wallet", values)

    def _hour_wallet_report(self, wallet):
        """El mismo PDF que se envía por correo, con todo el consumo."""
        dates = wallet.timesheet_ids.mapped("date")
        today = fields.Date.context_today(wallet)
        wizard = request.env["hour.wallet.report.wizard"].sudo().create(
            {
                "partner_id": wallet.partner_id.id,
                "wallet_ids": [(6, 0, wallet.ids)],
                "date_from": min(dates + [wallet.date_start or today]),
                "date_to": max(dates + [wallet.date_end or today]),
            }
        )
        pdf = request.env["ir.actions.report"].sudo()._render_qweb_pdf(
            "hour_wallet.action_report_hour_wallet_consumption", wizard.ids
        )[0]
        return request.make_response(
            pdf,
            headers=[
                ("Content-Type", "application/pdf"),
                ("Content-Length", len(pdf)),
                (
                    "Content-Disposition",
                    content_disposition("%s.pdf" % wallet.name.replace("/", "-")),
                ),
            ],
        )
