"""whatsapp-agent: sorts WhatsApp chats on the owner's computer.

It reads the bridge's SQLite files in read-only mode and writes only to its own
data folder. Nothing here can send, archive or mark anything in WhatsApp. Only
delete_chats.py can delete, and only chats the owner approved.
"""

__version__ = "0.3.0"
