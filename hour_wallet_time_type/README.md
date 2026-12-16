[![License: AGPL-3](https://img.shields.io/badge/licence-AGPL--3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0-standalone.html)

Hour Wallet — Reglas por tipo de hora
=====================================

Une `hour_wallet` con los tipos de hora de `hr_timesheet_time_type` (OCA). En la
pestaña **Reglas** de la bolsa, o de su tipo, se indica para cada tipo de hora:

* **Sin cargo:** las horas no descuentan saldo. Requiere «Permitir horas sin cargo».
  Aplica a las horas nuevas; después se puede cambiar a mano en cada una.
* **Redondeo propio:** por ejemplo, llamadas en fracciones de 15 minutos. No se
  suman con el resto del trabajo de la misma tarea.

Sin reglas capturadas, la bolsa funciona igual que sin este módulo.

Licencia
========

AGPL-3, por su dependencia. El resto de los módulos del repositorio conserva LGPL-3.
