"""
ws.py — WebSocket manager: connection pool + broadcast
"""
from fastapi import WebSocket
import asyncio
import json


class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, data: dict):
        """Send JSON payload to all connected clients. Drop dead connections."""
        dead = []
        message = json.dumps(data)
        for ws in self.active_connections:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


# Singleton manager — imported by main.py and the sim loop
manager = ConnectionManager()
