# Contexto del proyecto — Tarea 3: Cobertura de Vértices (Vertex Cover)

**Asignatura:** Análisis y Diseño de Algoritmos
**Tema:** algoritmos exactos para *Vertex Cover* (VC), análisis experimental y comparación de estrategias de ramificación.

Este documento explica **qué hay en la carpeta**, **qué hace cada archivo y cada función a grandes
rasgos**, **cómo se ejecuta todo** y **qué se verificó realmente** (con el comando, su código de
salida y su duración). No reemplaza al informe ni al enunciado: es la guía de navegación del código.

---

## 1. El problema en una frase

Dado un grafo no dirigido $G=(V,A)$, una *cobertura de vértices* es un conjunto $C \subseteq V$ tal
que toda arista de $A$ tiene al menos un extremo en $C$. El proyecto resuelve dos variantes exactas:

- **V1 (decisión):** ¿existe una cobertura de tamaño **exactamente** $k$?
- **V2 (optimización):** ¿cuál es el tamaño mínimo $\tau(G)$ y una cobertura que lo alcanza?

Sobre esa base se comparan implementaciones: fuerza bruta por subconjuntos contra ramificación
acotada (FPT) con poda por cota inferior de emparejamiento, y una versión **mejorada** de la
ramificación (regla de grado alto + ramificar sobre el vértice de grado máximo).

---

## 2. Estructura del directorio

```
tarea3/
├── vertex_cover.py        # Núcleo: algoritmos V1/V2, E/S, medición, experimentos y CLI
├── test_vertex_cover.py   # Suite de pruebas unitarias con oráculo independiente
├── analisis_extra.py      # Mediciones complementarias (cota ν vs τ, sonda en grafos densos)
├── leeme.tex              # Instructivo de uso en LaTeX (requisitos, comandos, compilación)
├── context.md             # Este documento
├── ejemplos/
│   └── figura1.txt        # Grafo de la Figura 1 del enunciado (n=6, m=7, vértices 0..5)
└── resultados/            # Salidas generadas por los experimentos (CSV + fragmentos LaTeX)
    ├── exp_a_v2.csv / .tex          # Experimento A: V2 incremental vs fuerza bruta
    ├── exp_b1_v1_k.csv / .tex       # Experimento B1: V1, n=18, k variable (fracción con solución)
    ├── exp_b2_v1_np.csv / .tex      # Experimento B2: V1, k = tau-1, tau, tau+2 variando n y p
    ├── exp_c_mejorada.csv           # Experimento C: ramificación base vs mejorada
    ├── extra_nu.csv                 # ν (cota) vs τ (óptimo) por celda
    └── extra_denso.csv              # Sonda de fuerza bruta/ramificación en grafos densos
```

### Qué es cada archivo

| Archivo | Rol |
|---|---|
| `vertex_cover.py` | Único módulo de producción. Contiene los cuatro algoritmos exactos, el generador de grafos aleatorios, la lectura de instancias, la capa de medición de tiempos, los tres experimentos y la interfaz de línea de comandos. |
| `test_vertex_cover.py` | Pruebas de correctitud (9 grupos). Compara todas las variantes contra un oráculo escrito aparte, con `itertools.combinations` y conjuntos, para no validar una implementación consigo misma. |
| `analisis_extra.py` | Script auxiliar **opcional**: reutiliza funciones del núcleo para producir dos tablas que el informe cita en la sección de análisis. No implementa algoritmos nuevos. |
| `leeme.tex` | Documento de instrucciones (requisitos, estructura, comandos, compilación). Es la fuente de verdad de "cómo se ejecuta". |
| `ejemplos/figura1.txt` | Instancia pequeña del enunciado, reetiquetada a base 0. Sirve para demos y para el test 04. |
| `resultados/*.csv` | Datos crudos de los experimentos (una fila por celda, con media/mediana/min/máx/desv. estándar y conteo de timeouts). Encabezado con fecha, versión de Python, SO, CPU y RAM de la máquina donde se midió. |
| `resultados/*.tex` | Los mismos datos ya formateados como tabla `booktabs` y bloques `pgfplots` (comentados), listos para `\input` en el informe. |

---

## 3. Qué hace cada bloque de `vertex_cover.py`

El archivo está dividido por comentarios `# ---------- ... ----------`. Resumen por bloque:

### 3.1 Soporte de medición y estadística
- `TiempoAgotado` — excepción que señaliza que un algoritmo superó su límite de tiempo.
- `EstadisticasTiempo` — estructura inmutable con reps, timeouts, media, mediana, mínimo, máximo y
  desviación estándar de una celda experimental; sabe formatearse para consola y para LaTeX.
- `calcular_estadisticas` — agrega una lista de tiempos en esa estructura; si hubo timeouts **no**
  promedia como si fueran tiempos reales (evita sesgar la media hacia abajo).
- `semilla_experimento` — fórmula de semillas `seed(n,p,r) = 1_000_003·n + 1009·round(100p) + r`,
  que garantiza que los grafos de distinta densidad **no** queden anidados unos en otros.

### 3.2 Utilidades de grafos
- `normalizar_grafo` — valida y normaliza aristas (rango de vértices, sin lazos, sin duplicados,
  extremos ordenados, orden lexicográfico). Es la puerta de entrada de toda instancia.
- `es_cobertura` — verificación en $O(|A|)$ de que un conjunto cubre todas las aristas; se usa como
  chequeo final en la CLI y en los tests.
- `generar_grafo` — generador $G(n,p)$ con semilla, usado por todos los experimentos.
- `cota_inferior_emparejamiento` — construye un emparejamiento maximal voraz sobre las aristas aún
  no cubiertas; su tamaño es una cota inferior del VC restante ($\nu \le \tau$). Es la poda que
  hace viable la ramificación.

### 3.3 V1: decisión (¿cobertura de tamaño exactamente $k$?)
- `v1_fuerza_bruta` — enumera los $\binom{n}{k}$ subconjuntos y prueba cada uno con máscaras de bits.
- `_ramificar` + `v1_ramificacion` — ramificación FPT: tomar una arista no cubierta y bifurcar en sus
  dos extremos, podando cuando ni la cota de emparejamiento cabe en el presupuesto restante.
- `_ramificar_mejorada` + `v1_ramificacion_mejorada` — misma respuesta, mejor árbol: aplica la regla
  de grado alto ($\deg(v) > k \Rightarrow v \in C$), ramifica sobre el vértice de **grado máximo**
  ($v \in C$ o $N(v) \subseteq C$) y reutiliza la misma poda.

### 3.4 V2: cobertura mínima
- `v2_incremental` — arranca en la cota de emparejamiento y prueba $k, k+1, \dots$ con la
  ramificación hasta el primer $k$ factible: ese es el óptimo. Evita los $k$ imposibles.
- `v2_fuerza_bruta` — recorre los $2^n$ subconjuntos y se queda con la cobertura válida de menor
  tamaño. Es el contraste exponencial del informe.

### 3.5 Entrada de instancias y metadatos
- `leer_grafo_stream` / `leer_grafo_archivo` — formato `n m` seguido de `m` líneas `u v`; ignoran
  líneas vacías y comentarios `#`; validan que la cantidad de aristas coincida con `m`; `-` lee de
  `stdin`.
- `obtener_info_sistema` / `formatear_cabecera_info` — capturan fecha, versión de Python, SO, CPU y
  RAM para encabezar todos los CSV y así dejar trazabilidad de la máquina de medición.

### 3.6 Medición de tiempos
- `medir` — micro-benchmark estilo `timeit.autorange`: desactiva el recolector de basura, repite la
  llamada hasta acumular ≥ 2 ms y devuelve el tiempo por llamada junto con el resultado.
- `estimar_tiempo_experimento` — calibra la máquina y estima la duración de un experimento antes de
  lanzarlo (por eso cada corrida imprime "~X s" en su cabecera).
- `_fmt_num` / `_fmt_tex_tiempo` — formateo de celdas para CSV y para LaTeX (incluye el caso timeout,
  que se escribe como `>límite s`).

### 3.7 Experimentos
- `experimento_v2` (+ `_guardar_salidas_exp_a`) — Experimento A: V2 incremental contra fuerza bruta
  $2^n$ para $n$ y $p$ variados; opcionalmente una medición extra de fuerza bruta en un $n$ mayor
  (`--bruta-extra`) para justificar la extrapolación del informe.
- `experimento_v1` (+ `_guardar_salidas_exp_b`) — Experimento B en dos partes: **B1** mide, para
  $n=18$ fijo y $k$ variable, la fracción de instancias con solución y separa tiempos con y sin
  solución; **B2** calcula $\tau$ y compara $k = \tau-1$, $\tau$ y $\tau+2$ variando $n$ y $p$.
- `experimento_c` — Experimento C (sección E): mide la ramificación base contra la mejorada en el
  régimen crítico $k=\tau-1$ (el caso más duro) y en $k=\tau$, y reporta el *speedup*.

### 3.8 Demo e interfaz de línea de comandos
- `ejecutar_demo` — corre V1 y V2 sobre la Figura 1 del enunciado.
- `construir_parser` — define los subcomandos `demo`, `v1`, `v2`, `exp-a`, `exp-b`, `exp-c`, `info`
  y sus opciones (`--grafo`, `--k`, `--metodo`, `--reps`, `--rapido`, `--timeout`, `--salida`,
  `--bruta-extra`).
- `main` — despacha cada subcomando, valida la entrada y fija el código de salida:
  `0` correcto, `1` tiempo agotado, `2` entrada inválida.

### 3.9 `test_vertex_cover.py`
Un oráculo independiente (`oraculo_es_cobertura`, `oraculo_tau_y_coberturas`,
`oraculo_completar_parcial`) y nueve pruebas: grafo vacío,
$K_n$, familias clásicas (estrella, camino, ciclo, $K_{a,b}$, emparejamiento perfecto), la Figura 1,
300 grafos aleatorios contra el oráculo, la cota $\nu \le \tau \le 2\nu$, casos borde de $k$
($0$, $n$, negativo, mayor que $n$, relleno hasta $k$ exacto), validación de archivos malformados y
la excepción de timeout.

### 3.10 `analisis_extra.py`
- `parte_nu` — recalcula los grafos del Experimento A con la misma fórmula de semillas, obtiene $\nu$
  por celda y **verifica que los grafos coincidan** con `exp_a_v2.csv` (si no coinciden, aborta).
- `parte_denso` — sonda en grafos densos ($n=25,30$; $p=0.5$) con $k=\tau-1$, comparando
  ramificación y fuerza bruta. Escribe `resultados/extra_nu.csv` y `resultados/extra_denso.csv`.

---

## 4. Requisitos

- **Python ≥ 3.9** (probado con 3.15.2). Solo biblioteca estándar: `argparse`, `csv`, `datetime`,
  `gc`, `itertools`, `math`, `os`, `platform`, `random`, `statistics`, `sys`, `time`, `unittest`,
  `pathlib`, `collections.abc`, `typing`.
- **Nada de `pip install`**: no hay dependencias externas ni entorno virtual que crear.
- **LaTeX (opcional)** solo para compilar `leeme.tex` y el informe: `pdflatex` + `babel` (español),
  `geometry`, `booktabs`, `listings`, `xcolor`, `hyperref`; `pgfplots` si el informe grafica los
  bloques generados.

---

## 5. Cómo ejecutar (todos los comandos se corrieron en esta máquina)

Máquina de medición: Python 3.15.2, Linux 7.2.15, AMD Ryzen 5 PRO 5650U (12 hilos lógicos),
14.45 GiB de RAM.

### 5.1 Demo y ayuda

```bash
python3 vertex_cover.py          # demo de la Figura 1 + ayuda
python3 vertex_cover.py demo     # solo la demo
python3 vertex_cover.py info     # fecha, Python, SO, CPU, RAM y fórmula de semillas
```

### 5.2 Resolver instancias (`v1`, `v2`)

```bash
python3 vertex_cover.py v1 --grafo ejemplos/figura1.txt --k 2
python3 vertex_cover.py v1 --grafo ejemplos/figura1.txt --k 2 --metodo bruta
python3 vertex_cover.py v1 --grafo ejemplos/figura1.txt --k 2 --metodo mejorada
python3 vertex_cover.py v2 --grafo ejemplos/figura1.txt
python3 vertex_cover.py v2 --grafo ejemplos/figura1.txt --metodo bruta
```

Formato de entrada (archivo o `-` para `stdin`): primera línea `n m`, luego `m` líneas `u v` con
vértices en `0..n-1`; se ignoran líneas vacías y las que empiezan con `#`.

### 5.3 Pruebas unitarias

```bash
python3 -m unittest -v
```

### 5.4 Experimentos (escriben en `resultados/`)

```bash
# Humo (3 repeticiones, ~1 min cada uno)
python3 vertex_cover.py exp-a --rapido
python3 vertex_cover.py exp-b --rapido
python3 vertex_cover.py exp-c --rapido

# Completos, los que alimentan el informe
python3 vertex_cover.py exp-a --reps 10 --bruta-extra 22 --salida resultados   # ~4 min
python3 vertex_cover.py exp-b --reps 10 --salida resultados                    # ~3 min
python3 vertex_cover.py exp-c --reps 10 --salida resultados                    # ~3 min

# Mediciones complementarias del informe (requiere el exp-a de 10 reps ya hecho)
python3 analisis_extra.py --salida resultados                                  # ~2 min
```

Cada corrida imprime su propia estimación de duración, una tabla por consola y deja CSV +
fragmentos LaTeX en el directorio de `--salida` (por defecto `resultados`). **Ojo:** `exp-c` escribe
solo CSV, y `--rapido` sobrescribe los CSV completos con 3 repeticiones (si se quiere conservar el
resultado de 10 reps, usar otro `--salida`).

### 5.5 Compilar documentos

```bash
pdflatex leeme.tex
pdflatex informe.tex     # ver nota en la sección 7
```

---

## 6. Verificación realizada

Todo lo siguiente se ejecutó en esta carpeta. Columna "salida" = código de salida del proceso.

| Comando | Salida | Resultado |
|---|---|---|
| `python3 vertex_cover.py` | 0 | demo imprimió `V1 (k=2): [4, 5]`, `V2 (ópt): [4, 5]` y la ayuda |
| `python3 vertex_cover.py demo` | 0 | aristas `[(0,4),(0,5),(1,5),(2,4),(2,5),(3,4),(4,5)]`, cobertura `[4, 5]` |
| `python3 vertex_cover.py info` | 0 | Python 3.15.2, Linux 7.2.15, Ryzen 5 PRO 5650U, 12 hilos, 14.45 GiB |
| `v1 --grafo ejemplos/figura1.txt --k 2` (3 métodos) | 0 | `[4, 5]`, `es_cobertura: True` |
| `v1 ... --k 1` | 0 | `No existe cobertura de tamaño 1` |
| `v2 --grafo ejemplos/figura1.txt` (2 métodos) | 0 | `[4, 5]`, `es_cobertura: True` |
| `v2 --grafo -` (mismo grafo por `stdin`) | 0 | `[4, 5]`, `es_cobertura: True` |
| `python3 -m unittest -v` | 0 | `Ran 9 tests in 0.454s — OK` |
| `exp-a --rapido` | 0 | 71 s; tablas de V2 completas |
| `exp-b --rapido` | 0 | 52 s; B1 y B2 completos |
| `exp-c --rapido` | 0 | 50 s; speedup 9192× en n=30, p=0.5, k=τ-1 |
| `exp-a --reps 10 --bruta-extra 22 --salida resultados` | 0 | 3 m 54 s; extra n=22: fb = 3.45125 s |
| `exp-b --reps 10 --salida resultados` | 0 | 2 m 51 s; n=30, p=0.5, k=τ-1: 14.18 s |
| `exp-c --reps 10 --salida resultados` | 0 | 2 m 42 s; 9192× de mejora en el caso crítico |
| `analisis_extra.py --salida resultados` | 0 | 1 m 49 s; `extra_nu.csv` (19 filas) y `extra_denso.csv` (5 filas) |

Comprobación de reproducibilidad: se regeneraron los cuatro CSV completos y las columnas de datos de
instancia ($n$, $p$, $|A|_{prom}$, $\tau_{prom}$, $k$) salieron **idénticas** a las versiones
anteriores; solo cambian las columnas de tiempo, como corresponde a una medición distinta. Los
archivos originales de `resultados/` se conservaron.

---

## 7. Notas, límites y cosas a revisar

1. **`informe.tex` no está en la carpeta.** `leeme.tex` documenta `pdflatex informe.tex`, pero el
   archivo no existe aquí. Los fragmentos de `resultados/*.tex` están pensados para ese informe
   (`\input{resultados/exp_a_v2.tex}`), así que o el informe está en otro lado o falta escribirlo.
2. **`pdflatex` no está instalado en esta máquina** (no aparece en el `PATH` ni `kpsewhich`), así que
   la compilación de LaTeX no se pudo verificar. Para intentarlo:
   `sudo pacman -S texlive-basic texlive-latexrecommended texlive-latexextra texlive-langspanish`
   (`pgfplots` viene en `texlive-latexextra`). No se ejecutó nada de esto.
3. **`analisis_extra.py` depende de `resultados/exp_a_v2.csv` con 10 repeticiones.** Si se corre
   antes `exp-a --rapido`, ese CSV queda con 3 reps y el script aborta con
   `Los grafos no coinciden con exp_a_v2.csv`. Es a propósito: así comprueba que mide los mismos
   grafos. Orden correcto: `exp-a --reps 10` y después `analisis_extra.py`.
4. **`exp-c` no genera fragmento `.tex`** (solo CSV), a diferencia de `exp-a` y `exp-b`.
5. **`--rapido` pisa los resultados completos** porque el directorio por defecto es `resultados`.
6. `__pycache__/` es basura de bytecode y además está versionada por error en el repositorio git.

---

## 8. Qué NO forma parte de la entrega

| Elemento | Por qué |
|---|---|
| `__pycache__/` | Bytecode específico de esta máquina/intérprete. Está trackeado en git por error. |
| `analisis_extra.py` + `extra_*.csv` | Opcionales: no son parte de los ítems A–E del enunciado, solo respaldan dos tablas citadas en el análisis. Se incluyen si el informe las menciona; si no, se pueden omitir. |
| `resultados/*.tex` | Solo si el informe los usa con `\input`; si no, sobran. |
| `context.md` | Documento de apoyo para quien lee el código; no es un requisito del enunciado. |

Entregable mínimo coherente: `vertex_cover.py`, `test_vertex_cover.py`, `ejemplos/figura1.txt`,
`leeme.tex`, `resultados/*.csv` y el informe final.
