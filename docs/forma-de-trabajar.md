# Forma de trabajar

Kompai tiene un objetivo doble: construir un asistente útil y **aprender** a construir aplicaciones con IA.
Por eso no basta con que el código funcione: hay que entenderlo.

## El ciclo de cada hito

```
 1. DISEÑO          2. APROBACIÓN       3. CONSTRUCCIÓN       4. VERIFICACIÓN       5. CIERRE
┌────────────┐     ┌────────────┐     ┌────────────────┐    ┌────────────────┐    ┌────────────────┐
│ Problema   │     │ Preguntas  │     │ Tests primero  │    │ Tests verdes   │    │ Actualizar doc │
│ Conceptos  │ ──► │ Dudas      │ ──► │ (TDD)          │ ─► │ Prueba real    │ ─► │ del hito       │
│ Flujo      │     │ "OK" tuyo  │     │ Código mínimo  │    │ (no inventada) │    │ Fichas nuevas  │
│ Decisiones │     │            │     │                │    │                │    │ Commit         │
└────────────┘     └────────────┘     └────────────────┘    └────────────────┘    └────────────────┘
```

### Reglas

1. **No se escribe código ni se instalan dependencias sin un diseño aprobado.**
   El diseño vive en `docs/hitos/NN-nombre.md` con el estado *"pendiente de aprobación"*.
2. **Cada concepto nuevo tiene su ficha** en `docs/conceptos/`, con este formato:
   qué es → por qué lo necesitamos → cómo funciona → dónde está en Kompai → errores típicos.
3. **Tests primero (TDD):** se escribe el test, se comprueba que falla y después se implementa.
4. **Nada se da por bueno sin probarlo de verdad.** Si algo no se ha podido probar, se dice.
5. **Pasos pequeños.** Si un paso es grande, se para y se explica antes de seguir.
6. **Cada hito termina con su documento actualizado:** qué pasó realmente, qué problemas salieron y cómo se resolvieron.

## Cómo comprobar que lo has entendido

Cada documento de hito termina con unas **preguntas de comprobación**.
Si no sabes responder alguna, es señal de que hay que repasar ese punto antes de avanzar.
