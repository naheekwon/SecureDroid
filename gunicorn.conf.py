"""Local WSGI execution; no tunnel or public service is changed."""
import os

bind = '127.0.0.1:' + os.environ.get('PORT', '5090')
workers = 1
worker_class = 'gthread'
threads = 2
timeout = 120
graceful_timeout = 120
accesslog = '-'
errorlog = '-'
capture_output = True
preload_app = False
