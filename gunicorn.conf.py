# Configuração do gunicorn, lida automaticamente quando ele roda nesta pasta.
# Opções passadas na linha de comando (Start Command do Render) têm prioridade.
import os

bind = f"0.0.0.0:{os.getenv('PORT', '10000')}"
workers = 2
# Com mais de 1 thread o gunicorn usa o worker "gthread": cada processo atende
# 8 pedidos ao mesmo tempo, e um convidado com internet lenta não trava o site.
# As fotos grandes continuam sendo processadas uma por vez (MAX_PROCESSAMENTOS).
threads = 8
timeout = 120
graceful_timeout = 30
keepalive = 5
# Carrega o app uma vez só e divide a memória entre os 2 processos
preload_app = True
# Reinicia cada processo de tempos em tempos para devolver memória ao sistema
max_requests = 600
max_requests_jitter = 60

# Menos "arenas" de memória por thread: evita que a memória fique inchando
try:
    import ctypes
    ctypes.CDLL("libc.so.6").mallopt(-8, 2)  # M_ARENA_MAX = 2
except (OSError, AttributeError):
    pass
