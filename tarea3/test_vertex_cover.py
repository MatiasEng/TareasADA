"""Suite de pruebas exhaustivas para vertex_cover.py (Sección C).

Ejecutar con:
    python3 -m unittest -v
"""

from __future__ import annotations

import io
import itertools
import math
import random
import tempfile
import unittest
from collections.abc import Iterable, Sequence
from pathlib import Path

import vertex_cover as vc
from vertex_cover import (
    Arista,
    TiempoAgotado,
    cota_inferior_emparejamiento,
    es_cobertura,
    generar_grafo,
    leer_grafo_archivo,
    leer_grafo_stream,
    main,
    normalizar_grafo,
    v1_fuerza_bruta,
    v1_ramificacion,
    v1_ramificacion_mejorada,
    v2_fuerza_bruta,
    v2_incremental,
)


# ---------- Oráculo independiente (itertools + sets, sin reutilizar v2_fuerza_bruta) ----------
def oraculo_es_cobertura(aristas: Sequence[Arista], subconjunto: set[int]) -> bool:
    """Oráculo independiente que verifica si un conjunto de vértices cubre todas las aristas."""
    for u, v in aristas:
        if u not in subconjunto and v not in subconjunto:
            return False
    return True


def oraculo_tau_y_coberturas(n: int, aristas: Sequence[Arista]) -> tuple[int, list[set[int]]]:
    """Calcula el tamaño mínimo tau de cobertura y todas las coberturas óptimas con itertools + sets."""
    universo = list(range(n))
    for k in range(n + 1):
        optimas: list[set[int]] = []
        for comb in itertools.combinations(universo, k):
            cand = set(comb)
            if oraculo_es_cobertura(aristas, cand):
                optimas.append(cand)
        if optimas:
            return k, optimas
    return n, [set(universo)]


def oraculo_completar_parcial(
    n: int,
    aristas: Sequence[Arista],
    parcial: Iterable[int],
) -> int:
    """Calcula por fuerza bruta el mínimo número de vértices adicionales para completar C a cobertura."""
    c_base = set(parcial)
    if oraculo_es_cobertura(aristas, c_base):
        return 0
    restantes = [v for v in range(n) if v not in c_base]
    for r in range(1, len(restantes) + 1):
        for extra in itertools.combinations(restantes, r):
            if oraculo_es_cobertura(aristas, c_base | set(extra)):
                return r
    return len(restantes)


class TestVertexCover(unittest.TestCase):
    """Pruebas unitarias para todos los algoritmos, cotas y utilidades de Vertex Cover."""

    # 1. Grafo sin aristas: v2 -> [], y v1 con k=1 devuelve una cobertura de tamaño 1.
    def test_01_grafo_sin_aristas(self) -> None:
        """Grafo vacío: v2 devuelve [] y v1 con k=1 devuelve una cobertura válida de tamaño 1."""
        for n in (1, 4, 7):
            aristas: list[Arista] = []
            self.assertEqual(v2_incremental(n, aristas), [])
            self.assertEqual(v2_fuerza_bruta(n, aristas), [])
            for fn_v1 in (v1_ramificacion, v1_fuerza_bruta, v1_ramificacion_mejorada):
                sol_k0 = fn_v1(n, aristas, 0)
                self.assertEqual(sol_k0, [])
                sol_k1 = fn_v1(n, aristas, 1)
                self.assertIsNotNone(sol_k1)
                assert sol_k1 is not None
                self.assertEqual(len(sol_k1), 1)
                self.assertTrue(es_cobertura(aristas, sol_k1))

    # 2. K_n (n=2..8): tau = n-1.
    def test_02_grafo_completo_kn(self) -> None:
        """En el grafo completo K_n (n=2..8), el tamaño mínimo de cobertura es tau = n - 1."""
        for n in range(2, 9):
            aristas = [(u, v) for u in range(n) for v in range(u + 1, n)]
            sol_inc = v2_incremental(n, aristas)
            sol_fb = v2_fuerza_bruta(n, aristas)
            self.assertEqual(len(sol_inc), n - 1)
            self.assertEqual(len(sol_fb), n - 1)
            self.assertTrue(es_cobertura(aristas, sol_inc))
            self.assertTrue(es_cobertura(aristas, sol_fb))
            self.assertIsNone(v1_ramificacion(n, aristas, n - 2))
            self.assertIsNone(v1_ramificacion_mejorada(n, aristas, n - 2))

    # 3. Estrella, Camino P_n, Ciclo C_n, Bipartito completo K_{a,b}, Emparejamiento perfecto.
    def test_03_familias_clasicas(self) -> None:
        """Verifica tau en estrella, camino P_n, ciclo C_n, K_{a,b} y emparejamiento perfecto."""
        # Estrella S_n (centro 0 conectado a 1..n-1): tau = 1
        for n in range(3, 10):
            estrella = [(0, i) for i in range(1, n)]
            sol = v2_incremental(n, estrella)
            self.assertEqual(len(sol), 1)
            self.assertTrue(es_cobertura(estrella, sol))

        # Camino P_n: tau = floor(n/2)
        for n in range(2, 11):
            camino = [(i, i + 1) for i in range(n - 1)]
            sol = v2_incremental(n, camino)
            self.assertEqual(len(sol), n // 2)
            self.assertTrue(es_cobertura(camino, sol))

        # Ciclo C_n (n >= 3): tau = ceil(n/2)
        for n in range(3, 11):
            ciclo = [(i, i + 1) for i in range(n - 1)] + [(0, n - 1)]
            sol = v2_incremental(n, ciclo)
            self.assertEqual(len(sol), math.ceil(n / 2))
            self.assertTrue(es_cobertura(ciclo, sol))

        # Bipartito completo K_{a,b}: tau = min(a, b)
        for a in range(1, 6):
            for b in range(1, 6):
                n = a + b
                kab = [(u, a + v) for u in range(a) for v in range(b)]
                sol = v2_incremental(n, kab)
                self.assertEqual(len(sol), min(a, b))
                self.assertTrue(es_cobertura(kab, sol))

        # Emparejamiento perfecto (n par): tau = nu = n/2
        for m in range(1, 6):
            n = 2 * m
            emparejamiento = [(2 * i, 2 * i + 1) for i in range(m)]
            nu = cota_inferior_emparejamiento(emparejamiento, ())
            sol = v2_incremental(n, emparejamiento)
            self.assertEqual(nu, m)
            self.assertEqual(len(sol), m)
            self.assertTrue(es_cobertura(emparejamiento, sol))

    # 4. Figura 1: tau = 2 y la cobertura mínima es la del enunciado (en 0-based: {4, 5}).
    def test_04_figura1_enunciado(self) -> None:
        """Verifica que la Figura 1 tenga tau = 2 y su única cobertura mínima sea {4, 5} (0-based)."""
        ruta_fig1 = Path("ejemplos/figura1.txt")
        self.assertTrue(ruta_fig1.is_file(), "Debe existir ejemplos/figura1.txt")
        n, aristas = leer_grafo_archivo(str(ruta_fig1))
        self.assertEqual(n, 6)
        self.assertEqual(len(aristas), 7)

        tau_oraculo, coberturas_opt = oraculo_tau_y_coberturas(n, aristas)
        self.assertEqual(tau_oraculo, 2)
        self.assertEqual(coberturas_opt, [{4, 5}])

        sol_v2_inc = v2_incremental(n, aristas)
        sol_v2_fb = v2_fuerza_bruta(n, aristas)
        self.assertEqual(sol_v2_inc, [4, 5])
        self.assertEqual(sol_v2_fb, [4, 5])

        for fn_v1 in (v1_ramificacion, v1_fuerza_bruta, v1_ramificacion_mejorada):
            self.assertIsNone(fn_v1(n, aristas, 1))
            self.assertEqual(sorted(fn_v1(n, aristas, 2) or []), [4, 5])

    # 5. Aleatorios: n en 1..12, p en {0.1,0.3,0.5,0.7,0.9}, >= 300 grafos con semillas fijas.
    def test_05_grafos_aleatorios_contra_oraculo(self) -> None:
        """Compara v2_incremental, v1_ramificacion, v1_fuerza_bruta y v1_ramificacion_mejorada contra el oráculo en 300 grafos."""
        densidades = (0.1, 0.3, 0.5, 0.7, 0.9)
        total_grafos = 0
        # 12 tamaños * 5 densidades * 5 repeticiones = 300 grafos
        for n in range(1, 13):
            for idx_p, p in enumerate(densidades):
                for rep in range(5):
                    seed = 100_003 * n + 1009 * idx_p + rep
                    aristas = generar_grafo(n, p, seed=seed)
                    total_grafos += 1

                    tau, _ = oraculo_tau_y_coberturas(n, aristas)
                    sol_v2 = v2_incremental(n, aristas)
                    self.assertEqual(len(sol_v2), tau)
                    self.assertTrue(oraculo_es_cobertura(aristas, set(sol_v2)))

                    for k in range(0, n + 1):
                        existe_esperado = k >= tau
                        sr = v1_ramificacion(n, aristas, k)
                        sb = v1_fuerza_bruta(n, aristas, k)
                        sm = v1_ramificacion_mejorada(n, aristas, k)

                        self.assertEqual(sr is not None, existe_esperado)
                        self.assertEqual(sb is not None, existe_esperado)
                        self.assertEqual(sm is not None, existe_esperado)

                        if existe_esperado:
                            assert sr is not None and sb is not None and sm is not None
                            self.assertEqual(len(sr), k)
                            self.assertEqual(len(sb), k)
                            self.assertEqual(len(sm), k)
                            self.assertEqual(len(set(sr)), k)
                            self.assertEqual(len(set(sb)), k)
                            self.assertEqual(len(set(sm)), k)
                            self.assertTrue(oraculo_es_cobertura(aristas, set(sr)))
                            self.assertTrue(oraculo_es_cobertura(aristas, set(sb)))
                            self.assertTrue(oraculo_es_cobertura(aristas, set(sm)))

        self.assertGreaterEqual(total_grafos, 300)

    # 6. Cota inferior: nu <= tau <= 2*nu y Lema 1 para C parcial aleatorio.
    def test_06_cota_inferior_y_lema1(self) -> None:
        """Verifica nu <= tau <= 2*nu y cota_inferior_emparejamiento(aristas, C) <= costo real de completar C."""
        rng = random.Random(202503)
        for n in range(1, 12):
            for p in (0.15, 0.35, 0.6, 0.85):
                for r in range(4):
                    aristas = generar_grafo(n, p, seed=5000 * n + int(100 * p) + r)
                    nu = cota_inferior_emparejamiento(aristas, ())
                    tau, _ = oraculo_tau_y_coberturas(n, aristas)
                    self.assertLessEqual(nu, tau)
                    self.assertLessEqual(tau, 2 * nu)

                    # Probar subconjuntos parciales C aleatorios para verificar el Lema 1
                    for _ in range(3):
                        tam_c = rng.randint(0, n)
                        c_parcial = rng.sample(range(n), tam_c)
                        cota = cota_inferior_emparejamiento(aristas, c_parcial)
                        min_adicional = oraculo_completar_parcial(n, aristas, c_parcial)
                        self.assertLessEqual(
                            cota,
                            min_adicional,
                            msg=f"Fallo Lema 1 en n={n}, aristas={aristas}, C={c_parcial}",
                        )

    # 7. Bordes: k=0, k=n, k<0, k>n, k>tau (el relleno debe dar tamaño exacto k).
    def test_07_casos_borde_k(self) -> None:
        """Verifica comportamiento en k=0, k=n, k<0, k>n y relleno hasta tamaño exacto k > tau."""
        n = 6
        aristas = [(0, 1), (1, 2)]  # tau = 1 (vértice 1)
        for fn_v1 in (v1_ramificacion, v1_fuerza_bruta, v1_ramificacion_mejorada):
            # k < 0 y k > n -> None
            self.assertIsNone(fn_v1(n, aristas, -1))
            self.assertIsNone(fn_v1(n, aristas, -10))
            self.assertIsNone(fn_v1(n, aristas, n + 1))
            self.assertIsNone(fn_v1(n, aristas, n + 5))

            # k = 0 con aristas -> None; sin aristas -> []
            self.assertIsNone(fn_v1(n, aristas, 0))
            self.assertEqual(fn_v1(n, [], 0), [])

            # k = n -> devuelve los n vértices
            sol_n = fn_v1(n, aristas, n)
            self.assertEqual(sol_n, list(range(n)))

            # k > tau -> relleno debe dar tamaño exacto k sin duplicados
            for k in range(1, n + 1):
                sol_k = fn_v1(n, aristas, k)
                self.assertIsNotNone(sol_k)
                assert sol_k is not None
                self.assertEqual(len(sol_k), k)
                self.assertEqual(len(set(sol_k)), k)
                self.assertTrue(es_cobertura(aristas, sol_k))

    # 8. Lectura de archivos y validación de grafos: entradas inválidas producen ValueError / exit 2.
    def test_08_lectura_archivos_y_validaciones(self) -> None:
        """Verifica que entradas inválidas (rango, lazos, duplicados, m inconsistente) lancen ValueError."""
        # Vértice fuera de rango
        with self.assertRaises(ValueError):
            normalizar_grafo(4, [(0, 4)])
        with self.assertRaises(ValueError):
            normalizar_grafo(4, [(-1, 2)])

        # Lazo u == v
        with self.assertRaises(ValueError):
            normalizar_grafo(4, [(2, 2)])

        # normalizar_grafo ordena (min, max) y elimina duplicados por defecto (A3)
        self.assertEqual(
            normalizar_grafo(4, [(3, 1), (1, 2), (2, 1), (1, 2)]),
            [(1, 2), (1, 3)],
        )
        # Con rechazar_duplicados=True (usado al leer archivos) lanza ValueError
        with self.assertRaises(ValueError):
            normalizar_grafo(4, [(1, 2), (1, 2)], rechazar_duplicados=True)
        with self.assertRaises(ValueError):
            normalizar_grafo(4, [(1, 2), (2, 1)], rechazar_duplicados=True)

        # generar_grafo con parámetros fuera de rango
        with self.assertRaises(ValueError):
            generar_grafo(-1, 0.5)
        with self.assertRaises(ValueError):
            generar_grafo(5, -0.1)
        with self.assertRaises(ValueError):
            generar_grafo(5, 1.1)

        # Lectura de streams con formato inválido o m inconsistente
        casos_invalidos = [
            "# solo comentarios\n\n",
            "4\n0 1\n",
            "4 2\n0 1\n",  # m=2 pero solo hay 1 arista
            "4 1\n0 1\n1 2\n",  # m=1 pero hay 2 aristas
            "4 1\n0 4\n",  # vértice 4 fuera de rango 0..3
            "4 1\n2 2\n",  # lazo
            "4 2\n0 3\n3 0\n",  # duplicada invertida
            "4 1\n0 1 2\n",  # línea de arista con 3 enteros
        ]
        for texto in casos_invalidos:
            with self.assertRaises(ValueError):
                leer_grafo_stream(io.StringIO(texto))

        # Lectura válida con comentarios y líneas vacías + ordenamiento de (v, u) -> (u, v)
        texto_valido = """
        # Comentario inicial
        4 2

        3 1
        # Comentario intermedio
        2 0
        """
        n_leido, ar_leidas = leer_grafo_stream(io.StringIO(texto_valido))
        self.assertEqual(n_leido, 4)
        self.assertEqual(ar_leidas, [(0, 2), (1, 3)])

        # Código de salida 2 de la CLI ante archivo inválido
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as tf:
            tf.write("3 2\n0 1\n")  # m inconsistente
            ruta_temp = tf.name
        try:
            with io.StringIO() as buf_err:
                old_err = vc.sys.stderr
                vc.sys.stderr = buf_err
                try:
                    rc = main(["v2", "--grafo", ruta_temp])
                finally:
                    vc.sys.stderr = old_err
            self.assertEqual(rc, 2)
        finally:
            Path(ruta_temp).unlink(missing_ok=True)

    # 9. Timeout opcional lanza TiempoAgotado
    def test_09_timeout_opcional(self) -> None:
        """Verifica que limite_s pequeño lance TiempoAgotado."""
        ar = generar_grafo(22, 0.4, seed=123)
        with self.assertRaises(TiempoAgotado):
            v2_fuerza_bruta(22, ar, limite_s=0.0001)


if __name__ == "__main__":
    unittest.main()
