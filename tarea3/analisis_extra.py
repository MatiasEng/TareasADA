# analisis_extra.py
# Ejecutar (en la misma carpeta que vertex_cover.py):  python3 analisis_extra.py [--salida resultados]
"""Mediciones complementarias citadas en el informe (Sección de análisis).

1) Brecha entre la cota de emparejamiento y el óptimo: para los MISMOS grafos del
   experimento A (misma fórmula de semillas) calcula nu (tamaño del emparejamiento
   maximal voraz de cota_inferior_emparejamiento) y verifica que |A| coincide con el
   CSV del experimento A (comprobación de que son los mismos grafos).
   También calcula nu para los grafos del experimento B1 (n=18, p=0.3).
2) Sonda en grafos densos: compara v1_ramificacion y v1_fuerza_bruta con k = tau-1
   (el caso más difícil de ramificación) en n=25 (r=0,1,2) y n=30 (r=0,1), p=0.5.
   Una sola ejecución por instancia (cada una dura entre fracciones de segundo y ~20 s).

Escribe resultados/extra_nu.csv y resultados/extra_denso.csv.
Semillas: seed(n,p,r) = 1_000_003*n + 1009*round(100*p) + r
"""

from __future__ import annotations

import argparse
import csv
import math
import pathlib
import time

from vertex_cover import (
    cota_inferior_emparejamiento,
    generar_grafo,
    v1_fuerza_bruta,
    v1_ramificacion,
    v2_incremental,
)


def semilla(n: int, p: float, r: int) -> int:
    return 1_000_003 * n + 1009 * round(100 * p) + r


def leer_csv(ruta: pathlib.Path) -> list[dict[str, str]]:
    lineas = [
        x
        for x in ruta.read_text(encoding="utf-8").splitlines()
        if not x.startswith("#")
    ]
    return list(csv.DictReader(lineas))


def parte_nu(salida: pathlib.Path, reps: int = 10) -> None:
    ref = {}
    exp_a = salida / "exp_a_v2.csv"
    if exp_a.exists():
        ref = {
            (int(f["n"]), float(f["p"])): float(f["m_prom"])
            for f in leer_csv(exp_a)
            if f["tipo"] == "regular"
        }
    filas = []
    celdas = [(n, p) for n in (5, 10, 15, 20, 25, 30) for p in (0.1, 0.3, 0.5)] + [
        (18, 0.3)
    ]
    for n, p in celdas:
        gs = [generar_grafo(n, p, semilla(n, p, r)) for r in range(reps)]
        nus = [cota_inferior_emparejamiento(g, ()) for g in gs]
        m_prom = sum(len(g) for g in gs) / reps
        if (n, p) in ref and abs(ref[(n, p)] - m_prom) > 0.006:
            raise SystemExit(
                f"Los grafos no coinciden con exp_a_v2.csv en n={n}, p={p}: {m_prom} vs {ref[(n, p)]}"
            )
        filas.append(
            [n, p, f"{m_prom:.2f}", f"{sum(nus) / reps:.2f}", min(nus), max(nus)]
        )
    with open(salida / "extra_nu.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["n", "p", "m_prom", "nu_prom", "nu_min", "nu_max"])
        w.writerows(filas)
    print("extra_nu.csv escrito (", len(filas), "filas )", flush=True)


def parte_denso(salida: pathlib.Path) -> None:
    filas = []
    for n, p, reps in ((25, 0.5, 3), (30, 0.5, 2)):
        for r in range(reps):
            g = generar_grafo(n, p, semilla(n, p, r))
            tau = len(v2_incremental(n, g))
            k = tau - 1
            t0 = time.perf_counter()
            a = v1_ramificacion(n, g, k)
            t_ram = time.perf_counter() - t0
            t0 = time.perf_counter()
            b = v1_fuerza_bruta(n, g, k)
            t_fb = time.perf_counter() - t0
            assert a is None and b is None  # k = tau-1 no tiene solución
            filas.append(
                [
                    n,
                    p,
                    r,
                    len(g),
                    tau,
                    k,
                    math.comb(n, k),
                    f"{t_ram:.4f}",
                    f"{t_fb:.4f}",
                ]
            )
            print(
                f"n={n} r={r} tau={tau} k={k} C(n,k)={math.comb(n, k)} ram={t_ram:.3f}s bruta={t_fb:.3f}s",
                flush=True,
            )
    with open(salida / "extra_denso.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["n", "p", "r", "m", "tau", "k", "comb_n_k", "ram_s", "fb_s"])
        w.writerows(filas)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--salida", default="resultados")
    args = ap.parse_args()
    d = pathlib.Path(args.salida)
    d.mkdir(parents=True, exist_ok=True)
    parte_nu(d)
    parte_denso(d)
