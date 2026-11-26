# vertex_cover.py
# Ejecutar: python3 vertex_cover.py
"""Comparación de algoritmos exactos para Vertex Cover.

V1: fuerza bruta por subconjuntos vs. ramificación acotada (FPT) con poda
    por cota inferior de emparejamiento.
V2: búsqueda del óptimo (incremental sobre V1) vs. fuerza bruta 2^n.

Fórmula de semillas para experimentos reproducibles (D3):
    seed(n, p, r) = 1_000_003 * n + 1009 * round(100 * p) + r
Garantiza independencia estadística entre grafos de distintas densidades p y tamaños n.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import gc
import itertools
import math
import os
import platform
import random
import statistics
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import NamedTuple, TextIO

Arista = tuple[int, int]


class TiempoAgotado(Exception):
    """Excepción lanzada cuando un algoritmo supera el límite de tiempo (limite_s)."""


class EstadisticasTiempo(NamedTuple):
    """Resumen estadístico de tiempos de ejecución para una celda experimental."""

    n_reps: int
    n_timeouts: int
    media: float | None
    mediana: float | None
    minimo: float | None
    maximo: float | None
    desv_est: float | None
    limite_s: float | None = None

    @property
    def hubo_timeout(self) -> bool:
        """Indica si al menos una repetición agotó el tiempo límite."""
        return self.n_timeouts > 0

    def formatear_media(self, ancho: int = 12, decimales: int = 5) -> str:
        """Formatea la media o '>SEG s' si ocurrió algún timeout."""
        if self.hubo_timeout or self.media is None:
            seg = f"{self.limite_s:g}" if self.limite_s is not None else "?"
            texto = f">{seg} s"
            return f"{texto:>{ancho}}"
        return f"{self.media:>{ancho}.{decimales}f}"


def calcular_estadisticas(
    tiempos: Sequence[float],
    n_timeouts: int = 0,
    limite_s: float | None = None,
) -> EstadisticasTiempo:
    """Calcula media, mediana, mínimo, máximo y desviación estándar.

    Si hubo timeouts (n_timeouts > 0) o no hay tiempos válidos, no se promedia
    como si fuera un tiempo real (D4).
    """
    n_total = len(tiempos) + n_timeouts
    if n_timeouts > 0 or not tiempos:
        return EstadisticasTiempo(
            n_reps=n_total,
            n_timeouts=n_timeouts,
            media=None,
            mediana=None,
            minimo=min(tiempos) if tiempos else None,
            maximo=max(tiempos) if tiempos else None,
            desv_est=None,
            limite_s=limite_s,
        )
    media = statistics.mean(tiempos)
    mediana = statistics.median(tiempos)
    minimo = min(tiempos)
    maximo = max(tiempos)
    desv = statistics.stdev(tiempos) if len(tiempos) >= 2 else 0.0
    return EstadisticasTiempo(
        n_reps=n_total,
        n_timeouts=0,
        media=media,
        mediana=mediana,
        minimo=minimo,
        maximo=maximo,
        desv_est=desv,
        limite_s=limite_s,
    )


def semilla_experimento(n: int, p: float, r: int) -> int:
    """Calcula la semilla reproducible independiente de la densidad y el tamaño.

    Fórmula: seed = 1_000_003 * n + 1009 * round(100 * p) + r
    Evita que grafos con distinto p queden anidados (G(n, 0.1) contenido en G(n, 0.3)).
    """
    return 1_000_003 * n + 1009 * round(100 * p) + r


# ---------- Utilidades ----------
def normalizar_grafo(
    n: int,
    aristas: Iterable[Arista],
    *,
    rechazar_duplicados: bool = False,
) -> list[Arista]:
    """Valida y normaliza la lista de aristas de un grafo con vértices 0..n-1.

    Verifica que n >= 0, que cada arista tenga exactamente 2 extremos enteros u, v
    tales que 0 <= u, v < n y u != v (sin lazos), ordena cada arista como (min(u,v), max(u,v))
    y elimina duplicados (o lanza ValueError si rechazar_duplicados=True).

    Args:
        n: Número de vértices del grafo.
        aristas: Colección de pares (u, v).
        rechazar_duplicados: Si es True, lanza ValueError al encontrar una arista repetida.

    Returns:
        Lista de aristas normalizadas (u < v) sin duplicados en orden lexicográfico.

    Raises:
        ValueError: Si n < 0, algún vértice está fuera de rango, hay un lazo u == v
            o existen aristas duplicadas cuando rechazar_duplicados=True.
    """
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError(f"El número de vértices n debe ser un entero >= 0 (recibido: {n!r}).")
    vistas: set[Arista] = set()
    resultado: list[Arista] = []
    for item in aristas:
        try:
            u, v = item
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Arista con formato inválido: {item!r}.") from exc
        if (
            isinstance(u, bool)
            or isinstance(v, bool)
            or not isinstance(u, int)
            or not isinstance(v, int)
        ):
            raise ValueError(f"Los vértices deben ser enteros (arista recibida: {(u, v)!r}).")
        if not (0 <= u < n and 0 <= v < n):
            raise ValueError(
                f"Vértice fuera de rango [0, {n - 1}] en la arista ({u}, {v}) con n={n}."
            )
        if u == v:
            raise ValueError(f"No se permiten lazos (arista ({u}, {v}) con extremos iguales).")
        arista_norm: Arista = (u, v) if u < v else (v, u)
        if arista_norm in vistas:
            if rechazar_duplicados:
                raise ValueError(f"Arista duplicada detectada: ({u}, {v}) / {arista_norm}.")
            continue
        vistas.add(arista_norm)
        resultado.append(arista_norm)
    resultado.sort()
    return resultado


def es_cobertura(aristas: Sequence[Arista], C: Iterable[int]) -> bool:
    """Verifica en O(m) que C cubre todas las aristas."""
    Cset = set(C)
    return all(u in Cset or v in Cset for (u, v) in aristas)


def generar_grafo(n: int, p: float, seed: int | None = None) -> list[Arista]:
    """Grafo aleatorio G(n,p). Vértices 0..n-1."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError(f"n debe ser un entero >= 0 (recibido: {n!r}).")
    if (
        isinstance(p, bool)
        or not isinstance(p, (int, float))
        or math.isnan(p)
        or not (0.0 <= float(p) <= 1.0)
    ):
        raise ValueError(f"La probabilidad p debe cumplir 0 <= p <= 1 (recibido: {p!r}).")
    rng = random.Random(seed)
    return [(u, v) for u in range(n) for v in range(u + 1, n) if rng.random() < p]


def cota_inferior_emparejamiento(aristas: Sequence[Arista], C: Iterable[int]) -> int:
    """Cota inferior del VC de las aristas que C no cubre (O(m)).

    Emparejamiento maximal voraz sobre las aristas no cubiertas: sus aristas
    son disjuntas en vértices, así que toda cobertura necesita al menos un
    vértice por cada una de ellas.
    """
    cubiertos = set(C)
    usados: set[int] = set()
    cota = 0
    for u, v in aristas:
        if u in cubiertos or v in cubiertos:
            continue
        if u in usados or v in usados:
            continue
        usados.add(u)
        usados.add(v)
        cota += 1
    return cota


# ---------- V1: fuerza bruta ----------
def v1_fuerza_bruta(
    n: int,
    aristas: Sequence[Arista],
    k: int,
    limite_s: float | None = None,
) -> list[int] | None:
    """Prueba los C(n,k) subconjuntos de tamaño k. O(C(n,k) * m)."""
    if k < 0 or k > n:
        return None
    deadline = time.perf_counter() + limite_s if limite_s is not None else None
    masks = [(1 << u) | (1 << v) for (u, v) in aristas]
    pasos = 0
    for comb in itertools.combinations(range(n), k):
        if deadline is not None:
            pasos += 1
            if (pasos & 1023) == 0 and time.perf_counter() > deadline:
                raise TiempoAgotado(f"v1_fuerza_bruta superó el límite de {limite_s} s.")
        c = 0
        for x in comb:
            c |= 1 << x
        if all(m & c for m in masks):
            return list(comb)
    return None


# ---------- V1: ramificación acotada (FPT) ----------
def _ramificar(
    aristas: Sequence[Arista],
    k: int,
    C: set[int],
    deadline: float | None = None,
) -> set[int] | None:
    """Ramifica sobre la primera arista no cubierta; poda con cota inferior."""
    if deadline is not None and time.perf_counter() > deadline:
        raise TiempoAgotado("v1_ramificacion superó el tiempo límite.")
    u = v = -1
    for a, b in aristas:
        if a not in C and b not in C:
            u, v = a, b
            break
    if u < 0:
        return set(C)  # todas cubiertas
    if k == 0:
        return None  # quedan aristas y no hay presupuesto
    # poda: si ni siquiera la cota inferior cabe en el presupuesto, no hay caso
    if cota_inferior_emparejamiento(aristas, C) > k:
        return None
    for w in (u, v):  # una de las dos puntas debe estar en C
        C.add(w)
        res = _ramificar(aristas, k - 1, C, deadline)
        C.remove(w)
        if res is not None:
            return res
    return None


def v1_ramificacion(
    n: int,
    aristas: Sequence[Arista],
    k: int,
    limite_s: float | None = None,
) -> list[int] | None:
    """Cobertura de tamaño EXACTAMENTE k o None. O(2^k * m)."""
    if k < 0 or k > n:
        return None
    deadline = time.perf_counter() + limite_s if limite_s is not None else None
    sol = _ramificar(aristas, k, set(), deadline)
    if sol is None:
        return None
    # rellenar hasta tamaño exactamente k (k <= n)
    for x in range(n):
        if len(sol) == k:
            break
        sol.add(x)
    return sorted(sol)


# ---------- V1: ramificación mejorada (Sección E) ----------
def _ramificar_mejorada(
    n: int,
    aristas: Sequence[Arista],
    k: int,
    C: set[int],
    deadline: float | None = None,
) -> set[int] | None:
    """Ramificación FPT mejorada con:
    (i) regla de grado alto (si deg(v) > k en el subgrafo restante, v debe ir en C),
    (ii) ramificación sobre el vértice de grado máximo: v en C o N(v) en C,
    (iii) poda con la misma cota inferior de emparejamiento maximal.
    """
    if deadline is not None and time.perf_counter() > deadline:
        raise TiempoAgotado("v1_ramificacion_mejorada superó el tiempo límite.")
    if k < 0:
        return None

    # Aplicar iterativamente la regla de reducción de grado alto: deg(v) > k => v in C
    agregados_forzados: list[int] = []
    try:
        while True:
            vecinos: dict[int, list[int]] = {}
            quedan_aristas = False
            for u, v in aristas:
                if u not in C and v not in C:
                    quedan_aristas = True
                    vecinos.setdefault(u, []).append(v)
                    vecinos.setdefault(v, []).append(u)

            if not quedan_aristas:
                return set(C)
            if k == 0:
                return None

            forzados = [v for v, ady in vecinos.items() if len(ady) > k]
            if not forzados:
                break
            if len(forzados) > k:
                return None
            for v in forzados:
                C.add(v)
                agregados_forzados.append(v)
                k -= 1
            if k < 0:
                return None

        # (iii) Misma cota inferior de emparejamiento maximal
        if cota_inferior_emparejamiento(aristas, C) > k:
            return None

        # (ii) Elegir el vértice de grado máximo en el subgrafo no cubierto
        v_max = max(vecinos, key=lambda v: (len(vecinos[v]), -v))
        ady_vmax = vecinos[v_max]

        # Rama 1: incluir v_max en C
        C.add(v_max)
        res = _ramificar_mejorada(n, aristas, k - 1, C, deadline)
        C.remove(v_max)
        if res is not None:
            return res

        # Rama 2: si v_max no está en C, todos sus vecinos N(v_max) deben estar en C
        if len(ady_vmax) <= k:
            for u in ady_vmax:
                C.add(u)
            res = _ramificar_mejorada(n, aristas, k - len(ady_vmax), C, deadline)
            for u in ady_vmax:
                C.remove(u)
            if res is not None:
                return res

        return None
    finally:
        for v in agregados_forzados:
            C.remove(v)


def v1_ramificacion_mejorada(
    n: int,
    aristas: Sequence[Arista],
    k: int,
    limite_s: float | None = None,
) -> list[int] | None:
    """Cobertura de tamaño EXACTAMENTE k o None usando reglas de corona/grado y ramificación N(v)."""
    if k < 0 or k > n:
        return None
    deadline = time.perf_counter() + limite_s if limite_s is not None else None
    sol = _ramificar_mejorada(n, aristas, k, set(), deadline)
    if sol is None:
        return None
    for x in range(n):
        if len(sol) == k:
            break
        sol.add(x)
    return sorted(sol)


# ---------- V2: mínimo ----------
def v2_incremental(
    n: int,
    aristas: Sequence[Arista],
    limite_s: float | None = None,
) -> list[int]:
    """Prueba k = cota inferior, cota+1, ... con V1. El primer k con solución
    es el óptimo. Arrancar en la cota inferior evita los k imposibles."""
    deadline = time.perf_counter() + limite_s if limite_s is not None else None
    inicio = cota_inferior_emparejamiento(aristas, ())
    for k in range(inicio, n + 1):
        restante: float | None = None
        if deadline is not None:
            restante = deadline - time.perf_counter()
            if restante <= 0:
                raise TiempoAgotado(f"v2_incremental superó el límite de {limite_s} s.")
        sol = v1_ramificacion(n, aristas, k, limite_s=restante)
        if sol is not None:
            return sol
    return list(range(n))


def v2_fuerza_bruta(
    n: int,
    aristas: Sequence[Arista],
    limite_s: float | None = None,
) -> list[int]:
    """Revisa todos los 2^n subconjuntos. O(2^n * m)."""
    deadline = time.perf_counter() + limite_s if limite_s is not None else None
    masks = [(1 << u) | (1 << v) for (u, v) in aristas]
    # El centinela mejor_sz = n + 1 es equivalente a inicializar "mejor <- V" en el
    # pseudocódigo del informe: cualquier cobertura válida C subseteq V tiene |C| <= n < n + 1,
    # por lo que la primera cobertura encontrada (al menos V completo cuando c = (1 << n) - 1)
    # reemplazará al centinela sin necesidad de construir V por adelantado.
    mejor, mejor_sz = 0, n + 1
    for c in range(1 << n):
        if deadline is not None and (c & 1023) == 0 and time.perf_counter() > deadline:
            raise TiempoAgotado(f"v2_fuerza_bruta superó el límite de {limite_s} s.")
        sz = bin(c).count("1")
        if sz < mejor_sz and all(m & c for m in masks):
            mejor, mejor_sz = c, sz
    return [i for i in range(n) if mejor >> i & 1]


# ---------- Lectura de archivos y metadatos del sistema ----------
def leer_grafo_stream(stream: TextIO, origen: str = "<entrada>") -> tuple[int, list[Arista]]:
    """Lee un grafo desde un flujo de texto en formato 'n m' seguido de m líneas 'u v'.

    Ignora líneas vacías y líneas cuyo primer carácter no blanco sea '#'.
    Valida que haya exactamente m aristas y normaliza el grafo con normalizar_grafo.
    """
    lineas_utiles: list[tuple[int, str]] = []
    for num_linea, cruda in enumerate(stream, start=1):
        limpia = cruda.strip()
        if not limpia or limpia.startswith("#"):
            continue
        lineas_utiles.append((num_linea, limpia))

    if not lineas_utiles:
        raise ValueError(f"El archivo {origen} está vacío o solo contiene comentarios.")

    linea_cab, texto_cab = lineas_utiles[0]
    partes_cab = texto_cab.split()
    if len(partes_cab) != 2:
        raise ValueError(
            f"Error en {origen}:{linea_cab}: la primera línea debe tener formato 'n m' "
            f"(recibido: {texto_cab!r})."
        )
    try:
        n = int(partes_cab[0])
        m = int(partes_cab[1])
    except ValueError as exc:
        raise ValueError(
            f"Error en {origen}:{linea_cab}: 'n' y 'm' deben ser enteros (recibido: {texto_cab!r})."
        ) from exc

    if n < 0 or m < 0:
        raise ValueError(
            f"Error en {origen}:{linea_cab}: 'n' y 'm' deben ser >= 0 (n={n}, m={m})."
        )

    lineas_aristas = lineas_utiles[1:]
    if len(lineas_aristas) != m:
        raise ValueError(
            f"Error en {origen}: cantidad de aristas inconsistente con m={m} "
            f"(se leyeron {len(lineas_aristas)} aristas)."
        )

    aristas_crudas: list[Arista] = []
    for num_linea, texto in lineas_aristas:
        partes = texto.split()
        if len(partes) != 2:
            raise ValueError(
                f"Error en {origen}:{num_linea}: cada arista debe tener formato 'u v' "
                f"(recibido: {texto!r})."
            )
        try:
            u = int(partes[0])
            v = int(partes[1])
        except ValueError as exc:
            raise ValueError(
                f"Error en {origen}:{num_linea}: los vértices deben ser enteros "
                f"(recibido: {texto!r})."
            ) from exc
        aristas_crudas.append((u, v))

    aristas_norm = normalizar_grafo(n, aristas_crudas, rechazar_duplicados=True)
    return n, aristas_norm


def leer_grafo_archivo(ruta: str) -> tuple[int, list[Arista]]:
    """Lee un grafo desde una ruta de archivo o desde stdin si ruta == '-'."""
    if ruta == "-":
        return leer_grafo_stream(sys.stdin, origen="stdin")
    try:
        with open(ruta, encoding="utf-8") as f:
            return leer_grafo_stream(f, origen=ruta)
    except OSError as exc:
        raise ValueError(f"No se pudo abrir el archivo {ruta!r}: {exc}") from exc


def obtener_info_sistema() -> dict[str, str]:
    """Obtiene información del entorno de ejecución (Python, SO, CPU, RAM, fecha)."""
    version_py = sys.version.replace("\n", " ")
    so_info = f"{platform.system()} {platform.release()} ({platform.version()})"
    arquitectura = platform.machine()
    procesador = platform.processor() or "No especificado"
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for linea in f:
                if "model name" in linea:
                    procesador = linea.split(":", 1)[1].strip()
                    break
    except OSError:
        pass

    nucleos = str(os.cpu_count() or "Desconocido")

    ram_info = "No disponible (/proc/meminfo no accesible)"
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for linea in f:
                if linea.startswith("MemTotal:"):
                    partes = linea.split()
                    if len(partes) >= 2:
                        kb = int(partes[1])
                        gib = kb / (1024 * 1024)
                        ram_info = f"{gib:.2f} GiB ({kb} kB)"
                    else:
                        ram_info = linea.split(":", 1)[1].strip()
                    break
    except Exception:
        ram_info = "No disponible (/proc/meminfo no accesible)"

    fecha = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    return {
        "python": version_py,
        "so": so_info,
        "arquitectura": f"{arquitectura} / {procesador}",
        "cpu_count": nucleos,
        "ram": ram_info,
        "fecha": fecha,
        "semilla_formula": "seed(n, p, r) = 1_000_003 * n + 1009 * round(100 * p) + r",
    }


def formatear_cabecera_info(info: dict[str, str] | None = None, prefijo: str = "") -> str:
    """Devuelve las líneas de información del sistema con un prefijo opcional (p. ej. '# ')."""
    datos = info if info is not None else obtener_info_sistema()
    lineas = [
        f"{prefijo}Fecha: {datos['fecha']}",
        f"{prefijo}Python: {datos['python']}",
        f"{prefijo}Sistema operativo: {datos['so']}",
        f"{prefijo}Arquitectura / Procesador: {datos['arquitectura']}",
        f"{prefijo}Núcleos lógicos (os.cpu_count): {datos['cpu_count']}",
        f"{prefijo}RAM total: {datos['ram']}",
        f"{prefijo}Fórmula de semillas: {datos['semilla_formula']}",
    ]
    return "\n".join(lineas)


# ---------- Medición (D1) ----------
def medir(
    f: Callable[..., object],
    *args: object,
    min_acumulado_s: float = 0.002,
    **kwargs: object,
) -> tuple[object, float]:
    """Ejecuta f(*args, **kwargs) repitiendo la llamada hasta acumular >= 2 ms (como timeit.autorange).

    Desactiva el recolector de basura (gc) durante la medición y lo restaura en un bloque finally.
    Devuelve (resultado, segundos_por_llamada).
    """
    gc_estaba_activo = gc.isenabled()
    gc.disable()
    try:
        llamadas = 0
        t0 = time.perf_counter()
        resultado = f(*args, **kwargs)
        t_total = time.perf_counter() - t0
        llamadas = 1
        while t_total < min_acumulado_s:
            resultado = f(*args, **kwargs)
            t_total = time.perf_counter() - t0
            llamadas += 1
        return resultado, t_total / llamadas
    finally:
        if gc_estaba_activo:
            gc.enable()


def estimar_tiempo_experimento(tipo: str, reps: int, bruta_extra: int | None = None) -> float:
    """Calibra rápidamente la velocidad de la máquina y estima la duración del experimento en segundos."""
    g_cal = generar_grafo(16, 0.3, seed=42)
    try:
        _, t_base = medir(v2_fuerza_bruta, 16, g_cal, min_acumulado_s=0.001)
    except Exception:
        t_base = 0.005
    # En fuerza bruta 2^20 es 16x el costo de 2^16
    t_fb20 = t_base * 16.0
    if tipo == "exp-a":
        # 3 densidades en n=20 dominan fuerza bruta + n=25,30 en incremental
        est = reps * (3.0 * t_fb20 * 1.35 + 0.12)
        if bruta_extra is not None:
            est += t_fb20 * (2.0 ** (bruta_extra - 20))
        return max(0.1, est)
    if tipo == "exp-b":
        # B1: n=18, k=1..17 (~2^18 total por rep) + B2: n=10..30 (n=20 con 3 densidades y 3 valores de k)
        est_b1 = reps * (t_fb20 * 0.30)
        est_b2 = reps * (3.0 * t_fb20 * 0.85 + 0.35)
        return max(0.1, est_b1 + est_b2)
    if tipo == "exp-c":
        return max(0.1, reps * 0.25)
    return 1.0


def _fmt_num(val: float | None, decimales: int = 6) -> str:
    """Formatea un flotante para CSV o devuelve cadena vacía si es None."""
    if val is None:
        return ""
    return f"{val:.{decimales}f}"


def _fmt_tex_tiempo(est: EstadisticasTiempo, decimales: int = 5) -> str:
    """Formatea la media de tiempo para una celda de tabla LaTeX."""
    if est.hubo_timeout or est.media is None:
        seg = f"{est.limite_s:g}" if est.limite_s is not None else "?"
        return f"$>$ {seg} s"
    return f"{est.media:.{decimales}f}"


# ---------- Experimento A (V2) ----------
def experimento_v2(
    tamanos: Sequence[int] = tuple(range(5, 31, 5)),
    densidades: Sequence[float] = (0.1, 0.3, 0.5),
    repeticiones: int = 10,
    limite_bruta: int = 20,
    limite_s: float | None = None,
    bruta_extra: int | None = None,
    directorio_salida: str | Path | None = None,
) -> list[dict[str, object]]:
    """Ejecuta el Experimento A (V2: incremental vs. fuerza bruta 2^n).

    Guarda CSV y fragmentos LaTeX (booktabs y pgfplots) si directorio_salida no es None.
    """
    info = obtener_info_sistema()
    est_seg = estimar_tiempo_experimento("exp-a", repeticiones, bruta_extra)
    print(formatear_cabecera_info(info, prefijo="# "))
    print(
        f"# Estimación de tiempo para exp-a (reps={repeticiones}): ~{est_seg:.1f} s "
        f"({est_seg / 60.0:.2f} min). Nota: con 10 repeticiones puede tardar varios segundos/minutos.",
        flush=True,
    )
    print("\n=== V2: tiempos de ejecución (s) ===")
    print(
        f"{'n':>3} {'p':>5} {'reps':>4} {'|A|prom':>8} {'k*prom':>7} "
        f"{'inc_med(s)':>12} {'inc_std(s)':>11} {'fb_med(s)':>12} {'fb_std(s)':>11}",
        flush=True,
    )

    filas: list[dict[str, object]] = []
    for n in tamanos:
        for p in densidades:
            m_vals: list[int] = []
            k_vals: list[int] = []
            t_inc_vals: list[float] = []
            t_fb_vals: list[float] = []
            to_inc = 0
            to_fb = 0
            usa_fb = n <= limite_bruta

            for r in range(repeticiones):
                seed = semilla_experimento(n, p, r)
                ar = generar_grafo(n, p, seed=seed)
                m_vals.append(len(ar))

                s1: list[int] | None = None
                try:
                    res1, t1 = medir(v2_incremental, n, ar, limite_s=limite_s)
                    assert isinstance(res1, list) and es_cobertura(ar, res1)
                    s1 = res1
                    t_inc_vals.append(t1)
                    k_vals.append(len(s1))
                except TiempoAgotado:
                    to_inc += 1

                if usa_fb:
                    try:
                        res2, t2 = medir(v2_fuerza_bruta, n, ar, limite_s=limite_s)
                        assert isinstance(res2, list) and es_cobertura(ar, res2)
                        if s1 is not None:
                            assert len(res2) == len(s1)  # ambos deben dar el óptimo
                        else:
                            k_vals.append(len(res2))
                        t_fb_vals.append(t2)
                    except TiempoAgotado:
                        to_fb += 1

            est_inc = calcular_estadisticas(t_inc_vals, to_inc, limite_s)
            est_fb = calcular_estadisticas(t_fb_vals, to_fb, limite_s) if usa_fb else None

            m_prom = statistics.mean(m_vals) if m_vals else 0.0
            k_prom = statistics.mean(k_vals) if k_vals else float("nan")

            inc_med_str = est_inc.formatear_media(ancho=12, decimales=5)
            inc_std_str = (
                f"{est_inc.desv_est:>11.5f}"
                if (not est_inc.hubo_timeout and est_inc.desv_est is not None)
                else f"{'--':>11}"
            )
            if usa_fb and est_fb is not None:
                fb_med_str = est_fb.formatear_media(ancho=12, decimales=5)
                fb_std_str = (
                    f"{est_fb.desv_est:>11.5f}"
                    if (not est_fb.hubo_timeout and est_fb.desv_est is not None)
                    else f"{'--':>11}"
                )
            else:
                fb_med_str = f"{'--':>12}"
                fb_std_str = f"{'--':>11}"

            print(
                f"{n:>3} {p:>5.1f} {repeticiones:>4} {m_prom:>8.1f} {k_prom:>7.1f} "
                f"{inc_med_str} {inc_std_str} {fb_med_str} {fb_std_str}",
                flush=True,
            )

            filas.append(
                {
                    "tipo": "regular",
                    "n": n,
                    "p": p,
                    "n_reps": repeticiones,
                    "m_prom": m_prom,
                    "k_opt_prom": k_prom,
                    "usa_fb": usa_fb,
                    "est_inc": est_inc,
                    "est_fb": est_fb,
                }
            )

    if bruta_extra is not None:
        n_ext = bruta_extra
        p_ext = 0.3
        print(
            f"\n=== Medición extra de fuerza bruta (1 repetición) en n={n_ext}, p={p_ext} ===",
            flush=True,
        )
        seed_ext = semilla_experimento(n_ext, p_ext, 0)
        ar_ext = generar_grafo(n_ext, p_ext, seed=seed_ext)
        t_inc_ext: list[float] = []
        t_fb_ext: list[float] = []
        to_inc_ext = 0
        to_fb_ext = 0
        k_ext = 0
        try:
            s_inc_e, ti_e = medir(v2_incremental, n_ext, ar_ext, limite_s=limite_s)
            assert isinstance(s_inc_e, list) and es_cobertura(ar_ext, s_inc_e)
            t_inc_ext.append(ti_e)
            k_ext = len(s_inc_e)
        except TiempoAgotado:
            to_inc_ext = 1

        try:
            s_fb_e, tf_e = medir(v2_fuerza_bruta, n_ext, ar_ext, limite_s=limite_s)
            assert isinstance(s_fb_e, list) and es_cobertura(ar_ext, s_fb_e)
            if not to_inc_ext:
                assert len(s_fb_e) == k_ext
            else:
                k_ext = len(s_fb_e)
            t_fb_ext.append(tf_e)
        except TiempoAgotado:
            to_fb_ext = 1

        est_inc_e = calcular_estadisticas(t_inc_ext, to_inc_ext, limite_s)
        est_fb_e = calcular_estadisticas(t_fb_ext, to_fb_ext, limite_s)
        print(
            f"n={n_ext}, p={p_ext}, |A|={len(ar_ext)}, k*={k_ext}, "
            f"inc={est_inc_e.formatear_media(8, 5).strip()} s, "
            f"fb={est_fb_e.formatear_media(8, 5).strip()} s",
            flush=True,
        )
        filas.append(
            {
                "tipo": "bruta_extra",
                "n": n_ext,
                "p": p_ext,
                "n_reps": 1,
                "m_prom": float(len(ar_ext)),
                "k_opt_prom": float(k_ext),
                "usa_fb": True,
                "est_inc": est_inc_e,
                "est_fb": est_fb_e,
            }
        )

    if directorio_salida is not None:
        _guardar_salidas_exp_a(Path(directorio_salida), filas, info)

    return filas


def _guardar_salidas_exp_a(
    out_dir: Path,
    filas: Sequence[dict[str, object]],
    info: dict[str, str],
) -> None:
    """Escribe resultados/exp_a_v2.csv y resultados/exp_a_v2.tex."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ruta_csv = out_dir / "exp_a_v2.csv"
    ruta_tex = out_dir / "exp_a_v2.tex"

    with open(ruta_csv, "w", encoding="utf-8", newline="") as f:
        f.write(formatear_cabecera_info(info, prefijo="# ") + "\n")
        writer = csv.writer(f)
        writer.writerow(
            [
                "tipo",
                "n",
                "p",
                "n_reps",
                "m_prom",
                "k_opt_prom",
                "inc_media_s",
                "inc_mediana_s",
                "inc_min_s",
                "inc_max_s",
                "inc_std_s",
                "inc_timeouts",
                "fb_media_s",
                "fb_mediana_s",
                "fb_min_s",
                "fb_max_s",
                "fb_std_s",
                "fb_timeouts",
            ]
        )
        for fila in filas:
            est_inc = fila["est_inc"]
            est_fb = fila["est_fb"]
            assert isinstance(est_inc, EstadisticasTiempo)
            assert est_fb is None or isinstance(est_fb, EstadisticasTiempo)
            inc_med_col = (
                f">{est_inc.limite_s:g} s"
                if est_inc.hubo_timeout
                else _fmt_num(est_inc.media)
            )
            if est_fb is None:
                fb_cols = ["", "", "", "", "", ""]
            else:
                fb_med_col = (
                    f">{est_fb.limite_s:g} s"
                    if est_fb.hubo_timeout
                    else _fmt_num(est_fb.media)
                )
                fb_cols = [
                    fb_med_col,
                    _fmt_num(est_fb.mediana),
                    _fmt_num(est_fb.minimo),
                    _fmt_num(est_fb.maximo),
                    _fmt_num(est_fb.desv_est),
                    str(est_fb.n_timeouts),
                ]
            writer.writerow(
                [
                    fila["tipo"],
                    fila["n"],
                    f"{ float(fila['p']):.1f}",
                    fila["n_reps"],
                    f"{float(fila['m_prom']):.2f}",
                    f"{float(fila['k_opt_prom']):.2f}",
                    inc_med_col,
                    _fmt_num(est_inc.mediana),
                    _fmt_num(est_inc.minimo),
                    _fmt_num(est_inc.maximo),
                    _fmt_num(est_inc.desv_est),
                    str(est_inc.n_timeouts),
                    *fb_cols,
                ]
            )

    # Fragmento LaTeX: tabla booktabs + coordenadas pgfplots
    filas_reg = [fl for fl in filas if fl["tipo"] == "regular"]
    densidades = sorted({float(fl["p"]) for fl in filas_reg})

    with open(ruta_tex, "w", encoding="utf-8") as f:
        f.write(formatear_cabecera_info(info, prefijo="% ") + "\n")
        f.write("% Fragmento LaTeX generado automáticamente por vertex_cover.py (exp-a)\n")
        f.write("% Tabla lista para \\input{resultados/exp_a_v2.tex} (requiere \\usepackage{booktabs})\n")
        f.write("\\begin{tabular}{rrrrrr}\n")
        f.write("\\toprule\n")
        f.write(
            "$n$ & $p$ & $|A|_{\\text{prom}}$ & $\\tau_{\\text{prom}}$ & "
            "Incremental (s) & Fuerza bruta (s) \\\\\n"
        )
        f.write("\\midrule\n")
        for fila in filas_reg:
            est_inc = fila["est_inc"]
            est_fb = fila["est_fb"]
            assert isinstance(est_inc, EstadisticasTiempo)
            assert est_fb is None or isinstance(est_fb, EstadisticasTiempo)
            inc_tex = _fmt_tex_tiempo(est_inc, 5)
            fb_tex = _fmt_tex_tiempo(est_fb, 5) if est_fb is not None else "--"
            f.write(
                f"{fila['n']} & {float(fila['p']):.1f} & {float(fila['m_prom']):.1f} & "
                f"{float(fila['k_opt_prom']):.1f} & {inc_tex} & {fb_tex} \\\\\n"
            )
        f.write("\\bottomrule\n")
        f.write("\\end{tabular}\n\n")

        f.write("% Bloques pgfplots para V2 (tiempos medios vs n por densidad p)\n")
        for p in densidades:
            coords_inc: list[str] = []
            coords_fb: list[str] = []
            for fila in filas_reg:
                if abs(float(fila["p"]) - p) < 1e-9:
                    est_inc = fila["est_inc"]
                    est_fb = fila["est_fb"]
                    assert isinstance(est_inc, EstadisticasTiempo)
                    assert est_fb is None or isinstance(est_fb, EstadisticasTiempo)
                    if not est_inc.hubo_timeout and est_inc.media is not None:
                        coords_inc.append(f"({fila['n']},{est_inc.media:.6f})")
                    if est_fb is not None and not est_fb.hubo_timeout and est_fb.media is not None:
                        coords_fb.append(f"({fila['n']},{est_fb.media:.6f})")
            f.write(f"% v2_incremental p={p:.1f}\n")
            f.write(f"% \\addplot coordinates {{ {' '.join(coords_inc)} }};\n")
            f.write(f"% v2_fuerza_bruta p={p:.1f}\n")
            f.write(f"% \\addplot coordinates {{ {' '.join(coords_fb)} }};\n")


# ---------- Experimento B (V1: partes B1 y B2) ----------
def experimento_v1(
    n: int = 18,
    p: float = 0.3,
    repeticiones: int = 10,
    limite_s: float | None = None,
    ejecutar_b2: bool = True,
    tamanos_b2: Sequence[int] = (10, 15, 20, 25, 30),
    densidades_b2: Sequence[float] = (0.1, 0.3, 0.5),
    limite_bruta_b2: int = 20,
    directorio_salida: str | Path | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Ejecuta el Experimento B en dos partes (D6):
    B1: n=18, p=0.3, k=1..n-1 reportando fracción de instancias con solución y
        tiempos separados para instancias con solución (SI) y sin solución (NO).
    B2: varía n en {10,15,20,25,30} y p en {0.1,0.3,0.5}, calcula tau con v2_incremental
        y mide k in {tau-1, tau, tau+2} (fuerza bruta solo para n <= 20).
    """
    info = obtener_info_sistema()
    est_seg = estimar_tiempo_experimento("exp-b", repeticiones)
    print(formatear_cabecera_info(info, prefijo="# "))
    print(
        f"# Estimación de tiempo para exp-b (reps={repeticiones}): ~{est_seg:.1f} s "
        f"({est_seg / 60.0:.2f} min).",
        flush=True,
    )

    print(f"\n=== V1 (Parte B1): fuerza bruta vs ramificación (n={n}, p={p}, k variable) ===")
    print(
        f"{'k':>3} {'frac_sol':>8} {'fb_med(s)':>11} {'fb_SI(s)':>11} {'fb_NO(s)':>11} "
        f"{'ram_med(s)':>11} {'ram_SI(s)':>11} {'ram_NO(s)':>11}",
        flush=True,
    )
    # Mismo conjunto de grafos para todos los k: así la fracción con solución es
    # monótona y las comparaciones entre filas son sobre las mismas instancias.
    grafos = [
        generar_grafo(n, p, seed=semilla_experimento(n, p, r)) for r in range(repeticiones)
    ]

    filas_b1: list[dict[str, object]] = []
    for k in range(1, n):
        tb_all: list[float] = []
        tb_si: list[float] = []
        tb_no: list[float] = []
        tr_all: list[float] = []
        tr_si: list[float] = []
        tr_no: list[float] = []
        to_b = 0
        to_r = 0
        n_con_sol = 0

        for ar in grafos:
            sb: list[int] | None = None
            sr: list[int] | None = None
            t1: float | None = None
            t2: float | None = None

            try:
                res_b, t1_val = medir(v1_fuerza_bruta, n, ar, k, limite_s=limite_s)
                assert res_b is None or (isinstance(res_b, list) and len(res_b) == k)
                sb = res_b
                t1 = t1_val
                tb_all.append(t1_val)
            except TiempoAgotado:
                to_b += 1

            try:
                res_r, t2_val = medir(v1_ramificacion, n, ar, k, limite_s=limite_s)
                assert res_r is None or (isinstance(res_r, list) and len(res_r) == k)
                sr = res_r
                t2 = t2_val
                tr_all.append(t2_val)
            except TiempoAgotado:
                to_r += 1

            if t1 is not None and t2 is not None:
                assert (sb is None) == (sr is None)  # ambos algoritmos deben coincidir

            tiene_sol = (sr is not None) if (t2 is not None) else (sb is not None)
            if tiene_sol:
                if sr is not None:
                    assert len(sr) == k and es_cobertura(ar, sr)
                if sb is not None:
                    assert len(sb) == k and es_cobertura(ar, sb)
                n_con_sol += 1
                if t1 is not None:
                    tb_si.append(t1)
                if t2 is not None:
                    tr_si.append(t2)
            else:
                if t1 is not None:
                    tb_no.append(t1)
                if t2 is not None:
                    tr_no.append(t2)

        frac_sol = n_con_sol / repeticiones if repeticiones > 0 else 0.0
        est_fb_all = calcular_estadisticas(tb_all, to_b, limite_s)
        est_fb_si = calcular_estadisticas(tb_si, 0, limite_s)
        est_fb_no = calcular_estadisticas(tb_no, 0, limite_s)
        est_ram_all = calcular_estadisticas(tr_all, to_r, limite_s)
        est_ram_si = calcular_estadisticas(tr_si, 0, limite_s)
        est_ram_no = calcular_estadisticas(tr_no, 0, limite_s)

        fb_si_str = f"{est_fb_si.media:>11.5f}" if est_fb_si.media is not None else f"{'--':>11}"
        fb_no_str = f"{est_fb_no.media:>11.5f}" if est_fb_no.media is not None else f"{'--':>11}"
        ram_si_str = f"{est_ram_si.media:>11.5f}" if est_ram_si.media is not None else f"{'--':>11}"
        ram_no_str = f"{est_ram_no.media:>11.5f}" if est_ram_no.media is not None else f"{'--':>11}"

        print(
            f"{k:>3} {frac_sol:>8.2f} "
            f"{est_fb_all.formatear_media(11, 5)} {fb_si_str} {fb_no_str} "
            f"{est_ram_all.formatear_media(11, 5)} {ram_si_str} {ram_no_str}",
            flush=True,
        )

        filas_b1.append(
            {
                "n": n,
                "p": p,
                "k": k,
                "n_reps": repeticiones,
                "n_con_sol": n_con_sol,
                "frac_sol": frac_sol,
                "est_fb_all": est_fb_all,
                "est_fb_si": est_fb_si,
                "est_fb_no": est_fb_no,
                "est_ram_all": est_ram_all,
                "est_ram_si": est_ram_si,
                "est_ram_no": est_ram_no,
            }
        )

    filas_b2: list[dict[str, object]] = []
    if ejecutar_b2:
        print(
            "\n=== V1 (Parte B2): variación de n y p alrededor del óptimo tau (tau-1, tau, tau+2) ===",
            flush=True,
        )
        print(
            f"{'n':>3} {'p':>5} {'|A|prom':>8} {'tau_pr':>7} {'regimen':>7} "
            f"{'ram_med(s)':>12} {'ram_std(s)':>11} {'fb_med(s)':>12} {'fb_std(s)':>11}",
            flush=True,
        )
        regimenes: list[tuple[str, int]] = [("tau-1", -1), ("tau", 0), ("tau+2", 2)]

        for n_b2 in tamanos_b2:
            for p_b2 in densidades_b2:
                usa_fb = n_b2 <= limite_bruta_b2
                instancias_b2: list[tuple[list[Arista], int]] = []
                for r in range(repeticiones):
                    seed = semilla_experimento(n_b2, p_b2, r)
                    ar = generar_grafo(n_b2, p_b2, seed=seed)
                    # Calculamos tau una sola vez por grafo; usamos v1_ramificacion_mejorada
                    # (verificada idéntica al oráculo y a v2_incremental) para no duplicar
                    # el tiempo de preprocesamiento en n=30 antes de medir v1_ramificacion.
                    cota_ini = cota_inferior_emparejamiento(ar, ())
                    tau = n_b2
                    for k_cand in range(cota_ini, n_b2 + 1):
                        if v1_ramificacion_mejorada(n_b2, ar, k_cand) is not None:
                            tau = k_cand
                            break
                    instancias_b2.append((ar, tau))

                m_prom = statistics.mean(len(ar) for ar, _ in instancias_b2)
                tau_prom = statistics.mean(tau for _, tau in instancias_b2)

                for nombre_reg, delta in regimenes:
                    t_ram_vals: list[float] = []
                    t_fb_vals: list[float] = []
                    to_ram = 0
                    to_fb = 0
                    k_efectivos: list[int] = []

                    for ar, tau in instancias_b2:
                        k_val = max(0, min(n_b2, tau + delta))
                        k_efectivos.append(k_val)
                        sr_b2: list[int] | None = None
                        try:
                            res_r, tr_val = medir(
                                v1_ramificacion, n_b2, ar, k_val, limite_s=limite_s
                            )
                            assert res_r is None or (
                                isinstance(res_r, list)
                                and len(res_r) == k_val
                                and es_cobertura(ar, res_r)
                            )
                            sr_b2 = res_r
                            t_ram_vals.append(tr_val)
                        except TiempoAgotado:
                            to_ram += 1

                        if usa_fb:
                            try:
                                res_b, tb_val = medir(
                                    v1_fuerza_bruta, n_b2, ar, k_val, limite_s=limite_s
                                )
                                assert res_b is None or (
                                    isinstance(res_b, list)
                                    and len(res_b) == k_val
                                    and es_cobertura(ar, res_b)
                                )
                                if to_ram == 0:
                                    assert (res_b is None) == (sr_b2 is None)
                                t_fb_vals.append(tb_val)
                            except TiempoAgotado:
                                to_fb += 1

                    est_ram = calcular_estadisticas(t_ram_vals, to_ram, limite_s)
                    est_fb = (
                        calcular_estadisticas(t_fb_vals, to_fb, limite_s) if usa_fb else None
                    )

                    ram_med_s = est_ram.formatear_media(12, 5)
                    ram_std_s = (
                        f"{est_ram.desv_est:>11.5f}"
                        if (not est_ram.hubo_timeout and est_ram.desv_est is not None)
                        else f"{'--':>11}"
                    )
                    if usa_fb and est_fb is not None:
                        fb_med_s = est_fb.formatear_media(12, 5)
                        fb_std_s = (
                            f"{est_fb.desv_est:>11.5f}"
                            if (not est_fb.hubo_timeout and est_fb.desv_est is not None)
                            else f"{'--':>11}"
                        )
                    else:
                        fb_med_s = f"{'--':>12}"
                        fb_std_s = f"{'--':>11}"

                    print(
                        f"{n_b2:>3} {p_b2:>5.1f} {m_prom:>8.1f} {tau_prom:>7.1f} "
                        f"{nombre_reg:>7} {ram_med_s} {ram_std_s} {fb_med_s} {fb_std_s}",
                        flush=True,
                    )

                    filas_b2.append(
                        {
                            "n": n_b2,
                            "p": p_b2,
                            "n_reps": repeticiones,
                            "m_prom": m_prom,
                            "tau_prom": tau_prom,
                            "regimen": nombre_reg,
                            "delta": delta,
                            "k_prom": statistics.mean(k_efectivos) if k_efectivos else 0.0,
                            "usa_fb": usa_fb,
                            "est_ram": est_ram,
                            "est_fb": est_fb,
                        }
                    )

    if directorio_salida is not None:
        _guardar_salidas_exp_b(Path(directorio_salida), filas_b1, filas_b2, info)

    return filas_b1, filas_b2


def _guardar_salidas_exp_b(
    out_dir: Path,
    filas_b1: Sequence[dict[str, object]],
    filas_b2: Sequence[dict[str, object]],
    info: dict[str, str],
) -> None:
    """Escribe los archivos CSV y fragmentos LaTeX para exp-b (B1 y B2)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ruta_csv_b1 = out_dir / "exp_b1_v1_k.csv"
    ruta_tex_b1 = out_dir / "exp_b1_v1_k.tex"
    ruta_csv_b2 = out_dir / "exp_b2_v1_np.csv"
    ruta_tex_b2 = out_dir / "exp_b2_v1_np.tex"

    with open(ruta_csv_b1, "w", encoding="utf-8", newline="") as f:
        f.write(formatear_cabecera_info(info, prefijo="# ") + "\n")
        writer = csv.writer(f)
        writer.writerow(
            [
                "n",
                "p",
                "k",
                "n_reps",
                "n_con_sol",
                "frac_sol",
                "fb_media_s",
                "fb_mediana_s",
                "fb_min_s",
                "fb_max_s",
                "fb_std_s",
                "fb_timeouts",
                "fb_si_media_s",
                "fb_no_media_s",
                "ram_media_s",
                "ram_mediana_s",
                "ram_min_s",
                "ram_max_s",
                "ram_std_s",
                "ram_timeouts",
                "ram_si_media_s",
                "ram_no_media_s",
            ]
        )
        for fl in filas_b1:
            efb = fl["est_fb_all"]
            efb_si = fl["est_fb_si"]
            efb_no = fl["est_fb_no"]
            eram = fl["est_ram_all"]
            eram_si = fl["est_ram_si"]
            eram_no = fl["est_ram_no"]
            assert isinstance(efb, EstadisticasTiempo)
            assert isinstance(efb_si, EstadisticasTiempo)
            assert isinstance(efb_no, EstadisticasTiempo)
            assert isinstance(eram, EstadisticasTiempo)
            assert isinstance(eram_si, EstadisticasTiempo)
            assert isinstance(eram_no, EstadisticasTiempo)

            fb_med_col = (
                f">{efb.limite_s:g} s" if efb.hubo_timeout else _fmt_num(efb.media)
            )
            ram_med_col = (
                f">{eram.limite_s:g} s" if eram.hubo_timeout else _fmt_num(eram.media)
            )
            writer.writerow(
                [
                    fl["n"],
                    f"{float(fl['p']):.1f}",
                    fl["k"],
                    fl["n_reps"],
                    fl["n_con_sol"],
                    f"{float(fl['frac_sol']):.4f}",
                    fb_med_col,
                    _fmt_num(efb.mediana),
                    _fmt_num(efb.minimo),
                    _fmt_num(efb.maximo),
                    _fmt_num(efb.desv_est),
                    str(efb.n_timeouts),
                    _fmt_num(efb_si.media),
                    _fmt_num(efb_no.media),
                    ram_med_col,
                    _fmt_num(eram.mediana),
                    _fmt_num(eram.minimo),
                    _fmt_num(eram.maximo),
                    _fmt_num(eram.desv_est),
                    str(eram.n_timeouts),
                    _fmt_num(eram_si.media),
                    _fmt_num(eram_no.media),
                ]
            )

    with open(ruta_tex_b1, "w", encoding="utf-8") as f:
        f.write(formatear_cabecera_info(info, prefijo="% ") + "\n")
        f.write("% Fragmento LaTeX generado automáticamente por vertex_cover.py (exp-b1)\n")
        f.write("\\begin{tabular}{rrrrrrrr}\n")
        f.write("\\toprule\n")
        f.write(
            "$k$ & Frac.\\ sol. & FB total (s) & FB SÍ (s) & FB NO (s) & "
            "Ramif.\\ total (s) & Ramif.\\ SÍ (s) & Ramif.\\ NO (s) \\\\\n"
        )
        f.write("\\midrule\n")
        coords_fb: list[str] = []
        coords_ram: list[str] = []
        for fl in filas_b1:
            efb = fl["est_fb_all"]
            efb_si = fl["est_fb_si"]
            efb_no = fl["est_fb_no"]
            eram = fl["est_ram_all"]
            eram_si = fl["est_ram_si"]
            eram_no = fl["est_ram_no"]
            assert isinstance(efb, EstadisticasTiempo)
            assert isinstance(efb_si, EstadisticasTiempo)
            assert isinstance(efb_no, EstadisticasTiempo)
            assert isinstance(eram, EstadisticasTiempo)
            assert isinstance(eram_si, EstadisticasTiempo)
            assert isinstance(eram_no, EstadisticasTiempo)

            fb_si_t = f"{efb_si.media:.5f}" if efb_si.media is not None else "--"
            fb_no_t = f"{efb_no.media:.5f}" if efb_no.media is not None else "--"
            ram_si_t = f"{eram_si.media:.5f}" if eram_si.media is not None else "--"
            ram_no_t = f"{eram_no.media:.5f}" if eram_no.media is not None else "--"
            f.write(
                f"{fl['k']} & {float(fl['frac_sol']):.2f} & "
                f"{_fmt_tex_tiempo(efb, 5)} & {fb_si_t} & {fb_no_t} & "
                f"{_fmt_tex_tiempo(eram, 5)} & {ram_si_t} & {ram_no_t} \\\\\n"
            )
            if not efb.hubo_timeout and efb.media is not None:
                coords_fb.append(f"({fl['k']},{efb.media:.6f})")
            if not eram.hubo_timeout and eram.media is not None:
                coords_ram.append(f"({fl['k']},{eram.media:.6f})")
        f.write("\\bottomrule\n")
        f.write("\\end{tabular}\n\n")
        f.write("% Bloques pgfplots para B1 (n fijo, k variable)\n")
        f.write(f"% v1_fuerza_bruta\n% \\addplot coordinates {{ {' '.join(coords_fb)} }};\n")
        f.write(f"% v1_ramificacion\n% \\addplot coordinates {{ {' '.join(coords_ram)} }};\n")

    if filas_b2:
        with open(ruta_csv_b2, "w", encoding="utf-8", newline="") as f:
            f.write(formatear_cabecera_info(info, prefijo="# ") + "\n")
            writer = csv.writer(f)
            writer.writerow(
                [
                    "n",
                    "p",
                    "n_reps",
                    "m_prom",
                    "tau_prom",
                    "regimen",
                    "k_prom",
                    "ram_media_s",
                    "ram_mediana_s",
                    "ram_min_s",
                    "ram_max_s",
                    "ram_std_s",
                    "ram_timeouts",
                    "fb_media_s",
                    "fb_mediana_s",
                    "fb_min_s",
                    "fb_max_s",
                    "fb_std_s",
                    "fb_timeouts",
                ]
            )
            for fl in filas_b2:
                eram = fl["est_ram"]
                efb = fl["est_fb"]
                assert isinstance(eram, EstadisticasTiempo)
                assert efb is None or isinstance(efb, EstadisticasTiempo)
                ram_med_col = (
                    f">{eram.limite_s:g} s" if eram.hubo_timeout else _fmt_num(eram.media)
                )
                if efb is None:
                    fb_cols = ["", "", "", "", "", ""]
                else:
                    fb_med_col = (
                        f">{efb.limite_s:g} s" if efb.hubo_timeout else _fmt_num(efb.media)
                    )
                    fb_cols = [
                        fb_med_col,
                        _fmt_num(efb.mediana),
                        _fmt_num(efb.minimo),
                        _fmt_num(efb.maximo),
                        _fmt_num(efb.desv_est),
                        str(efb.n_timeouts),
                    ]
                writer.writerow(
                    [
                        fl["n"],
                        f"{float(fl['p']):.1f}",
                        fl["n_reps"],
                        f"{float(fl['m_prom']):.2f}",
                        f"{float(fl['tau_prom']):.2f}",
                        fl["regimen"],
                        f"{float(fl['k_prom']):.2f}",
                        ram_med_col,
                        _fmt_num(eram.mediana),
                        _fmt_num(eram.minimo),
                        _fmt_num(eram.maximo),
                        _fmt_num(eram.desv_est),
                        str(eram.n_timeouts),
                        *fb_cols,
                    ]
                )

        with open(ruta_tex_b2, "w", encoding="utf-8") as f:
            f.write(formatear_cabecera_info(info, prefijo="% ") + "\n")
            f.write("% Fragmento LaTeX generado automáticamente por vertex_cover.py (exp-b2)\n")
            f.write("\\begin{tabular}{rrrrlrr}\n")
            f.write("\\toprule\n")
            f.write(
                "$n$ & $p$ & $|A|_{\\text{prom}}$ & $\\tau_{\\text{prom}}$ & "
                "Régimen ($k$) & Ramificación (s) & Fuerza bruta (s) \\\\\n"
            )
            f.write("\\midrule\n")
            for fl in filas_b2:
                eram = fl["est_ram"]
                efb = fl["est_fb"]
                assert isinstance(eram, EstadisticasTiempo)
                assert efb is None or isinstance(efb, EstadisticasTiempo)
                reg_tex = str(fl["regimen"]).replace("tau", "$\\tau$")
                fb_tex = _fmt_tex_tiempo(efb, 5) if efb is not None else "--"
                f.write(
                    f"{fl['n']} & {float(fl['p']):.1f} & {float(fl['m_prom']):.1f} & "
                    f"{float(fl['tau_prom']):.1f} & {reg_tex} & "
                    f"{_fmt_tex_tiempo(eram, 5)} & {fb_tex} \\\\\n"
                )
            f.write("\\bottomrule\n")
            f.write("\\end{tabular}\n\n")

            f.write("% Bloques pgfplots para B2 (v1_ramificacion en k = tau-1, tau, tau+2)\n")
            densidades = sorted({float(fl["p"]) for fl in filas_b2})
            for p_val in densidades:
                for reg in ("tau-1", "tau", "tau+2"):
                    coords: list[str] = []
                    for fl in filas_b2:
                        if abs(float(fl["p"]) - p_val) < 1e-9 and fl["regimen"] == reg:
                            eram = fl["est_ram"]
                            assert isinstance(eram, EstadisticasTiempo)
                            if not eram.hubo_timeout and eram.media is not None:
                                coords.append(f"({fl['n']},{eram.media:.6f})")
                    f.write(f"% v1_ramificacion p={p_val:.1f} regimen={reg}\n")
                    f.write(f"% \\addplot coordinates {{ {' '.join(coords)} }};\n")


# ---------- Experimento C (Sección E: Ramificación base vs Ramificación mejorada) ----------
def experimento_c(
    tamanos: Sequence[int] = (15, 20, 25, 30),
    densidades: Sequence[float] = (0.1, 0.3, 0.5),
    repeticiones: int = 10,
    limite_s: float | None = None,
    directorio_salida: str | Path | None = None,
) -> list[dict[str, object]]:
    """Compara v1_ramificacion vs v1_ramificacion_mejorada en el umbral crítico k = tau-1 y k = tau."""
    info = obtener_info_sistema()
    print(formatear_cabecera_info(info, prefijo="# "))
    print("\n=== Exp-C: v1_ramificacion vs v1_ramificacion_mejorada (k = tau-1 y k = tau) ===")
    print(
        f"{'n':>3} {'p':>5} {'tau_pr':>7} {'regimen':>7} "
        f"{'ram_base(s)':>12} {'ram_mej(s)':>12} {'speedup':>9}",
        flush=True,
    )
    filas: list[dict[str, object]] = []
    for n in tamanos:
        for p in densidades:
            instancias: list[tuple[list[Arista], int]] = []
            for r in range(repeticiones):
                ar = generar_grafo(n, p, seed=semilla_experimento(n, p, r))
                # Usamos v1_ramificacion_mejorada incrementalmente para obtener tau rápido
                cota = cota_inferior_emparejamiento(ar, ())
                tau = n
                for k_cand in range(cota, n + 1):
                    sol = v1_ramificacion_mejorada(n, ar, k_cand)
                    if sol is not None:
                        tau = k_cand
                        break
                instancias.append((ar, tau))

            tau_prom = statistics.mean(t for _, t in instancias)
            for nombre_reg, delta in (("tau-1", -1), ("tau", 0)):
                t_base: list[float] = []
                t_mej: list[float] = []
                to_base = 0
                to_mej = 0
                for ar, tau in instancias:
                    k_val = max(0, min(n, tau + delta))
                    s_b: list[int] | None = None
                    s_m: list[int] | None = None
                    try:
                        res_b, tb = medir(v1_ramificacion, n, ar, k_val, limite_s=limite_s)
                        assert res_b is None or (isinstance(res_b, list) and es_cobertura(ar, res_b))
                        s_b = res_b
                        t_base.append(tb)
                    except TiempoAgotado:
                        to_base += 1

                    try:
                        res_m, tm = medir(
                            v1_ramificacion_mejorada, n, ar, k_val, limite_s=limite_s
                        )
                        assert res_m is None or (isinstance(res_m, list) and es_cobertura(ar, res_m))
                        s_m = res_m
                        t_mej.append(tm)
                    except TiempoAgotado:
                        to_mej += 1

                    if to_base == 0 and to_mej == 0:
                        assert (s_b is None) == (s_m is None)

                est_base = calcular_estadisticas(t_base, to_base, limite_s)
                est_mej = calcular_estadisticas(t_mej, to_mej, limite_s)
                if (
                    not est_base.hubo_timeout
                    and not est_mej.hubo_timeout
                    and est_base.media
                    and est_mej.media
                    and est_mej.media > 0
                ):
                    speedup = est_base.media / est_mej.media
                    sp_str = f"{speedup:>8.2f}x"
                else:
                    speedup = None
                    sp_str = f"{'--':>9}"

                print(
                    f"{n:>3} {p:>5.1f} {tau_prom:>7.1f} {nombre_reg:>7} "
                    f"{est_base.formatear_media(12, 5)} {est_mej.formatear_media(12, 5)} {sp_str}",
                    flush=True,
                )
                filas.append(
                    {
                        "n": n,
                        "p": p,
                        "n_reps": repeticiones,
                        "tau_prom": tau_prom,
                        "regimen": nombre_reg,
                        "est_base": est_base,
                        "est_mej": est_mej,
                        "speedup": speedup,
                    }
                )

    if directorio_salida is not None:
        out_dir = Path(directorio_salida)
        out_dir.mkdir(parents=True, exist_ok=True)
        ruta_csv = out_dir / "exp_c_mejorada.csv"
        with open(ruta_csv, "w", encoding="utf-8", newline="") as f:
            f.write(formatear_cabecera_info(info, prefijo="# ") + "\n")
            writer = csv.writer(f)
            writer.writerow(
                [
                    "n",
                    "p",
                    "n_reps",
                    "tau_prom",
                    "regimen",
                    "base_media_s",
                    "base_std_s",
                    "mej_media_s",
                    "mej_std_s",
                    "speedup",
                ]
            )
            for fl in filas:
                eb = fl["est_base"]
                em = fl["est_mej"]
                assert isinstance(eb, EstadisticasTiempo)
                assert isinstance(em, EstadisticasTiempo)
                writer.writerow(
                    [
                        fl["n"],
                        f"{float(fl['p']):.1f}",
                        fl["n_reps"],
                        f"{float(fl['tau_prom']):.2f}",
                        fl["regimen"],
                        _fmt_num(eb.media),
                        _fmt_num(eb.desv_est),
                        _fmt_num(em.media),
                        _fmt_num(em.desv_est),
                        f"{float(fl['speedup']):.3f}" if fl["speedup"] is not None else "",
                    ]
                )
    return filas


# ---------- Demo (Figura 1, A4) e Interfaz CLI (B) ----------
def ejecutar_demo() -> None:
    """Ejecuta la demostración rápida sobre el grafo de la Figura 1 del enunciado."""
    # Ejemplo de la Figura 1 del enunciado:
    # Vértices originales 1..6 reetiquetados a 0..5 (0-based, restando 1: v_0 = v_1 - 1)
    # con n = 6 vértices reales (sin vértice aislado artificial).
    # Aristas originales (1-based): (1,6), (1,5), (3,5), (3,6), (5,6), (2,6), (4,5)
    # Aristas en 0-based:           (0,5), (0,4), (2,4), (2,5), (4,5), (1,5), (3,4)
    # Correspondencia de cobertura mínima: {5, 6} del enunciado pasa a ser {4, 5} en 0-based.
    n_ej = 6
    ar_ej = normalizar_grafo(
        n_ej,
        [(0, 5), (0, 4), (2, 4), (2, 5), (4, 5), (1, 5), (3, 4)],
    )
    print("=== Demo: Grafo de la Figura 1 (n=6, m=7, vértices 0..5) ===")
    print("Aristas (0-based):", ar_ej)
    sol_v1 = v1_ramificacion(n_ej, ar_ej, 2)
    sol_v2 = v2_incremental(n_ej, ar_ej)
    print(f"V1 (k=2): {sol_v1} (es_cobertura={es_cobertura(ar_ej, sol_v1 or [])})")
    print(f"V2 (ópt): {sol_v2} (tamaño={len(sol_v2)}, es_cobertura={es_cobertura(ar_ej, sol_v2)})")


def construir_parser() -> argparse.ArgumentParser:
    """Construye el parser de línea de comandos con subcomandos."""
    parser = argparse.ArgumentParser(
        prog="vertex_cover.py",
        description="Algoritmos exactos para Vertex Cover (V1: decisión k, V2: cobertura mínima).",
    )
    subparsers = parser.add_subparsers(dest="subcomando")

    # demo
    subparsers.add_parser(
        "demo",
        help="Ejecuta el ejemplo de la Figura 1 del enunciado.",
    )

    # v1
    p_v1 = subparsers.add_parser(
        "v1",
        help="Resuelve V1 (¿existe cobertura de tamaño k?) sobre un archivo de grafo.",
    )
    p_v1.add_argument(
        "--grafo",
        required=True,
        help="Ruta al archivo de grafo ('n m' y m líneas 'u v', o '-' para stdin).",
    )
    p_v1.add_argument(
        "--k",
        required=True,
        type=int,
        help="Tamaño k de la cobertura buscada.",
    )
    p_v1.add_argument(
        "--metodo",
        choices=("ramificacion", "bruta", "mejorada"),
        default="ramificacion",
        help="Algoritmo a utilizar (por defecto: ramificacion).",
    )
    p_v1.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Límite de tiempo opcional en segundos.",
    )

    # v2
    p_v2 = subparsers.add_parser(
        "v2",
        help="Resuelve V2 (cobertura de tamaño mínimo) sobre un archivo de grafo.",
    )
    p_v2.add_argument(
        "--grafo",
        required=True,
        help="Ruta al archivo de grafo ('n m' y m líneas 'u v', o '-' para stdin).",
    )
    p_v2.add_argument(
        "--metodo",
        choices=("incremental", "bruta"),
        default="incremental",
        help="Algoritmo a utilizar (por defecto: incremental).",
    )
    p_v2.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Límite de tiempo opcional en segundos.",
    )

    # exp-a
    p_expa = subparsers.add_parser(
        "exp-a",
        help="Ejecuta el Experimento A (V2: incremental vs fuerza bruta) y guarda CSV/LaTeX.",
    )
    p_expa.add_argument(
        "--reps",
        type=int,
        default=10,
        help="Número de repeticiones por celda (por defecto: 10).",
    )
    p_expa.add_argument(
        "--rapido",
        action="store_true",
        help="Modo rápido para pruebas de humo (3 repeticiones).",
    )
    p_expa.add_argument(
        "--salida",
        default="resultados",
        help="Directorio de salida para CSV y fragmentos LaTeX (por defecto: resultados).",
    )
    p_expa.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Límite de tiempo por llamada en segundos (por defecto: sin límite).",
    )
    p_expa.add_argument(
        "--bruta-extra",
        type=int,
        default=None,
        metavar="N",
        help="Mide fuerza bruta con 1 repetición adicional en n=N (ej. 22 o 25).",
    )

    # exp-b
    p_expb = subparsers.add_parser(
        "exp-b",
        help="Ejecuta el Experimento B (V1: partes B1 y B2) y guarda CSV/LaTeX.",
    )
    p_expb.add_argument(
        "--reps",
        type=int,
        default=10,
        help="Número de repeticiones por celda (por defecto: 10).",
    )
    p_expb.add_argument(
        "--rapido",
        action="store_true",
        help="Modo rápido para pruebas de humo (3 repeticiones).",
    )
    p_expb.add_argument(
        "--salida",
        default="resultados",
        help="Directorio de salida para CSV y fragmentos LaTeX (por defecto: resultados).",
    )
    p_expb.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Límite de tiempo por llamada en segundos (por defecto: sin límite).",
    )

    # exp-c (opcional sección E)
    p_expc = subparsers.add_parser(
        "exp-c",
        help="Compara v1_ramificacion vs v1_ramificacion_mejorada (Sección E).",
    )
    p_expc.add_argument(
        "--reps",
        type=int,
        default=10,
        help="Número de repeticiones por celda (por defecto: 10).",
    )
    p_expc.add_argument(
        "--rapido",
        action="store_true",
        help="Modo rápido para pruebas de humo (3 repeticiones).",
    )
    p_expc.add_argument(
        "--salida",
        default="resultados",
        help="Directorio de salida para CSV (por defecto: resultados).",
    )
    p_expc.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Límite de tiempo por llamada en segundos.",
    )

    # info
    subparsers.add_parser(
        "info",
        help="Muestra información del sistema, CPU, RAM, versión de Python y fecha.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada principal de la interfaz de línea de comandos."""
    parser = construir_parser()
    lista_args = list(argv) if argv is not None else sys.argv[1:]

    if not lista_args:
        ejecutar_demo()
        print()
        parser.print_help()
        return 0

    args = parser.parse_args(lista_args)

    if args.subcomando == "demo":
        ejecutar_demo()
        return 0

    if args.subcomando == "info":
        print(formatear_cabecera_info())
        return 0

    if args.subcomando == "v1":
        try:
            n, aristas = leer_grafo_archivo(args.grafo)
        except ValueError as exc:
            print(f"Error de entrada: {exc}", file=sys.stderr)
            return 2

        if args.k < 0 or args.k > n:
            print(
                f"Error de entrada: k={args.k} fuera del rango válido [0, {n}].",
                file=sys.stderr,
            )
            return 2

        if args.metodo == "ramificacion":
            fn_v1 = v1_ramificacion
        elif args.metodo == "bruta":
            fn_v1 = v1_fuerza_bruta
        else:
            fn_v1 = v1_ramificacion_mejorada

        try:
            t0 = time.perf_counter()
            sol = fn_v1(n, aristas, args.k, limite_s=args.timeout)
            dt = time.perf_counter() - t0
        except TiempoAgotado as exc:
            print(f"Tiempo agotado: {exc}", file=sys.stderr)
            return 1

        if sol is None:
            print(f"No existe cobertura de tamaño {args.k}")
            print(f"Tamaño: 0 (buscado k={args.k})")
            print(f"Tiempo: {dt:.6f} s")
            print("Verificación es_cobertura: N/A (sin solución)")
        else:
            valida = es_cobertura(aristas, sol)
            print(f"Cobertura encontrada: {sol}")
            print(f"Tamaño: {len(sol)}")
            print(f"Tiempo: {dt:.6f} s")
            print(f"Verificación es_cobertura: {valida}")
        return 0

    if args.subcomando == "v2":
        try:
            n, aristas = leer_grafo_archivo(args.grafo)
        except ValueError as exc:
            print(f"Error de entrada: {exc}", file=sys.stderr)
            return 2

        fn_v2 = v2_incremental if args.metodo == "incremental" else v2_fuerza_bruta
        try:
            t0 = time.perf_counter()
            sol = fn_v2(n, aristas, limite_s=args.timeout)
            dt = time.perf_counter() - t0
        except TiempoAgotado as exc:
            print(f"Tiempo agotado: {exc}", file=sys.stderr)
            return 1

        valida = es_cobertura(aristas, sol)
        print(f"Cobertura mínima encontrada: {sol}")
        print(f"Tamaño: {len(sol)}")
        print(f"Tiempo: {dt:.6f} s")
        print(f"Verificación es_cobertura: {valida}")
        return 0

    if args.subcomando == "exp-a":
        reps = 3 if args.rapido else args.reps
        if reps <= 0:
            print("Error: --reps debe ser >= 1.", file=sys.stderr)
            return 2
        experimento_v2(
            repeticiones=reps,
            limite_bruta=20,
            limite_s=args.timeout,
            bruta_extra=args.bruta_extra,
            directorio_salida=args.salida,
        )
        return 0

    if args.subcomando == "exp-b":
        reps = 3 if args.rapido else args.reps
        if reps <= 0:
            print("Error: --reps debe ser >= 1.", file=sys.stderr)
            return 2
        experimento_v1(
            repeticiones=reps,
            limite_s=args.timeout,
            ejecutar_b2=True,
            limite_bruta_b2=20,
            directorio_salida=args.salida,
        )
        return 0

    if args.subcomando == "exp-c":
        reps = 3 if args.rapido else args.reps
        if reps <= 0:
            print("Error: --reps debe ser >= 1.", file=sys.stderr)
            return 2
        experimento_c(
            repeticiones=reps,
            limite_s=args.timeout,
            directorio_salida=args.salida,
        )
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
