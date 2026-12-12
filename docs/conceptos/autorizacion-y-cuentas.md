# Autorización y cuentas

**Autenticación** = saber *quién* es. **Autorización** = decidir *qué puede hacer*.

En Kompai la autenticación la hace WhatsApp: el número que escribe viene firmado por Meta (ver [firma HMAC](firma-hmac.md)), así que podemos fiarnos de él. Lo que faltaba era la **autorización**: hasta el Hito 11 cualquiera que escribiera al número recibía respuesta (y gastaba tokens de OpenAI).

## Lista de permitidos (allowlist)

Kompai tiene una lista cerrada: solo los números de alguna cuenta. Todo lo demás se ignora. Es más segura que una lista de bloqueados: lo que no está previsto, no entra.

## Cuenta ≠ número

Una **cuenta** es una persona; un **número** es un móvil. Una persona puede tener varios móviles. Por eso los datos se guardan con el nombre de la cuenta (`madre`) y no con el número: así cada móvil ve las mismas tareas, cuadrantes y conversación. La respuesta va al móvil que escribió.

Esto es lo que en otras aplicaciones se llama **tenant** (inquilino): todas las tablas llevan `user_id` y cada consulta filtra por él, de modo que los datos de una cuenta nunca llegan a otra.

## Un secreto por persona

Cada cuenta tiene su propio permiso de Google Drive (su *refresh token*, ver [OAuth con Google](oauth-google.md)). Kompai crea un cliente de Drive por cuenta al arrancar, y el agente usa el de la cuenta que escribe. Con un solo token compartido, los PDF de una persona acabarían en el Drive de otra.

## Validar al arrancar ("fail fast")

La lista de cuentas se comprueba al arrancar: un número con `+`, uno repetido en dos cuentas o un Drive a medias impiden arrancar con un mensaje claro. Es mejor que fallar en silencio cuando llegue el primer mensaje.
