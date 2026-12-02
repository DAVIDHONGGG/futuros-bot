"""
Abre el navegador de UNA cuenta, a la vista, para que el operador haga el
login a mano. El bot nunca maneja contrasenas: usa la sesion que queda
guardada en el perfil (perfiles/ALIAS, o el "perfil" de la cuenta).

    python abrir_perfil.py TS1
    python abrir_perfil.py LUCID      (el login de una firma, ver "logins")
    python abrir_perfil.py TOP1 --normal

--normal abre un Edge COMUN (el instalado, sin Playwright) sobre el perfil.
Hace falta para entrar con Google: en un navegador abierto por Playwright,
Google dice "este navegador no es seguro" y no deja iniciar sesion (TopstepX,
02/12/2026: ya solo acepta "Continue with Google"). La sesion queda en el
mismo perfil y el bot la usa igual.

Se niega si el listener esta corriendo: un perfil de Chromium no se puede
abrir desde dos procesos, y el listener lo usa para operar. Pararlo antes:

    Stop-ScheduledTask -TaskName "bot-futuros listener"
    (y matar el python.exe de listener_futuros.py, ver INSTALAR)

Al terminar el login, cerra la ventana del navegador: el script termina solo.
Despues se vuelve a levantar el listener.
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from config import Cuenta, es_sin_configurar
import ejecutor_web
from ejecutor_web import ARGS_SIN_FRENOS

SCRIPT_LISTENER = "listener_futuros.py"
OPCION_NORMAL = "--normal"

# Si Edge termina antes de esto, no era la ventana del login: casi seguro ya
# habia un Edge con ese perfil abierto y le paso la pagina a ese.
SEGUNDOS_MINIMOS_ABIERTO = 5

# Se busca al llamar (no al importar): la red de seguridad de los tests lo
# reemplaza para que ningun test abra un Edge de verdad.
_lanzar = subprocess.Popen

# Tamano de la ventana del login: el de la pantalla, sin pasarse de esto.
ANCHO_MAXIMO, ALTO_MAXIMO = 1600, 1000
TAMANO_SI_NO_SE_SABE = (1280, 760)


def _tamano_de_pantalla():
    """(ancho, alto) de la pantalla principal segun Windows, o None."""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        ancho, alto = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        return (ancho, alto) if ancho > 0 and alto > 0 else None
    except Exception:          # no es Windows, o sin escritorio
        return None


def args_ventana_a_la_vista(pantalla=None) -> list:
    """Fuerza la ventana DENTRO de la pantalla.

    Hace falta porque Edge/Chromium guarda en el perfil donde estaba la
    ventana, y el bot la abre en (-32000, -32000). Medido el 12/11/2026 con
    un perfil descartable: despues de una corrida del bot, abrir sin estos
    args la dejaba en (-1570, 0)-(30, 1000), con 30 px a la vista, y el
    operador no podia hacer el login. Con --window-position/--window-size
    queda en (0, 0).
    """
    ancho, alto = pantalla or _tamano_de_pantalla() or TAMANO_SI_NO_SE_SABE
    # 40 px menos de alto: la barra de tareas.
    ancho, alto = min(ancho, ANCHO_MAXIMO), min(alto - 40, ALTO_MAXIMO)
    return ["--window-position=0,0", f"--window-size={ancho},{max(alto, 400)}"]


def listener_corriendo() -> bool:
    """True si hay un python.exe corriendo listener_futuros.py."""
    comando = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
               f"Where-Object {{ $_.CommandLine -like '*{SCRIPT_LISTENER}*' }} | "
               "Measure-Object | Select-Object -ExpandProperty Count")
    try:
        salida = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", comando],
            capture_output=True, text=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return int((salida or "0").strip() or 0) > 0
    except (OSError, subprocess.SubprocessError, ValueError):
        # Ante la duda, se asume que si: abrir el perfil con el listener
        # usandolo puede dejarlo trabado a mitad de una orden.
        return True


def ruta_de_edge():
    """msedge.exe instalado, o None."""
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            ruta = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if ruta.exists():
                return str(ruta)
    return shutil.which("msedge")


def abrir_normal(alias, cuenta, url, edge=None) -> int:
    """Edge comun, sin Playwright, sobre el perfil de la cuenta. Espera a que
    el operador cierre la ventana. Medido el 02/12/2026: asi Google deja
    entrar, y despues el bot (Playwright) encontro la sesion de TopstepX."""
    edge = edge or ruta_de_edge()
    if not edge:
        print("No se encontro Microsoft Edge (msedge.exe) instalado.")
        return 1
    comando = [edge, f"--user-data-dir={Path(cuenta.perfil).resolve()}", "--new-window",
               *args_ventana_a_la_vista()]
    if url:
        comando.append(url)
    inicio = time.monotonic()
    proceso = _lanzar(comando)
    print(f"Edge (normal, sin Playwright) abierto con el perfil de {alias} ({cuenta.perfil}).")
    print("Inicia sesion a mano (con Google si la plataforma lo pide) y despues CERRA "
          "esa ventana de Edge.")
    proceso.wait()
    if time.monotonic() - inicio < SEGUNDOS_MINIMOS_ABIERTO:
        print("Edge se cerro enseguida: seguramente ya habia un Edge abierto con este "
              "perfil. Cerralo y volve a correr este comando.")
        return 1
    print("Listo. La sesion quedo guardada en el perfil.")
    return 0


def main(argv=None, config=None, fabrica=None, corriendo=None, edge=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if config is None:
        from config import CONFIG as config
    normal = OPCION_NORMAL in argv
    argv = [a for a in argv if a != OPCION_NORMAL]
    if len(argv) != 1:
        print(__doc__)
        return 2
    alias = argv[0].strip().upper()
    cuenta = config.cuenta(alias)      # alias o numero completo de la cuenta
    login = config.logins.get(alias.lower())
    if cuenta is None and login is not None:
        # El login de una firma: "python abrir_perfil.py LUCID".
        cuenta = Cuenta(alias=alias, **login)
    if cuenta is None:
        print(f"Cuenta {alias} desconocida. Configuradas: "
              f"{', '.join(sorted(config.cuentas)) or 'ninguna'}; logins: "
              f"{', '.join(sorted(config.logins)) or 'ninguno'} (config.local.json).")
        return 1
    if (corriendo or listener_corriendo)():
        print("El listener esta corriendo y usa los perfiles. Paralo primero "
              "(ver el comentario al principio de este archivo).")
        return 1

    plataforma = config.plataformas.get(cuenta.plataforma, {})
    url = plataforma.get("url")
    if es_sin_configurar(url):
        print(f"La url de {cuenta.plataforma} no esta configurada en config.json; "
              "se abre una pestana vacia: navega a mano.")
        url = None
    cuenta.perfil.mkdir(parents=True, exist_ok=True)
    if normal:
        return abrir_normal(alias, cuenta, url, edge)

    opciones = {"user_data_dir": str(cuenta.perfil), "headless": False,
                "args": list(ARGS_SIN_FRENOS) + args_ventana_a_la_vista(),
                "no_viewport": True}
    if config.navegador["canal"]:
        opciones["channel"] = config.navegador["canal"]

    # ejecutor_web._fabrica_real se busca al llamar (no al importar): asi la
    # red de seguridad de los tests lo puede reemplazar.
    pw = (fabrica or ejecutor_web._fabrica_real)()
    try:
        ctx = pw.chromium.launch_persistent_context(**opciones)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if url:
            page.goto(url)
        print(f"Navegador abierto con el perfil de {alias} ({cuenta.perfil}).")
        print("Inicia sesion a mano (marca 'recordarme' si la plataforma lo ofrece) "
              "y despues CERRA la ventana del navegador.")
        ctx.wait_for_event("close", timeout=0)
        print("Listo. La sesion quedo guardada en el perfil.")
    finally:
        pw.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
