# Hito 18: Horas extra y otros trabajos

**Objetivo:** guardar las horas extra y los otros trabajos de cada empleada con **fecha, edificio o motivo e importe** (y las horas, en las horas extra), que sumen al total del mes y salgan en su tabla del cuadrante PDF. Antes, los otros trabajos eran notas con importe sin fecha y las horas extra no se guardaban.

Diseño: [../superpowers/specs/2026-12-13-horas-extra-y-otros-trabajos-design.md](../superpowers/specs/2026-12-13-horas-extra-y-otros-trabajos-design.md) · Plan: [../superpowers/plans/2026-12-13-horas-extra.md](../superpowers/plans/2026-12-13-horas-extra.md)

## Cómo funciona

```
"Lucía hizo 2,5 horas extra el 12 en Martín Belda 32, 30 euros"
  → add_extra_work{month, items: [{employee, day, kind: "overtime", description, hours: 2.5, amount: 30}]}
  → tabla extra_work (todos o ninguno) → monthly_totals suma "extras" al total
  → cuadrante_pdf: 02 OTROS TRABAJOS (fecha, descripción, importe; luego los ajustes sin fecha)
                   03 HORAS EXTRA   (fecha, motivo / limpieza, horas, importe)
```

## Decisiones

| Decisión | Por qué |
|---|---|
| **Una tabla con `kind` (`other` / `overtime`)** (usuaria, enfoque A) | Misma forma; un solo código de guardar, consultar y borrar |
| **El importe lo dice la usuaria; las horas no calculan nada** (usuaria) | Así lo apunta ella en el folio |
| **Edificio o motivo en texto libre** | «Martín Belda 32» o «cristales del portal»: no exige un edificio dado de alta |
| **Columna MOTIVO / LIMPIEZA en horas extra** (usuaria) | La empleada ve por qué cobró esa hora extra |
| La base impide horas en un otro trabajo y una hora extra sin horas | Defensa aunque el modelo se equivoque |
| Las notas con importe (ajustes, pueden ser negativos) siguen igual | Plus o descuento del mes, sin fecha |
| Si no cabe, 2 páginas | Antes que recortar |
| `scripts/upgrade_template.py` para plantillas guardadas | Una cuenta con el diseño retocado conserva sus cambios y gana la tabla nueva (versión nueva, se puede deshacer) |

## Prueba real (2026-12-13)

`ask_ai --cuadrantes` (OpenAI real, base de desarrollo): «Ha entrado una empleada nueva, Prueba Extra… 2,5 horas extra el 12… 30 euros; y el 20… cristales del portal, 45 euros. ¿Cuánto cobra?» → `add_employee` → `add_extra_work` → `get_month` → «75 € en total» (4 vueltas). PDF de 1 página con las dos tablas rellenas. Datos de prueba borrados.
