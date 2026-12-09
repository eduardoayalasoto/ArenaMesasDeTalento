# Feature Specification: Impacto Arena por semestre — catálogo de reuniones y matriz de ponderación

**Feature Branch**: `013-impacto-arena-esquema-reuniones`
**Created**: 2026-12-08
**Status**: Draft
**Input**: Pedido del dueño del producto (Talento) tras revisar el reporte histórico de Carmen (Talento) del semestre anterior: el Impacto Arena se calculaba promediando la asistencia a tres reuniones (Junta Semanal, Be Arena Online, Junta de Ciencia de Datos) con reglas de faltas distintas y a mano en Excel. Se quiere que cada semestre pueda componerse de forma distinta según las reuniones que hubo y el área de cada persona, sin tocar código.

## Contexto y decisiones del dueño (2026-12-08)

| # | Decisión |
|---|---|
| D1 | Toda reunión recibe el **mismo tratamiento**: una carga de **asistencia** y una de **justificaciones**, cada una con su prompt. Se pueden crear tantas reuniones como se necesiten; hoy son tres. |
| D2 | Cada reunión tiene su **propia configuración** en un catálogo: recurrente (días y horario) o evento puntual (una o varias fechas), permanencia mínima para contar asistencia, umbral de falta, bandas de calificación por faltas, chats y responsable de la carga (el responsable es informativo; el permiso para cargar sigue siendo el de Talento). |
| D3 | **Matriz de ponderación de Impacto Arena** por semestre: filas = áreas, columnas = reuniones, celda = porcentaje. Cada fila debe sumar 100 % exactos. 0 % significa que esa reunión no aplica a esa área: la asistencia se registra igual (el historial no se pierde) pero no pesa en la calificación y la matriz de asistencia la muestra como «No aplica». |
| D4 | Una reunión sin sesiones en el semestre queda en 0 %. Si a una persona le falta información de una reunión que sí pesa, esa reunión se excluye para ella y los pesos restantes se reparten a 100 %. |
| D5 | Hay un **listado maestro** de personas con su calificación calculada, el **ajuste manual** de Talento (con motivo) y la calificación publicada hacia Evaluaciones. |
| D6 | La **fecha de ingreso** de cada persona y su **fecha de baja** acotan cuándo se le espera: antes del ingreso y después de la baja no genera faltas. |
| D7 | Las bandas de calificación son **por reunión** (iguales por defecto: 0 faltas = 4, 1 = 3, 2 = 2, 3 o más = 1). |
| D8 | Be Arena de este semestre queda en 0 % hasta que Talento cargue su asistencia; el Excel recibido es del semestre pasado y solo sirve de referencia. |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Catálogo de reuniones y eventos (Priority: P1)

Talento da de alta, edita y desactiva las reuniones que cuentan para Impacto Arena y fija para cada una cómo se mide la asistencia.

**Why this priority**: Es la base de todo lo demás; sin catálogo no hay a qué cargarle asistencia ni qué ponderar.

**Independent Test**: Con las tres reuniones actuales ya en el catálogo, Talento crea una cuarta (evento puntual), cambia su permanencia mínima y la desactiva; el resto del sistema no se ve afectado.

**Acceptance Scenarios**:

1. **Given** el catálogo con Junta Semanal, Be Arena Online y Junta de Ciencia de Datos, **When** Talento abre «Reuniones y eventos», **Then** ve las tres con su tipo (recurrente o evento), horario o fecha, permanencia mínima, responsable de la carga y estado.
2. **Given** una reunión recurrente, **When** Talento cambia días u horario, **Then** las sesiones ya cargadas se reclasifican con el nuevo horario y se avisa cuántas cambiaron.
3. **Given** una reunión con asistencia cargada, **When** Talento intenta quitarla, **Then** el sistema solo permite desactivarla y conserva su historial.
4. **Given** una persona sin permiso de Talento, **When** intenta abrir el catálogo, **Then** se le niega el acceso.

---

### User Story 2 - Cargar asistencia y justificaciones por reunión (Priority: P1)

La persona responsable elige la reunión, obtiene los prompts de esa reunión (asistencia y justificaciones), los corre en el chat correcto y sube los archivos; el sistema los asigna a esa reunión.

**Why this priority**: Sin datos por reunión no hay calificación; y asignar mal un archivo a otra reunión corrompería el cálculo.

**Independent Test**: Se sube el archivo de asistencia de la Junta de Ciencia de Datos eligiendo esa reunión; las sesiones quedan en esa reunión y no en la Junta Semanal.

**Acceptance Scenarios**:

1. **Given** la pantalla de carga, **When** no se ha elegido reunión, **Then** no se puede subir ningún archivo.
2. **Given** una reunión elegida, **When** Talento copia el prompt de asistencia, **Then** el prompt incluye el nombre y la clave de la reunión y la indicación de ejecutarlo solo en el chat de esa reunión.
3. **Given** un archivo cuyo encabezado declara otra reunión, **When** se sube, **Then** el sistema lo rechaza con un mensaje que nombra ambas reuniones y no guarda nada.
4. **Given** un archivo antiguo sin la clave de reunión, **When** se sube eligiendo reunión, **Then** se acepta con un aviso y se asigna a la elegida.
5. **Given** el archivo de asistencia de un evento de Teams (Be Arena Online), con la misma estructura que el de la Junta Semanal y solo el encabezado de la reunión distinto, **When** se sube, **Then** se procesa con el mismo flujo, se asigna a esa reunión y no se duplica si se sube dos veces.
6. **Given** el mismo archivo subido otra vez o periodos traslapados, **When** se procesa, **Then** cada asistencia y cada aviso cuenta una sola vez.

---

### User Story 3 - Matriz de ponderación por área y reunión (Priority: P1)

Talento define, para cada semestre, cuánto pesa cada reunión en cada área.

**Why this priority**: Es lo que hace flexible el Impacto Arena entre semestres y áreas; es el núcleo del pedido.

**Independent Test**: En un semestre, Analítica = 50 % Junta Semanal + 50 % Junta de Ciencia de Datos y Consultoría = 100 % Junta Semanal; el sistema acepta ambas filas y rechaza una que sume 90 %.

**Acceptance Scenarios**:

1. **Given** un semestre abierto, **When** Talento abre «Esquema de Impacto Arena», **Then** ve las áreas en filas (Analítica, Consultoría, Dirección, Corporativo, Desarrollo y las que existan) y las reuniones en columnas con un porcentaje en cada intersección.
2. **Given** una fila que no suma 100 %, **When** Talento intenta guardar, **Then** la pantalla muestra la suma y el error en esa fila y no permite guardar; tampoco se acepta si la validación se salta desde el navegador.
3. **Given** una reunión con 0 % en un área, **When** se consulta la matriz de asistencia, **Then** las personas de esa área ven esa reunión como «No aplica»: no cuenta faltas y no pesa en su calificación.
4. **Given** una reunión sin sesiones en el semestre, **When** Talento abre el esquema, **Then** esa reunión se propone en 0 % y la pantalla avisa si se le asigna ponderación.
5. **Given** un área nueva en el organigrama, **When** Talento abre el esquema, **Then** aparece como fila nueva en 0 % y no se puede guardar hasta que sume 100 %.
6. **Given** un periodo cerrado, **When** se abre su esquema, **Then** es de solo lectura y conserva las ponderaciones con las que se calculó; la matriz no se edita aunque se tenga el permiso de corrección.
7. **Given** un semestre nuevo, **When** Talento lo crea, **Then** puede copiar el esquema del semestre anterior y ajustarlo.

---

### User Story 4 - Calificaciones, ajuste manual y publicación (Priority: P2)

Talento revisa a todas las personas con su calificación por reunión y final, ajusta lo que queda fuera del algoritmo y publica las calificaciones a Evaluaciones.

**Why this priority**: Cierra el ciclo: sin esto el cálculo no llega al pilar de Impacto Arena ni se pueden corregir casos fuera del algoritmo.

**Independent Test**: Una persona con calificación calculada de 3.5 recibe un ajuste de −0.5 con motivo; al publicar, Evaluaciones muestra 3.0 y la bitácora registra quién, cuándo y por qué.

**Acceptance Scenarios**:

1. **Given** un semestre con asistencia cargada, **When** Talento abre «Calificaciones de Impacto Arena», **Then** ve por persona: área, calificación por reunión, calculada, ajuste, publicada y estado, filtrable por área y por estado.
2. **Given** una persona con calificación calculada, **When** Talento aplica un ajuste (suma/resta o valor fijo) con motivo, **Then** la calificación final cambia, respeta el tope configurado y queda en bitácora.
3. **Given** un ajuste sin motivo, **When** se intenta guardar, **Then** se rechaza.
4. **Given** calificaciones calculadas, **When** Talento pide publicar, **Then** ve una vista previa de calculada contra publicada y confirma; al confirmar se escribe en Evaluaciones sin duplicar si se repite.
5. **Given** una persona con baja o sin datos de ninguna reunión que pese, **When** se calcula, **Then** queda marcada «Revisar» y no se publica hasta que Talento la revise.
6. **Given** una persona sin permiso de Talento, **When** intenta ajustar o publicar, **Then** se le niega.

---

### User Story 5 - Matriz de asistencia por reunión y fecha de ingreso (Priority: P2)

La matriz de asistencia se consulta por reunión, y no espera a nadie antes de su ingreso ni después de su baja.

**Why this priority**: Hoy la matriz asume una sola reunión; sin selector no se pueden revisar las demás.

**Independent Test**: Se elige la Junta de Ciencia de Datos en la matriz y las personas de áreas con 0 % aparecen como «No aplica»; una persona que ingresó a mitad de semestre no tiene «Falta» en sesiones anteriores a su ingreso.

**Acceptance Scenarios**:

1. **Given** la matriz de asistencia, **When** Talento cambia la reunión, **Then** se muestran las sesiones y las personas esperadas de esa reunión, con «No aplica» para las áreas con 0 %.
2. **Given** una persona con fecha de ingreso posterior a una sesión, **When** se calcula, **Then** esa sesión no le cuenta como falta ni como esperada.
3. **Given** una persona sin fecha de ingreso, **When** se calcula, **Then** se le espera siempre, como hasta ahora.

---

### User Story 6 - Migración sin pérdida (Priority: P1)

Lo que ya está en producción (serie «Junta Semanal», sesiones, avisos, ajustes y calificaciones publicadas) sigue igual tras el cambio.

**Why this priority**: Hay datos reales de un semestre en curso; romperlos no es opción.

**Independent Test**: Antes y después de migrar, cada persona conserva su calificación **publicada** y los mismos ajustes manuales por celda; en el periodo abierto el sistema calcula con el método nuevo y Talento ve la diferencia en la vista previa antes de publicar.

**Acceptance Scenarios**:

1. **Given** la serie actual, **When** se migra, **Then** pasa a ser la reunión «Junta Semanal» sin perder sesiones, asistencias, avisos ni ajustes.
2. **Given** periodos anteriores sin esquema, **When** se migra, **Then** reciben un esquema con una sola reunión al 100 % para todas las áreas y sus calificaciones publicadas no cambian; los periodos cerrados quedan congelados.

---

### Edge Cases

- Una persona de un área con 100 % en una reunión que no tuvo sesiones en el semestre: la reunión se excluye y la persona queda «Sin datos» para revisar.
- Una persona que cambia de área a mitad de semestre: se usa su área vigente al calcular y se advierte en el listado.
- Un archivo con sesiones de dos reuniones, o con fechas fuera del semestre: se rechaza o avisa sin guardar parcialmente.
- Dos reuniones el mismo día y hora: las sesiones no se mezclan; cada archivo se asigna a la reunión elegida.
- Se cambia el esquema o la configuración de una reunión con datos ya cargados: se pide confirmación mostrando cuántas calificaciones cambiarían y se recalcula solo en periodos abiertos.
- Un ajuste que dejaría la calificación fuera de 1 a 4, o cuyo acumulado supere el tope: se rechaza con un mensaje que indica el máximo permitido.
- Una persona de baja con ajuste manual previo: el ajuste se conserva y la persona sigue marcada «Revisar».
- El Time Off de Odoo aplica a cualquier reunión cuyo día caiga en la vacación aprobada.

## Requirements *(mandatory)*

### Functional Requirements

**Catálogo de reuniones**
- **FR-001**: El sistema MUST mantener un catálogo de reuniones, cada una recurrente (días y horario) o evento puntual (fecha), con nombre y clave únicos.
- **FR-002**: Cada reunión MUST tener configurable: horario o fecha, porcentaje de permanencia para contar como asistencia, umbral de falta, bandas de calificación por número de faltas, chat de asistencia, chat de justificaciones y responsable de la carga.
- **FR-003**: El sistema MUST permitir crear, editar y desactivar reuniones, y MUST impedir quitar una con historial.
- **FR-004**: Las tres reuniones actuales (Junta Semanal, Be Arena Online, Junta de Ciencia de Datos) MUST existir en el catálogo desde el inicio, con la configuración vigente para la Junta Semanal.

**Carga por reunión**
- **FR-005**: La carga de archivos MUST exigir elegir una reunión antes de subir.
- **FR-006**: El sistema MUST generar, por reunión, el prompt de asistencia y el de justificaciones, con el nombre y la clave de la reunión y la indicación del chat donde ejecutarlo.
- **FR-007**: El sistema MUST rechazar, sin guardar nada, un archivo cuya reunión declarada no coincide con la elegida, y aceptar con aviso los archivos sin clave de reunión.
- **FR-008**: El sistema MUST procesar la asistencia de un evento de Teams (como Be Arena Online) con el mismo formato de archivo que la Junta Semanal, distinguiéndose solo por el encabezado de la reunión.
- **FR-009**: El sistema MUST registrar cada asistencia y cada aviso una sola vez aunque se suba el mismo archivo o periodos traslapados.
- **FR-010**: El tratamiento de asistencia, justificaciones, Time Off de Odoo y ajustes por celda MUST ser el mismo para todas las reuniones.

**Esquema de ponderación**
- **FR-011**: El sistema MUST tener un esquema por semestre con una matriz áreas × reuniones de porcentajes.
- **FR-012**: Cada fila (área) MUST sumar 100 %; la pantalla MUST mostrar la suma en vivo y el sistema MUST rechazar en el servidor lo que no cierre.
- **FR-013**: Un porcentaje de 0 % MUST significar que la reunión no aplica al área: no genera faltas esperadas ni pesa.
- **FR-014**: Cada área existente MUST aparecer como fila; un área nueva MUST aparecer en 0 % y bloquear el guardado hasta cerrar en 100 %.
- **FR-015**: El esquema de un periodo cerrado MUST ser de solo lectura y conservar las ponderaciones aplicadas; ni el permiso de corrección permite editarlo.
- **FR-016**: El sistema MUST poder copiar el esquema de un semestre al siguiente.
- **FR-017**: Cambiar el esquema o la configuración de una reunión con datos cargados MUST pedir confirmación indicando cuántas calificaciones cambian y recalcular solo periodos abiertos.

**Cálculo**
- **FR-018**: La calificación de una persona en una reunión MUST ser un valor de 1 a 4 obtenido del número de faltas injustificadas según las bandas de esa reunión, usando las reglas de celda vigentes (permanencia, umbrales, parciales, justificaciones, Time Off).
- **FR-019**: La calificación calculada de una persona MUST ser el promedio de sus calificaciones por reunión ponderado por la fila de su área, considerando solo las reuniones con ponderación mayor a 0 y datos para ella, repartiendo las ponderaciones restantes a 100 %.
- **FR-020**: Si ninguna reunión con ponderación tiene datos para una persona, MUST quedar «Sin datos» y marcada para revisión.
- **FR-021**: El sistema MUST NOT esperar a una persona antes de su fecha de ingreso ni después de su fecha de baja; sin fecha de ingreso se espera siempre. La fecha de ingreso se captura en la ficha del usuario (campo «Fecha de ingreso»). La fecha de ingreso se captura en la ficha del usuario (campo «Fecha de ingreso»).
- **FR-022**: Una persona con baja MUST calcularse hasta su fecha de baja y quedar marcada «Revisar», sin publicarse automáticamente. «Revisar» se resuelve cuando Talento marca a la persona como revisada (queda autor y fecha); mientras tanto solo se publica con confirmación explícita por persona. «Revisar» se resuelve cuando Talento marca a la persona como revisada (queda autor y fecha); mientras tanto solo se publica con confirmación explícita por persona.

**Listado, ajuste y publicación**
- **FR-023**: El sistema MUST ofrecer un listado de personas con área, calificación por reunión, calculada, ajuste, publicada y estado, filtrable por área y estado, con desglose por persona.
- **FR-024**: Talento MUST poder ajustar la calificación de una persona sumando o restando, o fijando un valor, con motivo obligatorio. El ajuste **acumulado** respecto a la calculada MUST respetar un tope configurable por esquema (±1 por defecto) y el resultado MUST quedar entre 1 y 4; si no, se rechaza. Una persona sin calificación calculada solo admite un valor fijo con motivo y queda en «Revisar». En un periodo cerrado el ajuste exige el permiso de corrección y un motivo.
- **FR-025**: Cada ajuste y cada publicación MUST quedar en bitácora con quién, cuándo, valor anterior, valor nuevo y motivo.
- **FR-026**: La publicación MUST ser masiva por periodo, con vista previa de calculada contra publicada, idempotente y resiliente por persona (si una falla, las demás se publican y se reporta cuál falló), y escribir en la calificación de Impacto Arena de Evaluaciones sin cambiar la ponderación de pilares existente. En un periodo cerrado exige el permiso de corrección y un motivo. Mientras exista esta publicación, la captura manual de Evaluaciones es de solo lectura para las personas publicadas por aquí, y la sugerencia «Usar» de la spec 012 se retira (una sola vía de escritura).
- **FR-027**: Solo el perfil Talento MUST poder gestionar el catálogo, el esquema, ajustar y publicar; los permisos MUST pasar por la matriz de perfiles vigente.

**Interfaz y ayuda**
- **FR-028**: El sistema MUST ofrecer las pantallas: Esquema de Impacto Arena, Reuniones y eventos, Cargar asistencia (con selector de reunión), Matriz de asistencia (con selector de reunión) y Calificaciones de Impacto Arena; en el menú se llama «Esquema de Impacto Arena» para no chocar con «Escenarios».
- **FR-029**: La ayuda contextual MUST explicar el flujo por reunión, el ajuste manual y la diferencia entre calculada, ajuste y publicada.

**Migración**
- **FR-030**: La serie actual MUST convertirse en la reunión «Junta Semanal» sin perder sesiones, asistencias, avisos, ajustes ni calificaciones publicadas; Be Arena Online y la Junta de Ciencia de Datos se crean sin sesiones (la segunda inactiva hasta que Talento le fije horario).
- **FR-031**: Los periodos anteriores MUST recibir un esquema de una reunión al 100 % para todas las áreas, de modo que su calificación publicada no cambie; la calculada del periodo abierto se genera con un comando posterior al despliegue que primero simula (`--dry-run`) y nunca publica.

**Control de cálculo y casos límite**
- **FR-032**: El sistema MUST recalcular las calificaciones del periodo abierto al terminar una carga, al guardar el esquema, al editar una reunión, al cambiar un ajuste de celda y al reaplicar vacaciones; el recálculo de un periodo con ~90 personas y hasta 6 reuniones MUST completarse en menos de 30 segundos.
- **FR-033**: Una persona sin posición o sin área MUST quedar en «Revisar: sin área»; una persona cuyo área cambió en el semestre MUST calcularse con su área vigente y quedar marcada «cambio de área».
- **FR-034**: Cada periodo MUST tener esquema: al abrir o planear el siguiente periodo se clona el del anterior; si por alguna razón no existe, el cálculo marca a todas las personas «Revisar: sin esquema» y NO borra resultados.
- **FR-035**: El sistema MUST impedir desactivar una reunión con ponderación mayor a 0 en un esquema vigente, indicando las áreas a reajustar.
- **FR-036**: Al cambiar el horario o las fechas de una reunión con sesiones cargadas, el sistema MUST pedir confirmación con el número de sesiones y calificaciones afectadas, reclasificar las sesiones y avisar cuántas cambiaron.
- **FR-037**: Un periodo cerrado MUST quedar congelado: ninguna carga tardía, ajuste de celda o reaplicación de vacaciones modifica sus calificaciones; corregirlo exige el permiso de corrección con motivo y dejarlo registrado.
- **FR-038**: Una reunión con una sola sesión (evento) MUST usar por defecto bandas «0 faltas = 4, 1 falta = 1», editables; una reunión con todas sus sesiones justificadas o sin sesiones válidas MUST quedar «Sin datos» y no calificar como 0 faltas.
- **FR-039**: Los avisos idénticos en dos reuniones distintas el mismo día MUST registrarse en cada reunión sin deduplicarse entre ellas.
- **FR-040**: Los porcentajes de la matriz MUST ser decimales con dos posiciones; la pantalla MUST mostrar el residuo cuando una fila no cierra (p. ej. «faltan 0.01») y permitir repartirlo explícitamente.

### Key Entities

- **Reunión**: reunión recurrente o evento puntual que cuenta para Impacto Arena; guarda su configuración de asistencia, sus bandas de calificación, sus chats y su responsable.
- **Esquema de Impacto Arena**: la composición de un semestre; relaciona un periodo con la matriz de ponderaciones y su estado (borrador, vigente, congelado al cerrar el periodo).
- **Ponderación**: porcentaje que una reunión pesa en un área dentro de un esquema; cada área suma 100 %.
- **Calificación por reunión**: valor 1 a 4 de una persona en una reunión y semestre, con el número de faltas, las sesiones consideradas y su explicación.
- **Calificación de Impacto Arena**: resultado de una persona en un semestre: calculada, ajuste, final, publicada y estado de revisión.
- **Ajuste manual**: cambio de Talento sobre la calculada, con motivo, autor y fecha.
- **Persona**: ya existe; aporta área, fecha de ingreso y fecha de baja.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Armar el esquema de un semestre nuevo (copiar, ajustar y guardar) requiere como máximo 6 pasos de pantalla y ninguna intervención técnica (validación manual).
- **SC-002**: Agregar una reunión nueva y dejarla lista para cargar requiere un solo formulario y como máximo 3 pasos (validación manual).
- **SC-003**: El 100 % de los esquemas guardados suman exactamente 100 % por área.
- **SC-004**: Ningún archivo subido a la reunión equivocada se guarda: 100 % de los archivos con reunión distinta a la elegida se rechazan.
- **SC-005**: Subir dos veces el mismo archivo no cambia ninguna calificación (0 duplicados).
- **SC-006**: Tras la migración, el 100 % de las personas conserva su calificación publicada y sus ajustes por celda; la diferencia del periodo abierto solo se ve en la vista previa y no se publica sin confirmación.
- **SC-007**: Con los datos del semestre actual, el listado muestra a todas las personas con su calificación en una sola pantalla y permite filtrar «Con ajuste» y «Revisar» en un solo paso.
- **SC-009**: El recálculo de un periodo con ~90 personas y hasta 6 reuniones termina en menos de 30 segundos y el listado carga en menos de 2 segundos.
- **SC-008**: Ninguna persona recibe faltas de una reunión que no le aplica a su área ni de fechas anteriores a su ingreso.

## Assumptions

- Se conserva la escala de calificación de 1 a 4 y la ponderación de pilares de Evaluaciones tal como están.
- Las áreas del esquema son los departamentos del organigrama (hoy: Analítica, Consultoría, Dirección, Corporativo y Desarrollo).
- Las reglas de celda (permanencia, umbrales, parciales, avisos, Time Off) siguen siendo las de Configuración y valen para todas las reuniones; cada reunión puede sobrescribir permanencia y umbral de falta.
- El archivo de asistencia de Be Arena Online tiene exactamente la misma estructura que el de la Junta Semanal (también es una junta de Teams); solo cambia el encabezado de la reunión, que el prompt de esa reunión deja claro. Se podrá probar con archivos de ejemplo inventados.
- Las personas sin fecha de ingreso se esperan siempre; Talento captura la fecha a mano cuando la tenga.
- Be Arena Online de este semestre queda en 0 % hasta que Talento cargue su asistencia.
- «No aplica» y «sin datos» no son faltas.
- El valor por defecto del tope del ajuste manual es ±1 punto sobre la calculada (acumulado) y es configurable por esquema.
- Un parcial cuenta como media falta (regla de Configuración); las faltas fraccionarias caen en la primera banda cuyo máximo las incluye (0.5 faltas = banda de «1 falta»).
- Un evento puede tener una o varias fechas; las reconexiones de la misma persona se fusionan.
- La reunión «Junta de Ciencia de Datos» se crea inactiva hasta que Talento le configure su horario.
- «Área» en la matriz es el departamento del organigrama; la persona se evalúa con su área vigente, no con la histórica.
- En la interfaz se dice «ponderación», nunca «peso».

## Fuera de alcance

- Factores de Gestión y Currículas / integración con cursos de Arena Learn (solo dejar el modelo extensible).
- Dar de alta usuarios nuevos o corregir sus datos más allá de la fecha de ingreso.
- Notificar a las personas cuando se publica su calificación.
