"""Mismos casos que el vigía original (verificar.py::chequear_vigia) y que vigia.test.mjs.
Correr: python3 -m unittest -v"""
import datetime as dt
import json
import unittest

import vigia

U = dt.timezone.utc
AHORA = dt.datetime(2026, 12, 2, 17, 9, tzinfo=U)            # miércoles, 12:09 NY
ABIERTA = (True, dt.datetime(2026, 12, 2, 14, 30, tzinfo=U))
CERRADA = (False, None)


def fake_gh(edad_ac, edad_cr, viva_ac=False, viva_cr=False, ahora=AHORA):
    def f(args):
        wf = args[args.index("-w") + 1]
        edad, viva = (edad_ac, viva_ac) if wf == vigia.WF_ACCIONES else (edad_cr, viva_cr)
        c = []
        if viva:
            c.append({"createdAt": ahora.isoformat(), "status": "in_progress", "conclusion": None})
        if edad is not None:
            c.append({"createdAt": (ahora - dt.timedelta(minutes=edad)).isoformat(),
                      "status": "completed", "conclusion": "success"})
        c.append({"createdAt": (ahora - dt.timedelta(minutes=5)).isoformat(),
                  "status": "completed", "conclusion": "failure"})
        return json.dumps(c)
    return f


def caso(ac, cr, sesion=ABIERTA, **kw):
    return vigia.revisar(AHORA, gh_fn=fake_gh(ac, cr, **kw), sesion_fn=lambda a: sesion)


class Vigia(unittest.TestCase):
    def test_al_dia(self):
        r = caso(20, 30); self.assertEqual(r["despachar"], []); self.assertEqual(r["alertas"], [])

    def test_acciones_45_sin_rescate(self):
        self.assertEqual(caso(45, 30)["despachar"], [])

    def test_acciones_79_rescate_sin_alarma(self):
        r = caso(79, 30); self.assertEqual(r["despachar"], [vigia.WF_ACCIONES]); self.assertEqual(r["alertas"], [])

    def test_acciones_140_rescate_y_alarma(self):
        r = caso(140, 30); self.assertEqual(r["despachar"], [vigia.WF_ACCIONES]); self.assertEqual(len(r["alertas"]), 1)

    def test_mercado_cerrado_no_toca_acciones(self):
        self.assertEqual(caso(900, 30, CERRADA)["despachar"], [])

    def test_abierto_hace_40_sin_corridas_no_rescata(self):
        s = (True, AHORA - dt.timedelta(minutes=40))
        self.assertEqual(caso(None, 30, s)["despachar"], [])

    def test_abierto_hace_80_sin_corridas_rescata_sin_alarma(self):
        s = (True, AHORA - dt.timedelta(minutes=80))
        r = caso(None, 30, s); self.assertEqual(r["despachar"], [vigia.WF_ACCIONES]); self.assertEqual(r["alertas"], [])

    def test_cripto_100_rescate_sin_alarma(self):
        r = caso(20, 100); self.assertEqual(r["despachar"], [vigia.WF_CRIPTO]); self.assertEqual(r["alertas"], [])

    def test_cripto_300_fin_de_semana(self):
        r = caso(20, 300, CERRADA); self.assertEqual(r["despachar"], [vigia.WF_CRIPTO]); self.assertEqual(r["alertas"], [])

    def test_cripto_400_rescate_y_alarma(self):
        r = caso(20, 400, CERRADA); self.assertEqual(r["despachar"], [vigia.WF_CRIPTO]); self.assertEqual(len(r["alertas"]), 1)

    def test_con_corrida_viva_no_dispara(self):
        r = caso(120, 200, viva_ac=True, viva_cr=True); self.assertEqual(r["despachar"], [])

    def test_gh_falla_alerta(self):
        def malo(args): raise RuntimeError("sin red")
        r = vigia.revisar(AHORA, gh_fn=malo, sesion_fn=lambda a: ABIERTA)
        self.assertEqual(len(r["alertas"]), 2)

    def test_prueba_de_alerta_no_dispara(self):
        r = vigia.revisar(AHORA, simular_alerta=True)
        self.assertEqual(r["despachar"], []); self.assertEqual(len(r["alertas"]), 1)

    def test_disparo_usa_api_rest_con_ref(self):
        llamadas = []
        vigia.disparar(vigia.WF_CRIPTO, gh_fn=llamadas.append)
        self.assertEqual(llamadas[0][:3], ["api", "-X", "POST"])
        self.assertIn("/actions/workflows/paper.yml/dispatches", llamadas[0][3])
        self.assertIn("ref=main", llamadas[0])

    def test_sesion_tipica(self):
        t = lambda *a: vigia.sesion_tipica(dt.datetime(*a, tzinfo=U))[0]
        self.assertFalse(t(2026, 12, 2, 14, 29)); self.assertTrue(t(2026, 12, 2, 14, 31))
        self.assertFalse(t(2026, 12, 2, 21, 1)); self.assertTrue(t(2026, 6, 3, 13, 31))
        self.assertFalse(t(2026, 12, 5, 16, 0)); self.assertFalse(t(2026, 12, 25, 16, 0))
        self.assertFalse(t(2026, 12, 24, 18, 30)); self.assertTrue(t(2026, 12, 24, 17, 30))
        self.assertEqual(vigia.sesion_tipica(AHORA)[1], dt.datetime(2026, 12, 2, 14, 30, tzinfo=U))


if __name__ == "__main__":
    unittest.main()
