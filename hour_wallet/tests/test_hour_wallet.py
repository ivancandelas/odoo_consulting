# -*- coding: utf-8 -*-
from datetime import date

from freezegun import freeze_time

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


class HourWalletCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.manager = new_test_user(
            cls.env, "wallet_manager",
            groups="hour_wallet.group_hour_wallet_manager,hr_timesheet.group_timesheet_manager",
        )
        cls.user = new_test_user(
            cls.env, "wallet_user",
            groups="hour_wallet.group_hour_wallet_user,hr_timesheet.group_hr_timesheet_approver",
        )
        cls.partner = cls.env["res.partner"].create(
            {"name": "Cliente", "is_company": True, "email": "cliente@example.com"}
        )
        cls.project = cls.env["project.project"].create(
            {"name": "Soporte", "partner_id": cls.partner.id, "allow_timesheets": True}
        )
        cls.task, cls.task2 = cls.env["project.task"].create(
            [{"name": n, "project_id": cls.project.id} for n in ("Uno", "Dos")]
        )
        cls.employee = cls.env["hr.employee"].create({"name": "Consultor"})

    def wallet(self, start="2026-11-01", end="2026-11-30", hours=10, active=True, **vals):
        wallet = self.env["hour.wallet"].create(
            {
                "partner_id": self.partner.id,
                "hours_purchased": hours,
                "date_start": start,
                "date_end": end,
                **vals,
            }
        )
        if active:
            wallet.action_confirm()
        return wallet

    def line(self, wallet, hours=1, day="2026-11-15", **vals):
        return self.env["account.analytic.line"].create(
            {
                "name": "Trabajo",
                "project_id": self.project.id,
                "employee_id": self.employee.id,
                "unit_amount": hours,
                "date": day,
                "hour_wallet_id": wallet.id if wallet else False,
                **vals,
            }
        )

    def correct(self, wallet, action, line=None, user=None, reason="Error de captura", **vals):
        field = "free_line_id" if action == "assign" else "line_id"
        return self.env["hour.wallet.correction.wizard"].with_user(user or self.manager).create(
            {"wallet_id": wallet.id, "action": action, field: line.id, "reason": reason, **vals}
        ).action_apply()


@tagged("post_install", "-at_install")
class TestDefaults(HourWalletCase):
    """Sin activar nada, la bolsa se comporta como siempre."""

    def test_balance(self):
        with freeze_time("2026-11-15"):
            wallet = self.wallet()
            self.line(wallet, 5)
            self.line(wallet, 3.5, is_billable=False)
        self.assertEqual(
            (wallet.hours_consumed, wallet.hours_consumed_billable,
             wallet.hours_consumed_non_billable, wallet.hours_available),
            (8.5, 5, 3.5, 1.5),
        )
        self.assertEqual((wallet.hours_total, wallet.hours_real, wallet.hours_included), (10, 8.5, 0))
        self.assertTrue(wallet.low_balance)
        self.assertEqual(wallet.timesheet_count, 2)

    def test_small_entries_are_not_rounded(self):
        with freeze_time("2026-11-15"):
            wallet = self.wallet()
            self.line(wallet, 0.1)
        self.assertEqual(wallet.hours_consumed, 0.1)

    def test_overdraft(self):
        with freeze_time("2026-11-15"):
            with self.assertRaises(UserError):
                self.line(self.wallet(), 11)
            wallet = self.wallet(allow_overdraft=True)
            self.line(wallet, 11)
        self.assertEqual(wallet.hours_available, -1)

    def test_the_capture_day_counts(self):
        wallet, december = self.wallet(), self.wallet("2026-12-01", "2026-12-31")
        with freeze_time("2026-12-01"):
            with self.assertRaises(UserError):
                self.line(wallet, day="2026-11-30")
            self.line(december, day="2026-11-30")
            wallet._cron_update_states_and_alerts()
        self.assertEqual(wallet.state, "expired")

    def test_options_are_off(self):
        with freeze_time("2026-11-15"):
            wallet = self.wallet()
            with self.assertRaises(UserError):
                self.line(wallet, consumes_wallet=False)
            line = self.line(wallet)
            wallet.action_close()
            with self.assertRaises(UserError):
                self.correct(wallet, "unlink", line)
            self.assertFalse(self.line(False).hour_wallet_id)

    def test_linked_line_is_protected(self):
        with freeze_time("2026-11-15"):
            line = self.line(self.wallet())
            with self.assertRaises(UserError):
                line.unlink()
            with self.assertRaises(UserError):
                line.hour_wallet_id = self.wallet()


@tagged("post_install", "-at_install")
class TestRules(HourWalletCase):
    def test_work_date(self):
        wallet = self.wallet(use_work_date=True)
        december = self.wallet("2026-12-01", "2026-12-31", use_work_date=True)
        with freeze_time("2026-12-05"):
            wallet._cron_update_states_and_alerts()
            self.assertEqual(wallet.state, "active")
            line = self.line(wallet, day="2026-11-30")
            for day in ("2026-10-31", "2026-12-01"):
                with self.assertRaises(UserError):
                    self.line(wallet, day=day)
            with self.assertRaises(UserError):
                self.line(december, day="2026-11-30")
            with self.assertRaises(UserError):
                line.date = "2026-12-02"
        with freeze_time("2026-12-06"):
            with self.assertRaises(UserError):
                self.line(wallet, day="2026-11-30")
            wallet._cron_update_states_and_alerts()
        self.assertEqual(wallet.state, "expired")

    def test_hours_without_charge(self):
        with freeze_time("2026-11-15"):
            wallet = self.wallet(allow_non_consuming=True)
            self.line(wallet, 10)
            line = self.line(wallet, 4, consumes_wallet=False)
            self.assertEqual((wallet.hours_consumed, wallet.hours_included), (10, 4))
            with self.assertRaises(UserError):
                line.consumes_wallet = True
        with self.assertRaises(ValidationError):
            wallet.allow_non_consuming = False

    def test_rounding_by_request(self):
        with freeze_time("2026-11-15"):
            wallet = self.wallet(rounding_mode="request")
            for _i in range(3):
                self.line(wallet, 10 / 60, task_id=self.task.id)
            self.assertEqual((wallet.hours_real, wallet.hours_consumed), (0.5, 0.5))
            self.line(wallet, 0.1, task_id=self.task2.id)
            self.assertEqual(wallet.hours_consumed, 1)
            line = self.line(wallet, 0.6, task_id=self.task2.id)
            self.assertEqual(wallet.hours_consumed, 1.5)
            # Cambiar de solicitud recalcula los dos grupos: 1.1 h → 1.5 h; 0.1 h → 0.5 h.
            line.task_id = self.task
            self.assertEqual(wallet.hours_consumed, 2)
            wallet.rounding_mode = "line"
            self.assertEqual(wallet.hours_consumed, 3)
            wallet.write({"rounding_minimum": 15, "rounding_step": 15})
            self.assertEqual(wallet.hours_consumed, 1.75)
            wallet.rounding_mode = "none"
            self.assertEqual(wallet.hours_consumed, 1.2)

    def test_rounding_keeps_exact_fractions(self):
        wallet = self.env["hour.wallet"]
        for tenths in range(1, 80):
            self.assertAlmostEqual(wallet._round_hours(tenths / 10, 6, 6), tenths / 10)

    def test_task_of_a_closed_wallet(self):
        """Cambiar de tarea mueve el saldo si se redondea por solicitud."""
        with freeze_time("2026-11-15"):
            wallet, plain = self.wallet(rounding_mode="request"), self.wallet()
            lines = [self.line(w, 0.5, task_id=self.task.id) for w in (wallet, plain)]
            (wallet | plain).action_close()
            with self.assertRaises(UserError):
                lines[0].task_id = self.task2
            lines[1].task_id = self.task2

    def test_unlinked_hours_can_go_to_another_wallet(self):
        with freeze_time("2026-11-15"):
            line = self.line(self.wallet(allow_non_consuming=True), consumes_wallet=False)
            line.action_unlink_from_wallet()
            self.assertTrue(line.consumes_wallet)
            line.hour_wallet_id = self.wallet()

    def test_rounding_respects_the_balance(self):
        with freeze_time("2026-11-15"):
            wallet = self.wallet(hours=1, rounding_mode="line")
            self.line(wallet, 0.6, is_billable=False)
            self.assertEqual((wallet.hours_consumed_billable, wallet.hours_consumed_non_billable), (0, 1))
            with self.assertRaises(UserError):
                self.line(wallet, 0.1)

    def test_rules_come_from_the_type(self):
        kind = self.env["hour.wallet.type"].create(
            {"name": "Póliza", "use_work_date": True, "capture_grace_days": 3}
        )
        wallet = self.wallet(active=False)
        wallet.type_id = kind
        wallet._onchange_type_rules()
        self.assertEqual((wallet.use_work_date, wallet.capture_grace_days), (True, 3))
        kind.capture_grace_days = 9
        self.assertEqual(wallet.capture_grace_days, 3)


@tagged("post_install", "-at_install")
class TestCorrections(HourWalletCase):
    def setUp(self):
        super().setUp()
        with freeze_time("2026-11-15"):
            self.closed = self.wallet(allow_corrections=True, allow_non_consuming=True)
            self.entry = self.line(self.closed, 3)
            self.closed.action_close()

    def test_correct_a_closed_wallet(self):
        self.correct(self.closed, "hours", self.entry, new_hours=2)
        self.assertEqual(self.closed.hours_consumed, 2)
        self.correct(self.closed, "no_charge", self.entry)
        self.assertEqual((self.closed.hours_consumed, self.closed.hours_included), (0, 2))
        self.correct(self.closed, "charge", self.entry)
        self.correct(self.closed, "unlink", self.entry)
        self.assertFalse(self.entry.hour_wallet_id)
        self.correct(self.closed, "assign", self.entry, reason="Faltó capturarla")
        self.assertEqual((self.closed.hours_consumed, self.closed.state), (2, "closed"))
        self.assertIn("Faltó capturarla", self.closed.message_ids[:1].body)

    def test_lines_are_told_apart(self):
        self.assertEqual(
            self.entry.with_context(hour_wallet_details=True).display_name,
            "2026-11-15 · Trabajo · 3.00 h",
        )
        self.assertNotIn("3.00", self.entry.display_name)

    def test_balance_still_counts(self):
        with self.assertRaises(UserError):
            self.correct(self.closed, "hours", self.entry, new_hours=11)

    def test_only_managers(self):
        with self.assertRaises(AccessError):
            self.correct(self.closed, "unlink", self.entry, user=self.user)
        # El contexto por sí solo no salta la regla.
        with self.assertRaises(UserError):
            self.entry.with_user(self.user).with_context(hour_wallet_correction=True).write(
                {"unit_amount": 1}
            )

    def test_reason_is_required(self):
        with self.assertRaises(UserError):
            self.correct(self.closed, "unlink", self.entry, reason="  ")

    def test_other_customers_hours(self):
        other = self.env["res.partner"].create({"name": "Otro", "is_company": True})
        project = self.env["project.project"].create(
            {"name": "Otro", "partner_id": other.id, "allow_timesheets": True}
        )
        line = self.line(False, project_id=project.id)
        with self.assertRaises(UserError):
            self.correct(self.closed, "assign", line)


@tagged("post_install", "-at_install")
class TestExtensionsAndAlerts(HourWalletCase):
    def test_authorized_hours(self):
        with freeze_time("2026-11-15"):
            wallet = self.wallet()
            self.line(wallet, 10)
            wallet._cron_update_states_and_alerts()
            self.assertEqual(wallet.state, "exhausted")
            extension = self.env["hour.wallet.extension"].create(
                {"wallet_id": wallet.id, "hours": 2, "authorized_by_id": self.partner.id}
            )
            self.assertEqual((wallet.state, wallet.hours_available, wallet.hours_total), ("active", 2, 12))
            self.line(wallet, 2)
            with self.assertRaises(UserError):
                self.line(wallet, 0.5)
        self.assertEqual(extension.company_id, wallet.company_id)

    def test_customer_notice(self):
        with freeze_time("2026-11-15"):
            silent, wallet = self.wallet(), self.wallet(notify_customer=True)
            Mail = self.env["mail.mail"].sudo()
            for w, sent in ((silent, 0), (wallet, 1)):
                self.line(w, 9)
                before = Mail.search_count([])
                w._cron_update_states_and_alerts()
                mails = Mail.search([], order="id desc", limit=1)
                self.assertEqual(
                    Mail.search_count([("recipient_ids", "in", self.partner.ids)]) if sent else Mail.search_count([]) - before,
                    sent,
                )
            self.assertIn("1.00", mails.body_html)

    def test_automatic_wallet(self):
        self.project.auto_assign_wallet = True
        november = self.wallet(use_work_date=True, hours=2)
        december = self.wallet("2026-12-01", "2026-12-31", use_work_date=True)
        with freeze_time("2026-12-03"):
            self.assertEqual(self.line(False, day="2026-11-30").hour_wallet_id, november)
            self.assertEqual(self.line(False, day="2026-12-02").hour_wallet_id, december)
            # Sin saldo no se pierde el registro: queda sin bolsa.
            line = self.line(False, 5, day="2026-11-30")
            self.assertFalse(line.hour_wallet_id)
            self.assertEqual((line.unit_amount, november.hours_consumed), (5, 1))
            # Dos posibles: no adivina.
            self.wallet("2026-12-01", "2026-12-31", use_work_date=True)
            self.assertFalse(self.line(False, day="2026-12-02").hour_wallet_id)

    def test_capture_without_access_to_wallets(self):
        plain = new_test_user(self.env, "plain", groups="hr_timesheet.group_hr_timesheet_user")
        self.env["hr.employee"].create({"name": "Plain", "user_id": plain.id})
        self.project.write({"auto_assign_wallet": True, "privacy_visibility": "employees"})
        with freeze_time("2026-11-15"):
            wallet = self.wallet(use_work_date=True)
            line = self.env["account.analytic.line"].with_user(plain).create(
                {"name": "x", "project_id": self.project.id, "unit_amount": 1, "date": "2026-11-15"}
            )
            self.assertEqual(line.sudo().hour_wallet_id, wallet)
            line.date = "2026-11-14"
            with self.assertRaises(UserError):
                line.date = "2026-12-14"

    def test_timesheet_analysis(self):
        """Las búsquedas del análisis de horas heredan los filtros de bolsa."""
        with freeze_time("2026-11-15"):
            wallet = self.wallet()
            self.line(wallet, 2)
        self.env.flush_all()
        Report = self.env["timesheets.analysis.report"]
        data = Report._read_group(
            [("hour_wallet_id", "=", wallet.id)], aggregates=["unit_amount:sum"]
        )
        self.assertEqual(data[0][0], 2)
        for view in self.env["ir.ui.view"].search(
            [("model", "=", Report._name), ("type", "=", "search")]
        ):
            view._check_xml()

    def test_report(self):
        with freeze_time("2026-11-15"):
            wallet = self.wallet(allow_non_consuming=True, rounding_mode="request")
            self.line(wallet, 1.2)
            self.line(wallet, 2, consumes_wallet=False, name="Garantía")
            wizard = self.env["hour.wallet.report.wizard"].create(
                {"partner_id": self.partner.id, "date_from": "2026-11-01", "date_to": "2026-11-30"}
            )
        data = wizard._get_report_data()["wallets_data"][0]
        self.assertEqual((data["period_hours"], data["period_hours_included"]), (1.2, 2))
        html = self.env["ir.actions.report"]._render_qweb_html(
            "hour_wallet.action_report_hour_wallet_consumption", wizard.ids
        )[0].decode()
        self.assertIn("sin cargo a la bolsa", html)
        self.assertIn("Ajuste por mínimos", html)
