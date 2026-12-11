"""Vigía: revisa las últimas corridas de dos workflows de otro repo del mismo dueño y,
si llevan demasiado sin salir bien, dispara el rescate y avisa.

Solo usa la librería estándar de Python y la CLI `gh` (ya instalada en GitHub Actions).
No guarda ni imprime nada más que edades de corridas y nombres de workflows.

MODO=sombra (por defecto): calcula y muestra lo que HARÍA, sin disparar nada.
MODO=activo: dispara los rescates.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

REPO = os.environ.get("TARGET_REPO", "henrydelatoorre-dev/trading-bot-paper")
WF_ACCIONES = "paper_stocks.yml"
WF_CRIPTO = "paper.yml"

RESCATE_ACCIONES_MIN, ALERTA_ACCIONES_MIN = 75, 135
RESCATE_CRIPTO_MIN, ALERTA_CRIPTO_MIN = 75, 360
VIVAS = {"queued", "in_progress", "waiting", "requested", "pending"}

# Feriados de la bolsa de EE.UU. y medias sesiones (cierre 13:00 NY). EDITABLE: confirmar cada año.
FERIADOS = {
    "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
    "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
}
MEDIA_SESION = {"2026-12-24", "2027-11-26"}
NY = ZoneInfo("America/New_York")


def gh(args, ejecutar=subprocess.run) -> str:
    r = ejecutar(["gh", *args], capture_output=True, text=True, timeout=90)
    if r.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args[:2])} falló: {(r.stderr or '')[:200]}")
    return r.stdout


def _fecha(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def disparar(workflow: str, gh_fn=gh) -> None:
    """Dispara por la API REST. `gh workflow run` consulta la rama por defecto y el token,
    que solo tiene permiso de Actions, no puede leerla: por eso se indica ref=main."""
    gh_fn(["api", "-X", "POST", f"repos/{REPO}/actions/workflows/{workflow}/dispatches",
           "-f", "ref=main"])


def estado_workflow(workflow: str, ahora: dt.datetime, gh_fn=gh) -> dict:
    """Edad (min) de la última corrida EXITOSA y si hay una corrida viva ahora."""
    out = gh_fn(["run", "list", "-R", REPO, "-w", workflow, "-L", "15",
                 "--json", "createdAt,status,conclusion"])
    corridas = json.loads(out or "[]")
    viva = any(c.get("status") in VIVAS for c in corridas)
    exitos = [_fecha(c["createdAt"]) for c in corridas
              if c.get("status") == "completed" and c.get("conclusion") == "success"]
    edad = (ahora - max(exitos)).total_seconds() / 60 if exitos else None
    return {"viva": viva, "edad_min": edad}


def sesion_tipica(ahora: dt.datetime):
    """(mercado_abierto, inicio_de_la_sesion_utc) con el horario típico de EE.UU."""
    ny = ahora.astimezone(NY)
    dia = ny.date().isoformat()
    minutos = ny.hour * 60 + ny.minute
    cierre = (13 if dia in MEDIA_SESION else 16) * 60
    abierto = ny.weekday() < 5 and dia not in FERIADOS and 9 * 60 + 30 <= minutos < cierre
    if not abierto:
        return False, None
    inicio = (ahora - dt.timedelta(minutes=minutos - (9 * 60 + 30))).replace(second=0, microsecond=0)
    return True, inicio


def revisar(ahora: dt.datetime, gh_fn=gh, sesion_fn=sesion_tipica, simular_alerta=False) -> dict:
    res = {"despachar": [], "alertas": [], "detalle": []}
    if simular_alerta:
        res["alertas"].append("PRUEBA: así se vería la alarma (no se disparó nada)")
        return res

    def uno(nombre, workflow, rescate, alerta, activo, desde=None):
        try:
            e = estado_workflow(workflow, ahora, gh_fn)
        except Exception as ex:
            res["alertas"].append(f"{nombre}: no pude consultar las corridas ({ex})")
            return
        edad = e["edad_min"]
        if desde is not None:
            en_sesion = (ahora - desde).total_seconds() / 60
            edad = en_sesion if edad is None else min(edad, en_sesion)
        res["detalle"].append(
            f"{nombre}: última corrida exitosa hace {'—' if edad is None else f'{edad:.0f} min'}"
            f"{' · hay una viva' if e['viva'] else ''}{'' if activo else ' · fuera de horario'}")
        if not activo:
            return
        if (edad is None or edad > rescate) and not e["viva"]:
            res["despachar"].append(workflow)
        if edad is None or edad > alerta:
            res["alertas"].append(
                f"{nombre}: sin corrida exitosa hace "
                f"{'más de 15 corridas' if edad is None else f'{edad:.0f} min'}"
                f"{' (rescate pedido)' if workflow in res['despachar'] else ''}")

    abierto, inicio = sesion_fn(ahora)
    uno("acciones", WF_ACCIONES, RESCATE_ACCIONES_MIN, ALERTA_ACCIONES_MIN, abierto, inicio)
    uno("cripto", WF_CRIPTO, RESCATE_CRIPTO_MIN, ALERTA_CRIPTO_MIN, True)
    return res


def enviar_telegram(texto: str, urlopen=urllib.request.urlopen, dormir=time.sleep) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        print("[vigia] telegram: sin credenciales — no se envía aviso")
        return False
    datos = urllib.parse.urlencode({"chat_id": chat, "text": texto}).encode()
    for n, espera in enumerate((0, 5, 20), 1):
        dormir(espera)
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=datos)
            with urlopen(req, timeout=20) as r:
                if json.load(r).get("ok"):
                    print("[vigia] telegram: aviso enviado")
                    return True
        except Exception as ex:      # nunca imprimir la URL: lleva el token
            print(f"[vigia] telegram: intento {n}/3 falló ({type(ex).__name__})")
    return False


def main() -> int:
    ahora = dt.datetime.now(dt.timezone.utc)
    modo = os.environ.get("MODO", "sombra").strip().lower()
    simular = os.environ.get("PRUEBA_ALERTA", "").strip().lower() == "true"
    if os.environ.get("PRUEBA_RESCATE", "").strip().lower() == "true":
        disparar(WF_CRIPTO)
        print(f"[vigia] PRUEBA: disparé {WF_CRIPTO}")
        return 0
    res = revisar(ahora, simular_alerta=simular)
    print(f"[vigia] {ahora:%Y-%m-%d %H:%M} UTC · modo {modo}")
    for l in res["detalle"]:
        print(f"[vigia] {l}")
    fallos = []
    for w in res["despachar"]:
        if modo == "activo":
            try:
                disparar(w)
                print(f"[vigia] RESCATE: disparé {w}")
            except Exception as ex:
                fallos.append(f"intenté disparar {w} y falló ({ex})")
        else:
            print(f"[vigia] SOMBRA: habría disparado {w}")
    alertas = res["alertas"] + fallos
    for a in alertas:
        print(f"[vigia] ALERTA: {a}")
    if not alertas and not res["despachar"]:
        print("[vigia] todo al día")
    if alertas and (modo == "activo" or simular):
        enviar_telegram("⚠️ Vigía\n" + "\n".join(f"• {a}" for a in alertas)
                        + ("\nYa pedí el rescate." if res["despachar"] and modo == "activo" else ""))
    # En sombra solo falla si no pudo consultar (para no alarmar por lo que ya vigila el otro vigía).
    if modo == "activo":
        return 1 if alertas else 0
    return 1 if any("no pude consultar" in a for a in alertas) else 0


if __name__ == "__main__":
    sys.exit(main())
