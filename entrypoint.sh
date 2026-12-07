#!/bin/sh

case $1 in
    bash|sh|celery|gunicorn|prefect|pytest)
      exec "$@";;
    runserver)
      if [ "$DEPLOYMENT_ENVIRONMENT" = "local" ]; then
        exec python manage.py runserver 0.0.0.0:8000
      fi
      python manage.py collectstatic --noinput
      exec gunicorn config.wsgi:application -b 0.0.0.0:8000 -w 4 -t 600;;
    *)
      exec python manage.py "$@";;
esac
