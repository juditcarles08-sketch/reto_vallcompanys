# Configuracion del agente del participante

# URL publica de brain
# NO TOCAR
BRAIN_BASE_URL = "https://7557-147-161-191-26.ngrok-free.app/"

# Token compartido con brain
# NO TOCAR
BRAIN_TOKEN = "hackeps-brain-token-2026"

# Identificador del reloj asignado a este grupo
# NECESARIO MODIFICAR
DEVICE_ID = "raton11"

# Puerto local donde correra Flask
# MODIFICAR SOLO EN CASO DE QUE EL PUERTO 5000 ESTE OCUPADO EN LA MAQUINA DONDE CORRE VUESTRO CÓDIGO LOCAL
LOCAL_PORT = 5000

# URL publica del agente del grupo (la de ngrok terminando en /agent)
# Cuando cambie ngrok, vuelve a ejecutar /register para actualizar Usuarios.EndpointUrl en brain.
# NECESARIO MODIFICAR
# IMPORTANTE!!! no os olvidéis de poner el /agent despues de la url publica, ejemplo: https://5bc6-147-161-191-26.ngrok-free.app/agent
PUBLIC_ENDPOINT_URL = "https://connected-pointed-ferris.ngrok-free.dev/agent"

# Si True, intenta registrar automaticamente el agente al arrancar
# NO TOCAR
AUTO_REGISTER_ON_STARTUP = True

# Timeout HTTP para llamar a brain
# MODIFICAR SOLO SI LOS 30 SEGUNDOS DAN TIMEOUT AL LLAMAR A BRAIN
HTTP_TIMEOUT_SECONDS = 30
