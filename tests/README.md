# Pruebas automatizadas

Las suites usan `unittest` y dobles locales de Brain; no necesitan reloj, ngrok,
credenciales ni llamadas de red.

Instala las dependencias desde la raíz del repositorio (incluye la base horaria
necesaria para `Europe/Madrid` en Windows):

```powershell
python -m pip install -r requirements.txt
```

Desde la raíz del repositorio, ejecuta ambas:

```powershell
Remove-Item Env:PYTHONHOME -ErrorAction SilentlyContinue
python -B -m unittest discover -s tests -t . -v
```

Para ejecutar una suite por separado:

```powershell
python -B -m unittest tests.PedidoPienso.test_agent -v
python -B -m unittest tests.Recordatorios.test_agent -v
```
