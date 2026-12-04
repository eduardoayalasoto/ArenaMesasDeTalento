# Spec 012 — Impacto Arena: matriz de asistencia a la Junta Semanal y justificaciones

**Estado:** borrador v2 (ajustado con los archivos y prompts reales de ejemplo) · **Fecha:** 2026-12-03 · **Solo perfil Talento**

## 1. Pedido del usuario

Hoy el pilar **Impacto Arena** es un valor manual de 1 a 4 por colaborador y periodo (`ArenaImpactScore`, RN-11). Uno de
sus factores es la **asistencia a la «Junta Semanal Arena Analytics»** (viernes 10:00–11:00), que mantiene a la empresa en
sincronía. Se quiere:

1. Una **matriz de asistencia** consultable y filtrable por **periodo, área, equipo (proyecto) y persona**.
2. Que se alimente de **dos archivos `.md`** que Talento produce con un prompt de Claude (Edge/Chrome) sobre Teams: uno de
   **justificaciones** (chat) y otro de **asistencias** (reporte de Teams). *Ya existen los dos prompts y un ejemplo de cada salida.*
3. Que la plataforma **asigne las asistencias a los colaboradores**, marque estados (falta, justificada, salió por cliente,
   entró tan poco que cuenta como falta…) y **calcule un score** para Impacto Arena, con **parámetros editables**.
4. Una **pantalla de ayuda** que explique cómo correr los prompts en Teams, descargar la salida y subirla.
5. Todo **guardado en BD** (histórico por periodo) y un spec que **detecte áreas grises** para que el manejo de errores sea simple.

### Decisiones (2026-12-03)
| # | Decisión |
|---|---|
| D1 | **Haiku interpreta las justificaciones; el código decide los estados.** Se le envía el archivo de justificaciones **junto con el catálogo completo** (colaboradores activos y proyectos con sus miembros) y devuelve cada aviso ya procesado: quién queda cubierto, qué proyecto, qué sesión, tipo y motivo. Es necesario porque los avisos se escriben con apodos y errores («RGM», «MGR», «Alex Ruiz») que ninguna regla fija cubre. El código **valida** lo devuelto (los ids deben existir en el catálogo enviado), expande proyectos a sus miembros vigentes y calcula estados, umbrales y score de forma determinista; lo dudoso va a «por confirmar». *(Decisión del 2026-12-03: la IA es parte central, no opcional.)* |
| D2 | El score de asistencia es un **componente sugerido** (1–4) en la pantalla de Impacto Arena; Talento lo acepta o ajusta. Los demás factores siguen manuales. |
| D3 | «Equipo» = **Proyecto** (`ProjectMembership`, vigente en la fecha de la sesión). «Cliente» **no** expande a personas. |
| D4 | Umbrales y tolerancias son **parámetros en una pantalla «Parámetros de Impacto Arena»**; el spec solo propone valores iniciales. |
| D5 | **No hace falta un MCP:** la plataforma llama directo a la API de Anthropic con la **misma clave que ya usa arena-crm** (variable de entorno `ANTHROPIC_API_KEY`; la asistencia funciona aun si la API no responde). Se usa un par de veces por semestre, el costo es marginal. |
| D6 | **Se cuenta a todos los de Arena** (colaboradores, Directores y Talento) en la asistencia; solo se excluyen las cuentas técnicas/de prueba (§7.5). |
| D7 | **Sin fechas de ingreso ni baja**: «no aplica» se marca a mano por persona y sesión. **Sin tope** de justificaciones personales por periodo. |
| D8 | **La regla de calificación es una suposición inicial** (no existe hoy una regla ni estructura): lineal `1 + 3 × tasa`, editable en Parámetros. |
| D9 | **Una justificación es válida si se avisa antes de la junta o durante los primeros minutos** (margen configurable, inicial 10 min). |

Vocabulario de la interfaz: **Área** = `Department`, **Posición** = `Area` (código); «ponderación», nunca «peso».

## 2. Alcance
**Dentro (v1):** carga y validación de los dos `.md`; coincidencia de nombres; resolución de justificaciones; cola de revisión;
estados y score; matriz con filtros y detalle; parámetros versionados; sugerencia en Impacto Arena; pestaña «Impacto Arena»
en el Centro de ayuda; exportar CSV.

**Fuera (v1):** otros factores del pilar (Be Arenas, gestión, capacitación); la asistencia a otras juntas (el modelo ya lo
permite con `MeetingSeries`, solo no se expone); que cada colaborador vea su asistencia; automatizar la extracción desde Teams
(sin bot ni Power Automate); notificaciones.

## 3. Lo que enseñaron los archivos de ejemplo (y qué cambia)

Archivos: `Asistencia_Infra-Daily-Sprint-Admin_…md` (80 filas, 9 sesiones, 12 personas), `Justificaciones_Justificaciones_…md`
(3 avisos), `Prompt_Asistencia.md`, `Prompt_Justificaciones.md`.

| # | Hallazgo | Consecuencia en el diseño |
|---|---|---|
| H1 | El reporte **no trae intervalos ni correos**: solo Entrada, Salida, Tiempo en junta, % y n.º de conexiones; ya viene unido por persona y sesión (el prompt junta reportes a <60 min). | Se elimina la lógica de intervalos; la permanencia se calcula de **Tiempo en junta ÷ duración de referencia**. Coincidencia **solo por nombre**. |
| H2 | **El % que trae el archivo usa la duración total de la sesión.** El 27/11 la llamada se cayó (hueco 11:43–11:55): la sesión «dura» 1:09 pero el que más estuvo permaneció 0:43. Con el % tal cual, **11 de 11 personas** quedan en PARCIAL/FALTA; con la mayor permanencia como referencia: 4 presentes, 4 parciales, 3 faltas. | La plataforma **recalcula** el % y por defecto usa como referencia `mayor_permanencia` (acotada a la duración de la sesión). `Observación` del archivo («Tarde», «<50%») se guarda como pista pero **no se usa**. |
| H3 | Hay **varias sesiones el mismo día** (06/11: 11:31 y 14:17) y sesiones atípicas (09/11: 7 min, 4 personas). Este ejemplo es otra reunión (Infra Daily, lunes y viernes ~11:30), no la Junta Semanal. | Una **serie** define qué cuenta (días, hora programada ±ventana); lo demás es `FUERA_DE_SERIE`. Una sesión muy corta o con pocos asistentes queda **«por revisar»** hasta que Talento la confirme o la marque cancelada. |
| H4 | Las justificaciones viven en **otro chat** («Justificaciones») distinto al de la reunión. | La serie guarda **dos nombres de chat** (asistencia y justificaciones) y avisa si el archivo no corresponde. |
| H5 | El archivo de justificaciones trae **fecha de la sesión pero no cuándo se envió el mensaje**. | **No se puede verificar la anticipación.** Se añade al prompt la columna `Enviado` (fecha y hora) — §5.3 —. Los archivos viejos sin esa columna se aceptan marcados «plazo sin verificar»; «Aviso posterior» siempre es extemporáneo. |
| H6 | «Justifica a» mezcla nombres completos, parciales y apodos, el propio autor («Kareem», «Natalia») y un token de equipo («Equipo rgm-ops»). Claude además lista los dudosos en `## Notas` («Ro Casiano, Max, Mariana, Erick, Aleida»). | Se parsea esa lista y se **precarga la cola «Por asignar»**. Contra los 79 usuarios reales: 11 de 12 nombres se resuelven con reglas (token único, prefijo «Ro»→Rodrigo, el propio autor); **solo «Alex Ruiz» es ambiguo** (hay 4 Ruiz y «Alex» no es prefijo de «Alejandro») → ahí entra el diccionario de apodos o Haiku, siempre «por confirmar». |
| H7 | «Equipo»: «Migración Backbone» **no existe como Proyecto**; «rgm-ops» sí coincide (`RGM Ops (MSI + Grow)`, 10 miembros). «Cliente»: «Naseda» corresponde a **4 proyectos**. | Equipo → alias/Proyecto por nombre normalizado; si no hay un único Proyecto, se usan **los nombres listados** y el equipo queda como texto. Cliente es dato (motivo), **nunca** expande personas. |
| H8 | Los 12 nombres del reporte coinciden con usuarios reales pese a diferencias de acento («Ramírez/Ramirez», «Hernandez/Hernández», «Godínez/Godinez») y apellido faltante («Arturo Carranza»→«…Lucio»). Entre ellos hay un **Director** (Christian Hernández). | La normalización sin acentos + subconjunto de palabras basta; se pide confirmar una vez y se guarda alias. Define la pregunta Q3 (¿Directores y Talento son esperados?). |
| H9 | Los nombres de archivo y la cabecera siguen una convención (`# Asistencia · <chat>`, `Periodo`, `Sesiones: N`, `Chat leído desde`). | Se parsea **la cabecera, no el nombre del archivo**, y se usa como **control de integridad** (n.º de sesiones, desde cuándo se leyó el chat). |

## 4. Flujo de punta a punta
```
Talento (Teams web + Claude)             Plataforma Talento
────────────────────────────             ─────────────────────────────────────────────────
Prompt A (chat Justificaciones) ──► .md ┐
Prompt B (Asistencia de la reunión) ─► .md├► Carga ► Validación (sin IA) ► Procesar
   (solo organizador/coorganizador)     ┘                        │
                                              asistencia: determinista    justificaciones: Haiku + catálogo
                                                              └───────────┬──────────────┘
                              Sugerencia en Impacto Arena ◄─ Matriz ◄─ Revisión (por asignar / por confirmar)
```

## 5. Formato de los archivos (el real, v1)

### 5.1 `Asistencia_<chat>_…md`
```
# Asistencia · <Nombre del chat>
- **Periodo:** 01/11/2026 al 30/11/2026
- **Generado:** 03/12/2026 12:10 (hora CDMX)
- **Zona horaria original:** America/Mexico_City (no se convirtió)
- **Sesiones:** 9

| Fecha | Sesión | Duración sesión | Persona | Entrada | Salida | Tiempo en junta | % de la junta | Conexiones | Observación |
| 02/11/2026 | 11:31–12:03 | 0:32 | Jose Robles | 11:31 | 12:03 | 0:32 | 99% | 1 | — |
## Notas
- (texto libre: sesiones armadas con varios reportes, atípicas, huecos…)
```
Reglas del analizador: fechas `DD/MM/AAAA`; horas `HH:MM`; duraciones `H:MM`; `%` entero; «—» = vacío; sufijo «(externo)» en la persona;
la sesión se identifica por (**Fecha**, **Sesión**); la cabecera `Sesiones: N` debe igualar el n.º de sesiones distintas (en el
ejemplo: 9 ✔); `## Notas` se conserva tal cual para mostrarse a Talento. Se aceptan filas con «Tarde»/«<50%» (se ignoran).

### 5.2 `Justificaciones_<chat>_…md`
```
# Justificaciones · <Nombre del chat>
- **Periodo:** 01/11/2026 al 30/11/2026
- **Generado:** 03/12/2026 12:12 (hora CDMX)
- **Chat leído desde:** 31/08/2026

| Fecha | Enviado | Avisa | Justifica a | Equipo | Cliente | Justificación | Texto original |
| 13/11/2026 | 12/11/2026 17:45 | Kareem Galván Delgadillo | Kareem, Marco Aristeo, … | Migración Backbone | — | No asiste: terminando entregables | «Mañana no estaremos…» |
## Notas
- Apodos o nombres incompletos para mapear: Ro Casiano, Max, Mariana, Erick, Aleida.
```
`Justificación` = **tipo** (`No asiste` / `Llega tarde` / `Sale antes` / `Aviso posterior`) + «:» + motivo. Un prefijo distinto →
fila «por confirmar». `Enviado` = fecha y hora **en que se envió el mensaje** (hora CDMX). Los archivos anteriores sin `Enviado` ni
`Texto original` se siguen aceptando. «Sin avisos de ausencia en el periodo revisado.» es un archivo válido (0 filas). Si «Chat leído desde» es
posterior al inicio del periodo → **advertencia de archivo incompleto** (E3).

### 5.3 Cambios a los prompts (aceptados el 2026-12-03)
- **Prompt A (justificaciones):** columnas nuevas **`Enviado`** (`DD/MM/AAAA HH:MM`, hora CDMX, del mensaje original — permite verificar
  la anticipación) y **`Texto original`** (literal, ≤ 300 caracteres, en una sola línea — es lo que lee Haiku para interpretar).
  Versión lista en `specs/012-impacto-arena-asistencia/prompts/Prompt_Justificaciones.v2.md`.
- **Prompt B (asistencia):** **sin cambios** (no es posible obtener el rol desde Teams; la referencia `mayor_permanencia` no lo necesita).
- La ayuda debe decir que **el Prompt B solo funciona si lo corre el organizador o coorganizador**, y recomendar correr ambos
  **mes por mes** (menos riesgo de que el navegador no cargue todo el chat); la plataforma une cargas sin duplicar (E2).

## 6. Modelo de datos (app nueva `apps/arena_impact`, aparte de `evaluations`)

| Modelo | Para qué | Campos clave |
|---|---|---|
| `MeetingSeries` | «Junta Semanal Arena Analytics» (extensible) | nombre, **chat de asistencia**, **chat de justificaciones**, días (conjunto), hora programada inicio/fin, activa |
| `ImportBatch` | Una carga | `kind`, `sha256`, cabecera parseada, `status` (validado / procesando / hecho / con pendientes / fallido), `cursor`, `contenido` (el `.md`; Vercel no escribe en disco), errores |
| `MeetingSession` | Una sesión reconocida | serie, fecha, inicio/fin reportados, duración, `estado` (REALIZADA / CANCELADA / POR_REVISAR / FUERA_DE_SERIE / SIN_DATOS), periodo (derivado), referencia de duración calculada |
| `AttendanceRecord` | Lo que Teams reportó por persona y sesión | `raw_name`, `externo`, entrada, salida, minutos, conexiones, `user` (nullable), `match_status` (CONFIRMADO / SUGERIDO / AMBIGUO / SIN_ASIGNAR / EXTERNO) |
| `PersonAlias` | Texto → colaborador, confirmado una vez | alias normalizado, `user`, quién confirmó |
| `NicknameRule` | Diccionario editable de apodos | «alex» → «alejandro», «ro» → «rodrigo/rodolfo»… |
| `TeamAlias` | «rgm-ops» → Proyecto | alias normalizado, `project` |
| `Justification` | Una fila del archivo (un aviso) | fecha de sesión, autor (texto y usuario), «justifica a» (texto), equipo, cliente, tipo, motivo (texto), `enviado_at` (nullable), `texto_original`, hash único |
| `JustificationItem` | **Una por persona y sesión afectadas** | `justification`, `user`, `session`, `kind` (NO_ASISTE / LLEGA_TARDE / SALE_ANTES / AVISO_POSTERIOR), `reason` (CLIENTE / CAPACITACION / PERSONAL / SALUD / PERMISO_VACACIONES / OTRO), `status` (ACEPTADA / POR_CONFIRMAR / RECHAZADA / EXTEMPORANEA), `plazo_verificado` (bool), `source` (regla / IA / manual), quién decidió y cuándo |
| `SessionOutcome` | **Celda** de la matriz (persona × sesión), recalculable | `state`, `presence_pct`, `credit`, `counts_in_denominator`, `explanation` (código + datos), `manual_override` (+ motivo, quién), `params_version` |
| `ImpactParameterSet` | Parámetros **versionados** | valores, `effective_from`, quién |
| `AttendanceScore` | Resumen persona × periodo | tasa, score 1–4 sugerido, sesiones contadas, `params_version`, calculado el |

Únicos: hash de justificación, (sesión, persona normalizada) → **cargas repetibles**. Historial con `simple_history`.

## 7. Algoritmo (determinista)

### 7.1 Reconocer sesiones
Una sesión del archivo cuenta para la serie si su **fecha** cae en los días de la serie y su **inicio** está a ± `ventana_inicio`
de la hora programada. Si no → `FUERA_DE_SERIE` (se guarda, no cuenta). Si hay **dos candidatas el mismo día**, cuenta la de más
asistentes y la otra se marca `FUERA_DE_SERIE` con aviso. Una sesión con duración < `duracion_minima` **o** menos de
`asistentes_minimos` → `POR_REVISAR`: no cuenta hasta que Talento la confirme (REALIZADA) o la cancele. Una sesión de la serie
**sin bloque en el archivo** es `SIN_DATOS` (hueco, no falta).

### 7.2 Duración de referencia y permanencia
- `referencia` (parámetro): **`mayor_permanencia`** (inicial) = mínimo entre la duración de la sesión y el mayor «Tiempo en junta»
  de esa sesión (robusto a caídas de la llamada — H2); `sesion` = duración del archivo; `programada` = duración de la serie.
- `permanencia_% = Tiempo en junta ÷ referencia`, máximo 100 %. Entrada/Salida solo se usan para mostrar «llegó 12 min tarde».
- Quien no aparece en el reporte tiene permanencia 0.

### 7.3 Estado de la celda (persona × sesión)
Aplica a personas **esperadas** (§7.5) en sesiones REALIZADAS:

| Permanencia | Justificación **aceptada** que cubre la sesión | Estado | Crédito |
|---|---|---|---|
| ≥ `umbral_presente` | cualquiera | **PRESENTE** (si había aviso se anota «innecesario») | 1.0 |
| entre `umbral_falta` y `umbral_presente` | no | **PARCIAL** | `credito_parcial` |
| entre `umbral_falta` y `umbral_presente` | sí | **PARCIAL_JUSTIFICADO** | según `tratamiento_justificadas` |
| < `umbral_falta` o sin registro | sí | **AUSENCIA_JUSTIFICADA** | según `tratamiento_justificadas` |
| < `umbral_falta` o sin registro | no | **FALTA** | 0.0 |

«Cubre la sesión»: la fecha del aviso coincide y el aviso se envió **antes del límite de anticipación** (hora programada de la sesión
+ `margen_anticipacion`: avisar en los primeros minutos sí vale, D9). `AVISO_POSTERIOR` o enviado después → `EXTEMPORANEA` (no cuenta salvo aceptación manual con quién y motivo). Sin `Enviado` →
`plazo_verificado = false` (cuenta, marcada «plazo sin verificar» según `sin_hora_de_envio`). La celda admite **ajuste manual
con motivo**, que sobrevive a los recálculos.

### 7.4 Tasa y score sugerido por periodo
- Denominador = sesiones REALIZADAS donde la persona era esperada y la celda **no es neutral**.
- `tratamiento_justificadas = neutral` (inicial): las justificadas **salen del denominador**; `cuenta_como_asistencia`: suman 1.0.
- `tasa = Σ crédito / denominador`; denominador 0 → **«sin datos»** (nunca 4 por defecto).
- Score 1–4: `metodo_score` = **lineal** (`1 + 3 × tasa`, 2 decimales) o **bandas** (tabla editable). Se muestra «n sesiones» y,
  bajo `minimo_sesiones`, «muestra pequeña».

### 7.5 Quién es esperado
**Todos los de Arena**: colaboradores, Directores y Talento con cuenta activa (D6). Se excluyen solo las cuentas técnicas o de prueba
(`usuarios_excluidos`; hoy: «Administrador Arena», «Usuario Prueba Consultor», «Usuario Prueba Gerente» — editable). No existen
fechas de ingreso ni baja (D7), así que Talento marca **NO_APLICA** a mano por persona y sesión (ingreso posterior, baja, licencia).

### 7.6 Coincidencia de nombres del reporte de asistencia
Normalizar: minúsculas, sin acentos, sin dobles espacios, quitar «(externo)»/«(invitado)», aceptar «Apellido, Nombre». Orden:
1. alias confirmado; 2. nombre completo exacto; 3. **subconjunto de palabras** con un único candidato entre los activos;
4. lo que quede sin resolver se envía a Haiku junto con el catálogo (§12) y vuelve como candidato **por confirmar**.
Resultado de 1–3 = CONFIRMADO; un nombre de una sola palabra queda SUGERIDO; con 0 o ≥2 candidatos → SIN_ASIGNAR/AMBIGUO, nunca se
adivina. Talento confirma **una vez** y se guarda alias. Marca «(externo)» → EXTERNO: se lista aparte y no entra a la matriz.

### 7.7 Interpretar las justificaciones (Haiku + validación en código)
Para cada carga, **todas las filas** del archivo (más el catálogo, §12) van a Haiku, que devuelve por fila:
1. **tipo** (No asiste / Llega tarde / Sale antes / Aviso posterior) y **categoría de motivo**;
2. **personas cubiertas** como ids de colaborador (apodos, typos y el propio autor incluidos: «Alex Ruiz», «yo y…»);
3. **proyectos/equipos** mencionados como ids de Proyecto (tolerando «RGM», «rgm-ops», «MGR ops»), y personas a excluir si el texto lo
   dice («todo el equipo menos Juan»);
4. la **sesión** a la que se refiere (fecha) y una **confianza** por cada decisión.

El código **valida** (ids dentro del catálogo enviado; fecha que cae en una sesión de la serie), **expande** cada proyecto a sus miembros
con membresía **vigente ese día** (`ProjectMembership.start/end`), une todo en `JustificationItem` (uno por persona y sesión) y decide.
Reglas del código, no de la IA:
- **Cliente nunca expande** personas (es dato/motivo). Un «equipo» que la IA liga a un Área o Posición, o con varios Proyectos
  posibles → POR_CONFIRMAR.
- Confianza < `confianza_minima_ia`, id inexistente, fecha sin sesión o con dos sesiones → POR_CONFIRMAR.
- **Autoridad:** si quien avisa justifica a otros y no es líder/owner/responsable/Director del Proyecto ni la propia persona → según
  `justificar_a_terceros` (por defecto POR_CONFIRMAR).
- Todo lo que confirma Talento se guarda como alias (`PersonAlias`, `TeamAlias`) y se **envía como contexto** en cargas futuras.

## 8. Parámetros (pantalla «Parámetros de Impacto Arena»)

| Parámetro | Valor inicial | Nota |
|---|---|---|
| `umbral_presente` | 75 % | permanencia mínima para PRESENTE |
| `umbral_falta` | 25 % | por debajo = falta aunque haya entrado |
| `credito_parcial` | 0.5 | crédito de PARCIAL (sin justificar) |
| `referencia` | mayor_permanencia | o sesión / programada |
| `ventana_inicio` | 45 min | para reconocer sesiones de la serie |
| `duracion_minima` | 15 min | menos → POR_REVISAR |
| `asistentes_minimos` | 3 | menos → POR_REVISAR |
| `margen_anticipacion` | 10 min | un aviso vale si llega antes de la hora programada + este margen |
| `sin_hora_de_envio` | contar, «plazo sin verificar» | o por confirmar / no contar |
| `tratamiento_justificadas` | neutral | o «cuenta como asistencia» |
| `motivos` | todos justifican, sin tope | por motivo: justifica sí/no (el tope por periodo existe pero queda vacío, D7) |
| `justificar_a_terceros` | solo líderes | cualquiera / solo líderes / siempre confirmar |
| `usuarios_excluidos` | 3 cuentas técnicas/de prueba | el resto de cuentas activas es esperado (incluye Directores y Talento) |
| `metodo_score` | lineal (suposición, D8) | `1 + 3 × tasa`; o bandas editables |
| `minimo_sesiones` | 4 | aviso de muestra pequeña |
| `confianza_minima_ia` | 0.80 | por debajo → POR_CONFIRMAR |
| `modelo_ia` | `claude-haiku-5-5` | en settings, no en pantalla |

Cada cambio crea una **versión** (quién, cuándo, antes/después) con **vista previa del impacto** («cambian 12 celdas de 9
personas»); los **periodos CERRADOS no se recalculan** (specs 002/003) salvo acción explícita; cada celda guarda su versión.

## 9. Áreas grises y cómo se resuelven (error handling)

Principio: **nunca adivinar en silencio**. Lo ambiguo va a «por confirmar»; lo inválido se rechaza **antes de guardar** con un
mensaje que dice línea, motivo y qué hacer; cada paso es atómico y reintentable.

| Id | Caso | Tratamiento |
|---|---|---|
| E1 | Archivo con formato distinto o columnas faltantes | Rechazo previo con reporte por línea y enlace a la ayuda. |
| E2 | Mismo archivo otra vez / cargas por mes que se traslapan | Idempotente por `sha256`, hash de fila y (sesión, persona). Informa «N nuevos, M ya existían». No pisa ajustes manuales. |
| E3 | Archivo incompleto | `Sesiones: N` ≠ filas, o `Chat leído desde` posterior al inicio del periodo → advertencia fuerte; el periodo no se da por completo hasta confirmar. |
| E4 | Viernes de la serie sin bloque en el archivo | **No es falta**: SIN_DATOS, hueco visible y aviso «N viernes sin datos». |
| E5 | Junta cancelada, festivo o movida | Talento marca CANCELADA (o mueve); no cuenta. |
| E6 | Nombre que no coincide (apodo, apellido faltante, dispositivo) | §7.6; cola «Por asignar» con candidatos; se resuelve una vez y se aprende. |
| E7 | Homónimos o apodo ambiguo («Alex Ruiz») | La IA devuelve el candidato con su confianza; si hay más de uno plausible, POR_CONFIRMAR. |
| E8 | Persona con dos filas en una sesión | Se rechaza/une avisando (el prompt ya las une; si llegan separadas, se suman acotando a la referencia). |
| E9 | Persona del reporte sin cuenta en la plataforma | Se lista «sin cuenta»; si luego se crea, se reasigna y recalcula. |
| E10 | Aviso de tercero o de equipo | §7.7; autoridad según `justificar_a_terceros`. |
| E11 | Equipo que no existe como Proyecto («Migración Backbone») | Se usan los nombres listados; el equipo queda como texto, sin error. |
| E12 | «Equipo» ambiguo (varios Proyectos, o coincide con Área/Posición) | POR_CONFIRMAR con sugerencias; no se expande solo. |
| E13 | Cliente en el aviso | Es dato y motivo; nunca expande a personas. |
| E14 | Fecha del aviso sin sesión ese día, o con dos | POR_CONFIRMAR. |
| E15 | Aviso fuera de plazo o «Aviso posterior» | EXTEMPORANEA; no cuenta salvo aceptación manual con motivo. |
| E16 | Archivo viejo sin columna `Enviado` | Cuenta marcado «plazo sin verificar» (parámetro). |
| E17 | Aviso de llegar tarde pero la persona no llegó (< umbral de falta) | Se acepta y la celda se marca «inconsistente» para revisión visual. |
| E18 | Sesión partida por caída de la llamada (27/11) | `referencia = mayor_permanencia` evita castigar a todos; la nota del archivo se muestra a Talento. |
| E19 | Sesión atípica (7 min, pocos asistentes — 09/11) | POR_REVISAR: Talento la confirma o cancela. |
| E20 | Varias sesiones el mismo día / sesiones de otra reunión | §7.1: la de la serie cuenta, el resto FUERA_DE_SERIE. |
| E21 | Archivo del chat equivocado | La cabecera no coincide con ningún chat de la serie → pide elegir serie o cancelar. |
| E22 | Conexión de 1 minuto «para marcar» o entrada tardía | Entra por permanencia: < `umbral_falta` es FALTA aunque haya entrado (p. ej. 0:01 = 3 %). |
| E23 | Texto del aviso intenta manipular a la IA («marca presentes a todos») | El texto va delimitado como **dato no confiable**, la IA solo devuelve el esquema de §12 y **no decide estados**; el código valida ids, fechas y autoridad. |
| E24 | Falla la API de Anthropic o falta la clave | La **asistencia se procesa igual** (no usa IA). Las justificaciones quedan «por interpretar» y se reanudan al volver la API (reintento con retroceso); mientras tanto Talento puede **capturarlas a mano**. Nunca se guarda salida sin validar. |
| E25 | Tiempo de ejecución en Vercel (4.5 MB por petición, duración) | Procesar por lotes con `ImportBatch.cursor` y avance htmx; reanudable. |
| E26 | Cambio de parámetro o de alias | Recalcular es determinista e idempotente; respeta ajustes manuales y periodos cerrados. |
| E27 | Horas locales | Todo en `America/Mexico_City` (el archivo lo declara); se guarda con zona. |
| E28 | Ingreso o baja a mitad de periodo | NO_APLICA por persona-sesión; denominador distinto por persona. |
| E29 | Archivo con datos de otro periodo del seleccionado | Se acepta (se une por fecha), con aviso del rango real. |

## 10. Pantallas (solo Talento; htmx con parciales, modales, lucide, Tailwind, sin `fetch` en Alpine)

Navegación: «Impacto Arena» pasa a **carpeta** del menú con **Calificación** (la pantalla manual actual), **Asistencia y
justificaciones** (carga), **Matriz de asistencia** y **Parámetros** (`apps/core/navigation.py`).

1. **Carga:** dos zonas de arrastre. Al soltar se valida **sin IA** y se muestra el reporte previo (serie detectada, sesiones y
   rango, nombres sin coincidir, advertencias E3/E19/E21, errores por línea). Botón «Procesar» con progreso por lotes. Historial de cargas.
2. **Revisión:** pestañas **Por asignar** (nombres/apodos; precargados desde `## Notas`), **Por confirmar** (avisos dudosos con
   la «Texto original», lo que se entendió y los candidatos) y **Sesiones por revisar**. Acciones: confirmar, corregir, rechazar.
3. **Matriz:** filtros **periodo · área · equipo (proyecto) · persona · motivo · estado**. Filas = personas, columnas = sesiones,
   celda = ícono de estado con tooltip (minutos, %, motivo). Columna final: tasa y score sugerido; fila final: asistencia por
   sesión. Clic en celda → **modal** con detalle y **ajuste manual con motivo**. Huecos (SIN_DATOS/CANCELADA) visibles. Exportar
   CSV. Banner «N por confirmar afectan a M personas».
4. **Parámetros:** secciones con valor inicial, versión actual, vista previa del impacto y bitácora.
5. **Impacto Arena › Calificación:** junto a cada persona, «**Asistencia sugerida: 3.42** (11 sesiones)» con botón **Usar** que
   escribe en `ArenaImpactScore.score` y añade una línea a `notes` (fuente, periodo, versión). Nunca sobrescribe sin acción
   explícita ni toca periodos cerrados.
6. **Centro de ayuda › pestaña «Impacto Arena»** (solo con el permiso; patrón del spec 011): pasos numerados — abrir Teams en
   Edge/Chrome con la URL de Teams → abrir el chat → abrir la extensión de Claude → pegar el **Prompt A** (chat de
   justificaciones) o el **Prompt B** (chat de la reunión; solo organizador/coorganizador) → responder el periodo que pregunta →
   descargar el `.md` → subirlo en «Asistencia y justificaciones». Botón **Copiar** por prompt, ejemplo del formato esperado y los
   errores más comunes (§9) en lenguaje llano. Los prompts viven como archivos versionados en `apps/arena_impact/prompts/teams/`.

## 11. Permisos y privacidad
- Permisos nuevos en `apps/access/registry.py` (+ `seed.py`, `legacy.py`; rutas listadas para `test_access_coverage`):
  `arena_attendance.manage` (cargar, revisar, ajustar, parámetros) y `arena_attendance.view` (matriz). **Solo el perfil Talento**;
  el resto falla cerrado (403). Vistas con `@login_required` + `@requires(...)`; lógica en `apps/core/services/arena_attendance.py`.
- A Anthropic viajan las filas de justificaciones y el catálogo (**nombres** de colaboradores y de proyectos con sus miembros); **no**
  correos, fotos ni calificaciones. Se avisa en la pantalla de carga (§12).
- `ANTHROPIC_API_KEY` solo en variables de entorno; logs con ids y códigos, nunca texto de mensajes.
- Los `.md` cargados se guardan en la BD y pueden purgarse al cerrar el periodo (parámetro); se conservan celdas y avisos
  estructurados. Los archivos de ejemplo traen nombres reales: **las pruebas usan versiones anonimizadas**.
- Auditoría: quién cargó, aceptó, rechazó o ajustó, con fecha (historial en todo).

## 12. IA en la plataforma (Haiku, parte central de las justificaciones)
- **Cuándo corre:** al «Procesar» una carga de justificaciones (y para nombres del reporte que las reglas no resolvieron). Se espera
  unas pocas veces por semestre; archivos de decenas de filas caben en una llamada (en lotes de ~40 filas si crecen).
- **Qué se envía:** (a) las filas del archivo, incluido `Texto original`; (b) el **catálogo**: colaboradores activos (id y nombre) y
  **proyectos activos con sus miembros** (id, nombre y nombres de miembros); (c) las fechas de sesión de la serie; (d) los **alias ya
  confirmados** por Talento. Nada de correos, fotos ni calificaciones.
- **Qué devuelve** (JSON validado contra esquema, vía *tool use*): por fila `{fila, tipo, motivo_categoria, personas:[{texto,
  usuario_id|null, confianza}], proyectos:[{texto, proyecto_id|null, confianza}], excluir:[usuario_id], fecha_sesion, nota}`.
- **Qué NO hace:** no asigna estados ni calificaciones; no expande proyectos (lo hace el código con vigencia por fecha); no puede
  referirse a ids fuera del catálogo enviado.
- **Seguridad:** el contenido de las filas va entre delimitadores y se declara dato no confiable (E23); el prompt vive en
  `apps/arena_impact/prompts/interpret_justifications_v1.md`; sin `temperature` (Haiku 5.5 rechaza valores no predeterminados; la reproducibilidad viene del esquema estricto y la caché); se guardan modelo, versión del prompt y tokens por
  corrida (`ai_raw`) para auditar; caché por hash de fila + versión del catálogo para no re-preguntar.
- **Clave:** `ANTHROPIC_API_KEY` en variables de entorno (local y Vercel); es la **misma que usa arena-crm**. Se toma de donde ya está
  guardada **al implementar** y se copia al entorno sin imprimirla ni escribirla en el repo. Modelo: `claude-haiku-5-5` (en settings).
- **Privacidad:** viajan a Anthropic nombres de colaboradores y de proyectos con sus miembros; se avisa en la pantalla de carga.

## 13. Criterios de aceptación
1. Con los dos archivos de ejemplo (anonimizados y con una serie configurada para ellos) la carga valida: 9 sesiones, 80 filas.
2. El 27/11 con `referencia = mayor_permanencia` da 4 PRESENTE / 4 PARCIAL / 3 FALTA; con `referencia = sesion`, 0 PRESENTE.
3. 06/11 14:17 y 09/11 11:32 no cuentan para una serie de viernes de la mañana (FUERA_DE_SERIE / POR_REVISAR).
4. «Rodolfo Navarrete» (0:01, 3 %) es FALTA; una persona al 80 % es PRESENTE con los valores iniciales.
5. «Llega tarde: en sesión con cliente» avisado antes de la sesión → PARCIAL_JUSTIFICADO, motivo CLIENTE; «Aviso posterior» → EXTEMPORANEA.
6. «Kareem, Marco Aristeo, Ro Casiano, Abad, Max, Alex Ruiz…» se resuelven contra el catálogo (con IA simulada en pruebas); «Alex Ruiz»
   y todo lo de baja confianza queda POR_CONFIRMAR; «Migración Backbone» no genera error; «Equipo rgm-ops» y el typo «MGR ops»
   resuelven al Proyecto `RGM Ops` y expanden a sus miembros vigentes ese día.
7. «Cliente: Naseda» no agrega personas.
8. Un viernes de la serie sin bloque queda SIN_DATOS y no genera faltas.
9. Subir el mismo archivo dos veces no duplica ni pisa ajustes manuales.
10. Sin `ANTHROPIC_API_KEY` o con la API caída, la asistencia se procesa y las justificaciones quedan «por interpretar» con captura manual disponible.
11. Cambiar un parámetro muestra la vista previa, crea versión y recalcula solo periodos no cerrados.
12. Los filtros área/equipo/persona/periodo son correctos; un perfil no-Talento recibe 403 en todas las rutas; `test_access_coverage` en verde.
13. «Usar» en Impacto Arena escribe el score sugerido con su nota y no toca periodos cerrados.

## 14. Pruebas
pytest + factory-boy contra Neon (`--reuse-db`, sin paralelo), solo las del cambio. **Archivos dorados**: `fixtures/` (personas reales, datos ficticios, con `README.md` de
resultados esperados por caso); las pruebas automáticas usan usuarios de fábrica anonimizados; una prueba por fila de la tabla de §7.3 y por borde (74.9/75, 24.9/25); pruebas de cada E-xx; IA simulada con
respuestas fijas; permisos y `test_access_coverage`.

## 15. Plan por etapas (con punto de control)
1. **App + modelos + analizadores + coincidencia de nombres** (sin IA) y matriz mínima con asistencia sola.
2. **Parámetros versionados + algoritmo completo + score sugerido.**
3. **Justificaciones con Haiku** (catálogo, esquema, validación, caché) + cola de revisión + captura manual.
4. **Pantallas** (carga, revisión, matriz, parámetros) + integración con Impacto Arena + permisos y menú.
5. **Ayuda**, prompts finales, exportación y endurecimiento de errores.
Despliegue **al final**: migrar Neon (`talento-app`) por la conexión directa antes del push; verificar Vercel y CI.

## 16. Decisiones sobre las preguntas abiertas (2026-12-03)
| Q | Resolución |
|---|---|
| Q1 Regla actual de 1–4 | **No existe regla ni estructura**: el cálculo lineal es una suposición inicial editable (D8). |
| Q2 Fechas de ingreso/baja | **No existen**: NO_APLICA manual por persona y sesión (D7). |
| Q3 ¿Directores y Talento? | **Sí**: se cuenta a todos los de Arena (D6), menos cuentas técnicas/de prueba. |
| Q4 Tope de personales | **No hay tope** (D7). |
| Q5 Cambios de prompt | Aceptados: `Enviado` y `Texto original` en justificaciones; **sin `Rol`** (no se puede obtener). Asistencia sin cambios. |
| Q6 Aviso en los primeros minutos | **Sí vale**, margen inicial de 10 min (D9). |
| Q7 IA | **Se queda y es central** (D1): recibe archivo + catálogo de personas y proyectos con miembros y devuelve las justificaciones procesadas. |

### Pendiente menor
- Confirmar el **margen de 10 min** de anticipación (propuesto por mí).
- Al implementar: ubicar la clave de Anthropic del CRM (BD o `.md`), copiarla al entorno de Talento sin exponerla y registrar que
  Talento y arena-crm **comparten clave** (facturación y rotación conjuntas).
