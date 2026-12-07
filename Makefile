include .env

# VARIABLES
# =============================================================================

DJANGO_RUN = $(call DOCKER_COMPOSE_RUN, django)
DOCKER_COMPOSE = docker compose
DOCKER_COMPOSE_EXEC = $(DOCKER_COMPOSE) exec $(1)
DOCKER_COMPOSE_RUN = $(DOCKER_COMPOSE) run --rm $(1)
POSTGRES_EXEC = $(call DOCKER_COMPOSE_EXEC, postgres)

# COMMANDS
# =============================================================================

# General ---------------------------------------------------------------------
env:
	cp .env.template .env

quick-install: \
	env \
	install-backend

# Docker ----------------------------------------------------------------------

build:
	$(DOCKER_COMPOSE) build

up:
	$(DOCKER_COMPOSE) up

# Django ----------------------------------------------------------------------

collect-static:
	$(DJANGO_RUN) collectstatic

create-sample-data:
	$(DJANGO_RUN) createsampledata

create-super-user:
	$(DJANGO_RUN) createsuperuser

flush-and-create-sample-data:
	-sudo rm --force data/media/posters/*
	$(DJANGO_RUN) createsampledata --flush

install-backend: \
	build \
	make-migrations \
	migrate \
	collect-static \
	create-sample-data \
	create-super-user

make-migrations:
	$(DJANGO_RUN) makemigrations

migrate:
	$(DJANGO_RUN) migrate

shell:
	$(DJANGO_RUN) shell_plus

embed-films:
	$(DJANGO_RUN) embed_films $(args)

sync-tmdb:
	$(DJANGO_RUN) sync_with_tmdb $(args)

test:
	$(DJANGO_RUN) pytest $(f)

# Postgres --------------------------------------------------------------------

psql:
	$(POSTGRES_EXEC) psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)
