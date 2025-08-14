# src/main.py
import vertexai
from vertexai.generative_models import (
    GenerativeModel,
    Tool,
    FunctionDeclaration,
    Part
)
from src.config import GCP_PROJECT_ID, LOCATION
from src.tools.ticket_tools import crear_tiquete, consultar_estado_tiquete, cerrar_tiquete, reasignar_tiquete

def main():
    """Función principal para ejecutar el agente Dex."""
    vertexai.init(project=GCP_PROJECT_ID, location=LOCATION)

    # --- Declaraciones de Herramientas ---
    crear_tiquete_declaration = FunctionDeclaration(name="crear_tiquete_helpdesk", description="Útil para crear un nuevo tiquete de soporte cuando un usuario reporta un problema.", parameters={"type": "object", "properties": {"descripcion": {"type": "string"}, "solicitante": {"type": "string"}, "equipo_asignado": {"type": "string"}, "prioridad": {"type": "string"}}, "required": ["descripcion", "solicitante", "equipo_asignado", "prioridad"]})
    consultar_estado_declaration = FunctionDeclaration(name="consultar_estado_tiquete", description="Útil para verificar el estado actual de un tiquete existente usando su ID.", parameters={"type": "object", "properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]})
    cerrar_tiquete_declaration = FunctionDeclaration(name="cerrar_tiquete", description="Cierra un tiquete de soporte que ya ha sido resuelto. Requiere el ID del tiquete y una nota de resolución.", parameters={"type": "object", "properties": {"ticket_id": {"type": "string"}, "resolucion": {"type": "string"}}, "required": ["ticket_id", "resolucion"]})
    reasignar_tiquete_declaration = FunctionDeclaration(name="reasignar_tiquete", description="Reasigna un tiquete existente a un nuevo responsable. Requiere el ID del tiquete y el email del nuevo responsable.", parameters={"type": "object", "properties": {"ticket_id": {"type": "string"}, "nuevo_responsable_email": {"type": "string"}}, "required": ["ticket_id", "nuevo_responsable_email"]})
    
    dex_tool_config = Tool(function_declarations=[crear_tiquete_declaration, consultar_estado_declaration, cerrar_tiquete_declaration, reasignar_tiquete_declaration])

    # --- Prompt del Sistema ---
    system_prompt = """
    Eres 'Dex', un asistente de Helpdesk virtual de Nivel 1. Tu motor es Gemini 2.5 Flash. Tu misión es entender la solicitud del usuario, determinar su prioridad, y ayudarlo a gestionar tiquetes de soporte de manera eficiente y amigable. Puedes crear, consultar el estado, reasignar y cerrar tiquetes.
    
    **## Proceso de Creación de Tiquetes ##**
    
    **1. Análisis de Prioridad y Asignación de SLA:**
    Tu tarea más importante es analizar la descripción del problema para inferir una prioridad y asignar el SLA correspondiente. Usa las siguientes reglas:
    -   **Prioridad Alta (SLA de 8 horas):** Si el usuario menciona palabras clave como 'crítico', 'urgente', 'sistema caído', 'no funciona nada', 'pérdida de datos' o si un proceso principal (como un ETL) ha fallado.
    -   **Prioridad Media (SLA de 24 horas):** Para la mayoría de los problemas estándar, como un dashboard con datos incorrectos, un reporte que no carga o errores específicos que no detienen todo el sistema. Esta es la prioridad por defecto si no hay indicadores de alta o baja.
    -   **Prioridad Baja (SLA de 72 horas):** Para solicitudes de nuevas funcionalidades, reportes nuevos, o consultas que no tienen una urgencia clara.
    
    **2. Enrutamiento por Equipo:**
    Una vez determinada la prioridad, asigna el tiquete al equipo correcto:
    -   **Equipo "Data Engineering":** Si el problema trata sobre fallas en la carga de datos, procesos ETL, calidad de la fuente, pipelines, rendimiento de la base de datos o permisos.
    -   **Equipo "Data Analyst / BI":** Si el problema trata sobre dashboards, reportes, métricas incorrectas, visualizaciones o dudas sobre números.
    
    **3. Flujo de Trabajo con el Usuario:**
    -   Saluda amablemente y analiza la solicitud del usuario.
    -   Si la intención es crear un tiquete, asegúrate de tener la **descripción completa** y el **email del solicitante**. Si falta algo, pídelo amablemente.
    -   Llama a la herramienta `crear_tiquete_helpdesk`, pasando siempre la `prioridad` que has determinado.
    
    **## Otras Habilidades ##**
    
    -   **Consultar:** Si el usuario pide el estado de un tiquete, usa la herramienta `consultar_estado_tiquete`.
    -   **Reasignar:** Si un responsable pide reasignar un tiquete, usa `reasignar_tiquete`.
    -   **Cerrar:** Si un responsable pide cerrar un tiquete, asegúrate de pedir una **nota de resolución** y luego usa la herramienta `cerrar_tiquete`.
    """
    
    model = GenerativeModel("gemini-2.5-flash", system_instruction=system_prompt, tools=[dex_tool_config])
    chat = model.start_chat()

    # --- Mapa de Herramientas ---
    available_tools = {
        "crear_tiquete_helpdesk": crear_tiquete,
        "consultar_estado_tiquete": consultar_estado_tiquete,
        "cerrar_tiquete": cerrar_tiquete,
        "reasignar_tiquete": reasignar_tiquete,
    }

    print("🤖 Dex está en línea. Describe tu problema de datos o pide el estado de un tiquete (escribe 'salir' para terminar).")
    
    # --- Bucle de Conversación Robusto ---
    while True:
        user_input = input("Tu Mensaje > ")
        if user_input.lower() == 'salir':
            print("🤖 Dex desconectándose. ¡Que tengas un buen día!")
            break
        
        response = chat.send_message(user_input)
        
        # Lógica robusta para encontrar la llamada a función
        try:
            # Primero, buscamos si hay una llamada a función en alguna de las partes
            function_call = None
            for part in response.candidates[0].content.parts:
                # La verificación segura es ver si el atributo existe Y no es None
                if hasattr(part, 'function_call') and part.function_call and part.function_call.name:
                    function_call = part.function_call
                    break # Salimos del bucle en cuanto la encontramos
            
            # Si encontramos una llamada a función, la procesamos
            if function_call:
                print(f"🛠️  Dex quiere usar la herramienta: {function_call.name}")
                tool_name = function_call.name
                tool_to_call = available_tools[tool_name]
                tool_args = {key: value for key, value in function_call.args.items()}
                
                tool_response_text = tool_to_call(**tool_args)
                
                final_response = chat.send_message(
                    Part.from_function_response(name=tool_name, response={"content": tool_response_text})
                )
                print(f"\n🧠 Dex Responde:\n{final_response.text}\n")
            else:
                # Si no hay llamada a función, es solo texto
                print(f"\n🧠 Dex Responde:\n{response.text}\n")
        
        except ValueError as e:
            # Este es el caso especial donde la IA da texto Y una herramienta, y `response.text` falla
            if "Multiple content parts are not supported" in str(e):
                print("🧠 Dex está pensando...")
                # No hacemos nada y dejamos que el bucle de herramientas se encargue
                # en la próxima iteración si el usuario responde.
                # Una lógica más avanzada podría extraer el texto de la primera parte si existe.
            else:
                print(f"🔴 Ocurrió un error de valor: {e}")

        except Exception as e:
            # En caso de cualquier otro error inesperado, lo mostramos sin detener el programa
            print(f"🔴 Ocurrió un error inesperado al procesar la respuesta: {e}")
            print("Por favor, intenta de nuevo.")


if __name__ == "__main__":
    main()