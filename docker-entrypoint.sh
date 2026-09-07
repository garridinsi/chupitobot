#!/bin/sh
set -e
echo "Aplicando migraciones..."
alembic upgrade head
echo "Arrancando ChupitoBot..."
exec python -m chupitobot
