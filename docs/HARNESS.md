# Harness de ingeniería de arena-talento

Estructura basada en [awesome-harness-engineering](https://github.com/walkinglabs/awesome-harness-engineering):
**contexto → restricciones → verificación independiente → evals del propio harness → ratchet**.

| Capa | Qué es aquí | Dónde |
|---|---|---|
| Contexto (instrucciones) | Reglas duras y mapa de documentos | `CLAUDE.md`, `DESIGN_SYSTEM.md` §6, `.specify/memory/constitution.md` |
| Procedimiento | Receta única de un CRUD completo | `.claude/skills/arena-crud-screen/SKILL.md` |
| Restricciones ejecutables | Contrato de reglas (regex / must_contain) | `harness/standards/ui_contract.json` |
| Sensor inmediato | Audita el archivo recién editado (PostToolUse) | `.claude/hooks/post_edit_audit.py` |
| Compuerta de cierre | Stop hook: harness + CSS + migraciones + paridad | `.claude/hooks/stop_checks.py` |
| Compuerta de merge | Sin CI (retirado); auditor + evals corren local y en el Stop hook | `scripts/harness_audit.py` |
| Ratchet | Violaciones históricas congeladas; solo pueden BAJAR | `harness/baseline.json` |
| Evals del harness | Fixtures buenos/malos: ¿el auditor atrapa lo que debe? | `harness/evals/` |
| Evaluador independiente | Agente que NO escribe código: audita y mide en navegador | `.claude/agents/harness-evaluator.md` |
| Implementadores | `frontend-web-engineer`, `django-backend-engineer` | `.claude/agents/` |

## Flujo obligatorio de un cambio
1. Implementa (frontend/backend) siguiendo la skill `arena-crud-screen`.
2. Cada edición de plantilla/vista se audita sola (PostToolUse); una regresión se devuelve al agente en ese turno.
3. Antes de dar por hecho: invoca `harness-evaluator` (audit + evals + pruebas acotadas + medición a 1280/768 px).
4. Stop hook bloquea el cierre si hay regresión. Ya no hay CI: la verificación es local.

## Reglas del ratchet
- `strict: true` = cero tolerancia en todo el repo (ancho completo, «(opcional)», drawer ≠ 1/3, falta botón «+ Nuevo»).
- El resto compara contra `harness/baseline.json`: más violaciones que la base en un archivo = falla. Al corregir deuda,
  baja la base con `python scripts/harness_audit.py --update-baseline` (solo si el total BAJA; nunca para esconder algo nuevo).
- **Toda corrección repetida del dueño se convierte en regla**: añade la regla al contrato + un fixture malo en
  `harness/evals/fixtures/bad/` + una línea en `cases.jsonl`. `run_evals.py` falla si alguien la debilita.

## Comandos
```
python scripts/harness_audit.py            # auditoría completa vs. base
python scripts/harness_audit.py --paths templates/x/y.html
python harness/evals/run_evals.py          # meta-evaluación del auditor
```

## Skills y plugins de GitHub evaluados (no instalados; instalar solo con visto bueno)
| Recurso | Para qué | Licencia | Nota |
|---|---|---|---|
| `pbakaus/impeccable` | `critique`/`audit` de diseño, 62 reglas deterministas anti-«slop», accesibilidad y responsive | Apache-2.0 | Candidato n.º 1 para el auditor visual |
| `nextlevelbuilder/ui-ux-pro-max-skill` | Inteligencia de diseño UI/UX | MIT | **Ya instalado** (lo usa `frontend-auditor`) |
| `anthropics/claude-plugins-official`: `frontend-design`, `code-review`, `pr-review-toolkit`, `hookify`, `security-guidance`, `claude-md-management`, `skill-creator` | Revisión, hooks por reglas, higiene de CLAUDE.md | Apache-2.0 | Oficiales de Anthropic |
| `obra/superpowers` | Metodología TDD / verificación antes de declarar hecho | MIT | Solapa con speckit; usar solo la parte de verificación |
| `wshobson/agents`, `VoltAgent/awesome-claude-code-subagents` | Catálogo de subagentes (django, accesibilidad, QA) | MIT | Plantillas, no dependencias |
| `github/spec-kit` | Spec-driven development | MIT | **Ya en uso** (speckit-*) |
| `addyosmani/web-quality-skills` | Lighthouse / Core Web Vitals | MIT | Útil al medir rendimiento |
| `dequelabs/axe-core` + `microsoft/playwright-mcp` | Accesibilidad automatizada y pruebas de navegador | MPL-2.0 / Apache-2.0 | Requieren Node (el proyecto no lo tiene) |
