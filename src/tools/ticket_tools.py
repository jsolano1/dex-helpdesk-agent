# src/tools/ticket_tools.py
from google.cloud import bigquery
from datetime import datetime, timedelta
import uuid
import json

from src.config import (
    GCP_PROJECT_ID,
    BIGQUERY_DATASET_ID,
    TICKETS_TABLE_NAME,
    DATA_ENGINEERING_LEAD,
    BI_ANALYST_LEAD
)

client = bigquery.Client(project=GCP_PROJECT_ID)
TICKETS_TABLE_ID = f"{GCP_PROJECT_ID}.{BIGQUERY_DATASET_ID}.{TICKETS_TABLE_NAME}"
EVENTOS_TABLE_ID = f"{GCP_PROJECT_ID}.{BIGQUERY_DATASET_ID}.eventos_tiquetes"

def _registrar_evento(ticket_id: str, tipo_evento: str, autor: str, detalles: dict):
    """Función interna para insertar un nuevo evento en la tabla de eventos."""
    evento_id = str(uuid.uuid4())
    query = f"""
        INSERT INTO `{EVENTOS_TABLE_ID}` 
        (EventoID, TicketID, FechaEvento, Autor, TipoEvento, Detalles)
        VALUES (@evento_id, @ticket_id, @timestamp, @autor, @tipo_evento, @detalles)
    """
    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("evento_id", "STRING", evento_id),
            bigquery.ScalarQueryParameter("ticket_id", "STRING", ticket_id),
            bigquery.ScalarQueryParameter("timestamp", "TIMESTAMP", datetime.utcnow()),
            bigquery.ScalarQueryParameter("autor", "STRING", autor),
            bigquery.ScalarQueryParameter("tipo_evento", "STRING", tipo_evento),
            bigquery.ScalarQueryParameter("detalles", "STRING", json.dumps(detalles)),
        ]
    )
    client.query(query, job_config=job_config).result()
    print(f"✅ Evento '{tipo_evento}' registrado para el tiquete {ticket_id}.")

def crear_tiquete(descripcion: str, solicitante: str, equipo_asignado: str, prioridad: str) -> str:
    """Crea un nuevo tiquete, calcula su SLA basado en la prioridad, y registra el evento de creación."""
    try:
        # Mapeo de Prioridad a horas de SLA
        sla_map = {
            "alta": 8,
            "media": 24,
            "baja": 72
        }
        # Convertimos la prioridad a minúsculas y buscamos la palabra clave
        prioridad_limpia = prioridad.lower()
        if "alta" in prioridad_limpia:
            sla_horas = sla_map["alta"]
        elif "baja" in prioridad_limpia:
            sla_horas = sla_map["baja"]
        else:
            sla_horas = sla_map["media"] # Si no, por defecto es Media
        
        fecha_creacion = datetime.utcnow()
        fecha_vencimiento = fecha_creacion + timedelta(hours=sla_horas)

        count_query_job = client.query(f"SELECT COUNT(*) as count FROM `{TICKETS_TABLE_ID}`")
        row_count = next(count_query_job.result()).count
        ticket_id = f"DEX-{row_count + 1}"
        
        responsable = DATA_ENGINEERING_LEAD if equipo_asignado == "Data Engineering" else BI_ANALYST_LEAD

        insert_ticket_query = f"""
            INSERT INTO `{TICKETS_TABLE_ID}` (TicketID, Solicitante, FechaCreacion, SLA_Horas, FechaVencimiento)
            VALUES (@ticket_id, @solicitante, @fecha_creacion, @sla_horas, @fecha_vencimiento)
        """
        job_config_ticket = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("ticket_id", "STRING", ticket_id),
                bigquery.ScalarQueryParameter("solicitante", "STRING", solicitante),
                bigquery.ScalarQueryParameter("fecha_creacion", "TIMESTAMP", fecha_creacion),
                bigquery.ScalarQueryParameter("sla_horas", "INTEGER", sla_horas),
                bigquery.ScalarQueryParameter("fecha_vencimiento", "TIMESTAMP", fecha_vencimiento),
            ]
        )
        client.query(insert_ticket_query, job_config=job_config_ticket).result()

        detalles_creacion = {
            "descripcion": descripcion,
            "equipo_asignado": equipo_asignado,
            "responsable_inicial": responsable,
            "prioridad_asignada": prioridad,
            "sla_calculado_horas": sla_horas
        }
        _registrar_evento(ticket_id, "CREADO", solicitante, detalles_creacion)
        
        return f"Tiquete {ticket_id} creado con prioridad '{prioridad}' y un SLA de {sla_horas} horas. Asignado a {responsable}."
    except Exception as e:
        print(f"🔴 Error al crear tiquete: {e}")
        return f"Ocurrió un error al crear el tiquete: {e}"

def consultar_estado_tiquete(ticket_id: str) -> str:
    """Consulta el último evento para determinar el estado actual de un tiquete."""
    query = f"""
        SELECT TipoEvento, Detalles, Autor, FechaEvento
        FROM `{EVENTOS_TABLE_ID}`
        WHERE TicketID = @ticket_id
        ORDER BY FechaEvento DESC
        LIMIT 1
    """
    job_config = bigquery.QueryJobConfig(query_parameters=[bigquery.ScalarQueryParameter("ticket_id", "STRING", ticket_id)])
    try:
        results = list(client.query(query, job_config=job_config).result())
        if not results:
            return f"No se encontró ningún tiquete o evento con el ID '{ticket_id}'."
        
        ultimo_evento = results[0]
        detalles = json.loads(ultimo_evento.Detalles)
        
        if ultimo_evento.TipoEvento == "CREADO":
            return f"El tiquete {ticket_id} está 'Abierto' y asignado a {detalles.get('responsable_inicial')}."
        elif ultimo_evento.TipoEvento == "CERRADO":
            return f"El tiquete {ticket_id} está 'Cerrado'. Resolución: {detalles.get('resolucion')}."
        elif ultimo_evento.TipoEvento == "REASIGNADO":
            return f"El tiquete {ticket_id} está 'Abierto' y ha sido reasignado a {detalles.get('nuevo_responsable')}."
        else:
            return f"El último evento para el tiquete {ticket_id} fue '{ultimo_evento.TipoEvento}'."
    except Exception as e:
        print(f"🔴 Error al consultar estado: {e}")
        return f"Ocurrió un error al consultar el estado del tiquete: {e}"

def cerrar_tiquete(ticket_id: str, resolucion: str) -> str:
    """Cierra un tiquete registrando un evento de cierre."""
    try:
        detalles_cierre = {"resolucion": resolucion}
        _registrar_evento(ticket_id, "CERRADO", "Dex", detalles_cierre)
        return f"El tiquete {ticket_id} ha sido marcado como cerrado."
    except Exception as e:
        print(f"🔴 Error al cerrar tiquete: {e}")
        return f"Ocurrió un error al cerrar el tiquete: {e}"

def reasignar_tiquete(ticket_id: str, nuevo_responsable_email: str) -> str:
    """Reasigna un tiquete registrando un evento de reasignación."""
    try:
        current_status = consultar_estado_tiquete(ticket_id)
        detalles_reasignacion = {
            "nuevo_responsable": nuevo_responsable_email,
            "estado_anterior": current_status
        }
        _registrar_evento(ticket_id, "REASIGNADO", "Dex", detalles_reasignacion)
        return f"El tiquete {ticket_id} ha sido reasignado a {nuevo_responsable_email}."
    except Exception as e:
        print(f"🔴 Error al reasignar tiquete: {e}")
        return f"Ocurrió un error al reasignar el tiquete: {e}"